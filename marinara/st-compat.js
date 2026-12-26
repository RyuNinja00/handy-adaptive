// Handy Adaptive — Marinara Engine compatibility layer
//
// Marinara runs a full page extension as the body of `async (marinara) => { ... }`.
// scripts/build-marinara.mjs puts this file first in that body, then the
// unmodified SillyTavern extension (index.js with synth.js and charstyle.js).
// This file gives index.js the small slice of SillyTavern it uses, backed by
// Marinara:
//
//   SillyTavern.getContext()     settings, chat mirror, characters, user name
//   setExtensionPrompt()         → a constant lorebook entry at depth 1 (system),
//                                  rewritten before every reply
//   MESSAGE_SENT / RECEIVED      → watched from Marinara's own POST /api/generate
//   CHAT_CHANGED                 → when a reply is requested for a different chat
//   saveSettingsDebounced()      → Marinara's private extension storage
//   toastr, #extensions_settings2, the icon font → small stand-ins
//   handyImages (Marinara only)  → pictures drawn by Marinara's own image connections (or, for a
//                                  woman he ❤, by Venice's editing API directly), saved to the
//                                  chat's Gallery and attached under her message
//
// jQuery and the managed timers ($, jQuery, setTimeout, setInterval, ...) are
// declared by the build just above this file, so nothing leaks onto the page
// and disabling the extension really stops every timer.

const MODULE = 'handy_adaptive';
const LORE_NAME = 'Handy Adaptive (managed)';
const LORE_ENTRY = 'Device control instructions';
const REGEX_NAME = 'Handy Adaptive: hide device tags';
const PICS_REGEX_NAME = 'Handy Adaptive: hide picture request tags';
const LIB_KEY = 'handy-adaptive-library';
const nativeFetch = window.fetch;

// ---------------------------------------------------------------- settings in Marinara extension storage
const stored = (await marinara.storage.get()) || {};
const extensionSettings = { [MODULE]: stored.settings && typeof stored.settings === 'object' ? stored.settings : {} };
{
    const s = extensionSettings[MODULE];
    if (s.library === '__localStorage__') {
        try { s.library = JSON.parse(localStorage.getItem(LIB_KEY)); } catch { s.library = null; }
    }
    // SillyTavern-only features: replies can't be started by an extension here, and there are no connection profiles
    s.autoReplyOnFeedback = false;
    s.styleProfile = '';
}
let saveTimer = null, saveDirty = false;
const saveSettingsDebounced = () => { saveDirty = true; clearTimeout(saveTimer); saveTimer = setTimeout(persist, 800); };
async function persist() {
    saveDirty = false;
    const copy = { ...extensionSettings[MODULE] };
    try {
        await marinara.storage.patch({ settings: copy });
    } catch (e) {
        // private storage is capped (~1 MB): a big motion library is kept in this browser instead
        if (!copy.library) return compatToast(`Could not save Handy settings: ${e.message}`, 'error');
        try {
            localStorage.setItem(LIB_KEY, JSON.stringify(copy.library));
            await marinara.storage.patch({ settings: { ...copy, library: '__localStorage__' } });
        } catch (e2) { compatToast(`Could not save Handy settings: ${e2.message}`, 'error'); }
    }
}

// ---------------------------------------------------------------- Marinara API
function adminHeaders() {
    try { const s = localStorage.getItem('marinara_admin_secret')?.trim(); return s ? { 'X-Admin-Secret': s } : {}; } catch { return {}; }
}
async function mapi(method, path, body) {
    const headers = { Accept: 'application/json', ...adminHeaders() };
    if (method !== 'GET') { headers['x-marinara-csrf'] = '1'; headers['Content-Type'] = 'application/json'; }
    const r = await nativeFetch.call(window, '/api' + path, { method, headers, body: body ? JSON.stringify(body) : undefined, cache: 'no-store' });
    if (!r.ok) {
        let msg = ''; try { msg = (await r.json()).error || ''; } catch { /* not json */ }
        throw Object.assign(new Error(`${method} ${path} → HTTP ${r.status}${msg ? `: ${msg}` : ''}`), { status: r.status });
    }
    return r.status === 204 ? null : r.json();
}
const enc = encodeURIComponent;
const asList = (x) => (Array.isArray(x) ? x : x?.items || x?.data || []);
const parseMaybe = (v, fb) => { if (typeof v !== 'string') return v ?? fb; try { return JSON.parse(v); } catch { return fb; } };

// ---------------------------------------------------------------- SillyTavern context stand-in
const handlers = {};
const eventSource = {
    on(ev, fn) { (handlers[ev] ||= []).push(fn); },
    removeListener(ev, fn) { handlers[ev] = (handlers[ev] || []).filter((f) => f !== fn); },
    emit(ev, ...args) { for (const fn of handlers[ev] || []) { try { fn(...args); } catch (e) { console.warn('[Handy]', e); } } },
};
const eventTypes = { MESSAGE_RECEIVED: 'message_received', MESSAGE_SENT: 'message_sent', CHAT_CHANGED: 'chat_id_changed', GROUP_MEMBER_DRAFTED: 'group_member_drafted' };
const scene = { chatId: null, chat: [], characters: [], characterId: undefined, groupId: null, name1: 'User', name2: '' };
let promptText = '';

const SillyTavern = {
    getContext: () => ({
        extensionSettings, saveSettingsDebounced, eventSource, eventTypes, event_types: eventTypes,
        chat: scene.chat, chatId: scene.chatId, characters: scene.characters, characterId: scene.characterId,
        groupId: scene.groupId, name1: scene.name1, name2: scene.name2,
        setExtensionPrompt(key, value) { if (key === MODULE) { promptText = String(value || ''); schedulePromptSync(); } },
        executeSlashCommandsWithOptions: async () => { throw new Error('starting a reply from an extension is not available in Marinara'); },
        handyImages: imageHost, onCleanup: fn => marinara.onCleanup(fn),
    }),
};

// Characters and persona of a chat, shaped like SillyTavern's (avatar = a stable key for per-character styles)
async function loadScene(chatId, ticket) {
    const chat = await mapi('GET', `/chats/${enc(chatId)}`).catch(() => ({}));
    let ids = (parseMaybe(chat.characterIds, []) || []).filter((x) => typeof x === 'string');
    if (!ids.length && typeof chat.characterId === 'string' && chat.characterId) ids = [chat.characterId];
    const list = [];
    for (const id of ids) {
        try {
            const c = await mapi('GET', `/characters/${enc(id)}`);
            let d = parseMaybe(c.data, {}) || {};
            if (d.data && typeof d.data === 'object') d = { ...d, ...d.data };
            list.push({ id, name: d.name || c.name || 'Character', avatar: `marinara:${id}`, description: d.description || '',
                personality: d.personality || '', scenario: d.scenario || '', tags: Array.isArray(d.tags) ? d.tags : [], data: d });
        } catch { /* a missing card just means keyword-free defaults */ }
    }
    let name1 = 'User';
    if (chat.personaId) { try { name1 = (await mapi('GET', `/characters/personas/${enc(chat.personaId)}`))?.name || name1; } catch { /* default */ } }
    if (ticket !== navigation) return;
    scene.chatId = chatId; scene.mode = chat.mode;
    scene.characters.splice(0, scene.characters.length, ...list);
    scene.characterId = list.length === 1 ? 0 : undefined;
    scene.groupId = list.length > 1 ? chatId : null;
    scene.name1 = name1; scene.name2 = list[0]?.name || '';
    scene.chat.length = 0;
}
function mirror(msg) {
    if (scene.chat.length > 200) scene.chat.splice(0, scene.chat.length - 100);
    scene.chat.push(msg);
    return scene.chat.length - 1;
}

// ---------------------------------------------------------------- AI instructions → managed lorebook entry
const lore = { ok: null, error: '' };
let syncChain = Promise.resolve(), syncTimer = null;
const books = new Map();
let legacyChecked = false;
async function syncBook(chatId, text) {
    let book = books.get(chatId);
    if (book && book.last === text) return;
    if (!book) {
        const list = asList(await mapi('GET', '/lorebooks'));
        if (!legacyChecked) {
            const old = list.find(l => l.name === LORE_NAME && l.isGlobal);
            if (old) await mapi('PATCH', `/lorebooks/${enc(old.id)}`, { enabled: false, isGlobal: false });
            legacyChecked = true;
        }
        if (!chatId) return;
        const name = `${LORE_NAME} · ${chatId}`;
        const lb = list.find(l => l.name === name && l.chatId === chatId) || await mapi('POST', '/lorebooks', {
            name, chatId, isGlobal: false, scope: { mode: 'specific', chatIds: [chatId] }, enabled: true, tokenBudget: 8192,
        });
        const path = `/lorebooks/${enc(lb.id)}/entries`;
        const entry = asList(await mapi('GET', path)).find(e => e.name === LORE_ENTRY) || await mapi('POST', path, {
            name: LORE_ENTRY, constant: true, enabled: false, content: '', position: 2, depth: 1, role: 'system', order: 1,
            preventRecursion: true, excludeFromVectorization: true,
        });
        book = { path: path + '/' + enc(entry.id), last: entry.enabled ? entry.content : '' };
        books.set(chatId, book);
    }
    if (book.last !== text) {
        await mapi('PATCH', book.path, { content: text, enabled: !!text });
        book.last = text;
    }
}
function syncPrompt(chatId = scene.chatId, text = promptText) {
    syncChain = syncChain.then(async () => {
        try {
            try { await syncBook(chatId, text); }
            catch { books.delete(chatId); await syncBook(chatId, text); }
            lore.ok = true; lore.error = '';
        } catch (e) {
            books.delete(chatId); lore.ok = false; lore.error = e.message;
            compatToast(`Could not sync Handy instructions: ${e.message}`, 'warning');
        }
        refreshCompatStatus();
    });
    return syncChain;
}
function schedulePromptSync() { clearTimeout(syncTimer); syncTimer = setTimeout(() => syncPrompt(), 400); }

async function ensureHideRegex({ quiet = true } = {}) {
    try {
        const existing = asList(await mapi('GET', '/regex-scripts'));
        const rules = [
            { name: REGEX_NAME, findRegex: "</?handy\\b[^>]*>" },
            { name: PICS_REGEX_NAME, findRegex: "<pics\\s*=\\s*(?:\"[^\"]*\"|'[^']*')\\s*\\/?\\s*>" },
        ];
        for (const rule of rules) {
            if (existing.some((r) => r.name === rule.name)) continue;
            await mapi('POST', '/regex-scripts', {
                ...rule, enabled: true, replaceString: '',
                placement: ['ai_output'], flags: 'gi', applyMode: 'display',
            });
        }
        if (!quiet) compatToast('Device and picture request tags are hidden in chat', 'success');
        return true;
    } catch (e) {
        if (!quiet) compatToast(`Couldn't add the hide-tags rules: ${e.message}`, 'error');
        return false;
    }
}

// ---------------------------------------------------------------- watch Marinara's reply requests
const handled = new Map();   // message id -> content already given to the extension
function isGenerateRequest(input, init) {
    try {
        const url = new URL(typeof input === 'string' ? input : input?.url ?? String(input), location.href);
        return url.origin === location.origin && /\/api\/generate\/?$/.test(url.pathname)
            && String(init?.method || 'GET').toUpperCase() === 'POST' && typeof init?.body === 'string';
    } catch { return false; }
}
async function recent(chatId) {
    const list = await mapi('GET', `/chats/${enc(chatId)}/messages?limit=8`);
    if (!Array.isArray(list)) throw new Error('Unreadable chat history');
    return list;
}
// Viewing links are presentation metadata. Never replace an authored message to attach one.
const viewingRows = new Map();
function rememberLinks(chatId, row) {
    const data = parseMaybe(row.extra, {})?.handyViewing;
    if (Array.isArray(data?.links) && data.tags === tagSignature(row.content)) viewingRows.set(row.id, { chatId, links: data.links });
    else viewingRows.delete(row.id);
}
function tagSignature(content) { return (String(content || '').match(/<handy\b[^>]*>/gi) || []).join(''); }
function renderLinks() {
    for (const host of document.querySelectorAll('[data-message-id]')) {
        const entry = viewingRows.get(host.dataset.messageId);
        const links = entry?.chatId === scene.chatId ? entry.links : [];
        for (const line of host.querySelectorAll('[data-handy-viewing]')) {
            if (!links.some(l => l.url === line.dataset.handyViewing)) line.remove();
        }
        for (const link of links) {
            if (!/^https:\/\/(www\.pornhub\.com|xhamster\.com|www\.xvideos\.com|www\.pornpics\.com)\//.test(link.url)) continue;
            if ([...host.querySelectorAll('a')].some(a => a.href === link.url)) continue;
            const a = document.createElement('a');
            a.href = link.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
            a.textContent = `${link.q} (${link.site} search)`;
            const line = document.createElement('div');
            line.dataset.handyViewing = link.url; line.append(a); host.append(line);
        }
    }
}
async function appendViewingLinks(chatId, message, links) {
    if (!links?.length) return;
    const data = { tags: tagSignature(message.content), links };
    const swipe = Number.isInteger(message.activeSwipeIndex) ? '?swipeIndex=' + message.activeSwipeIndex : '';
    await mapi('PATCH', `/chats/${enc(chatId)}/messages/${enc(message.id)}/extra${swipe}`, { handyViewing: data });
    if (chatId === scene.chatId) { viewingRows.set(message.id, { chatId, links }); renderLinks(); }
}
let navigation = 0, turn = 0, selected = null, loading = Promise.resolve();
function selectChat(chatId) {
    if (selected === chatId) return loading;
    const old = selected;
    selected = chatId; scene.chatId = null;
    scene.characters.length = 0; scene.characterId = undefined; scene.groupId = null; scene.name2 = '';
    const ticket = ++navigation;
    if (old) syncPrompt(old, '');
    eventSource.emit(eventTypes.CHAT_CHANGED, chatId);
    previews.clear(); viewingRows.clear(); imagePreviewSeen.clear(); lastImagePreviewAt = 0;
    document.querySelectorAll('[data-handy-image-poc], [data-handy-viewing]').forEach(el => el.remove());
    loading = chatId ? loadScene(chatId, ticket).then(() => {
        if (ticket !== navigation) return;
        window.handyAdaptive?.chars?.current?.();
        window.handyAdaptive?.refreshPrompt?.();
        window.handyAdaptive?.refreshUi?.();
        recent(chatId).then(rows => {
            if (ticket !== navigation) return;
            rows.forEach(row => rememberLinks(chatId, row));
            renderLinks();
        }).catch(() => {});
    }) : Promise.resolve();
    return loading;
}
const composerSelector = '[data-chat-composer][data-chat-id]';
let hadComposer = false, seenComposer = false;
function observeChat() {
    const composer = document.querySelector(composerSelector);
    if (composer || hadComposer) selectChat(composer?.dataset.chatId || null);
    hadComposer = !!composer;
    if (composer) seenComposer = true;
}
// Chroma posts standalone assistant captions in Conversation mode. A broken
// stream must not turn those background photo posts into motion commands.
function chromaMedia(extra) {
    return !!(extra.chromaLikeness || extra.chromaServerJob ||
        extra.attachments?.some?.(a => a?.chromaServerJob));
}
// Gives one saved reply to the extension. `old` is what it already had of this message (Continue sends only the new part).
async function handOver(chatId, m, old) {
    handled.set(m.id, m.content);
    scheduleImagePreview(m.id, m.content);
    const text = old && m.content.startsWith(old) ? m.content.slice(old.length) : m.content;   // Continue: only the new part
    const mName = String(m.characterName || m.name || '').trim().toLowerCase();
    const ch = scene.characters.find((c) => m.characterId && c.id === m.characterId)
        || (mName ? scene.characters.find((c) => String(c.name || '').trim().toLowerCase() === mName) : null)
        || (scene.characters.length === 1 ? scene.characters[0] : null);
    const idx = mirror({ name: ch?.name || scene.name2 || 'Character', is_user: false, is_system: false, mes: text,
        original_avatar: ch?.avatar, send_date: Date.now(), extra: { marinara: { chatId, messageId: m.id, swipeIndex: m.activeSwipeIndex, original: m.content } } });
    eventSource.emit(eventTypes.MESSAGE_RECEIVED, idx);
    try { await appendViewingLinks(chatId, m, scene.chat[idx]?.extra?.marinara?.links); }
    catch (e) { compatToast(`Could not add the viewing link to this reply: ${e.message}`, 'warning'); }
}
// A closed stream is not a stopped reply. When a phone sleeps or the connection drops mid-reply, Marinara keeps
// generating and saves the reply for the client to recover, so the reply still appears in the chat. Without this,
// its <handy/> tags would never reach the extension and that reply would not move the device. So after a broken
// stream the chat is checked until the reply shows up (and stops changing). A deliberate Stop never gets here: the
// page aborts the request, or Marinara sends an "error" event.
const CATCH_UP_MS = 10 * 60 * 1000, CATCH_UP_STEP = 3000;
async function catchUp(chatId, before, current) {
    const until = Date.now() + CATCH_UP_MS, last = new Map();
    while (Date.now() < until) {
        await new Promise((r) => setTimeout(r, CATCH_UP_STEP));
        if (!current()) return;
        let msgs;
        try { msgs = await recent(chatId); } catch { continue; }   // still offline: keep trying
        const ai = msgs.filter((m) => m && m.role === 'assistant' && typeof m.content === 'string' && m.content.trim() &&
            (!chromaMedia(parseMaybe(m.extra, {}) || {}) ||
                (['roleplay', 'game'].includes(scene.mode) && /<handy\b/i.test(m.content))))
            .sort((a, b) => String(a.createdAt || '').localeCompare(String(b.createdAt || '')));
        const newest = ai[ai.length - 1];
        const known = (m) => (handled.has(m.id) ? handled.get(m.id) : before.get(m.id));
        // a new reply, or (swipe, Continue) the newest reply with different words than before the request
        const found = ai.filter((m) => known(m) !== m.content && (!before.has(m.id) || m === newest));
        const stable = found.filter((m) => last.get(m.id) === m.content);   // the same words twice in a row: it is finished
        for (const m of ai) last.set(m.id, m.content);
        if (!stable.length) continue;
        for (const m of stable) {
            if (!current()) return;
            await handOver(chatId, m, known(m));
        }
        while (handled.size > 500) handled.delete(handled.keys().next().value);
        return;
    }
}
async function afterReply(res, chatId, before, current) {
    const saved = new Map();
    let completed = false, failed = false;
    try {
        const reader = res.body.getReader(), decoder = new TextDecoder();
        let pending = '';
        for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            pending += decoder.decode(value, { stream: true });
            const lines = pending.split('\n'); pending = lines.pop();
            for (const line of lines) {
                if (!line.startsWith('data:')) continue;
                let event; try { event = JSON.parse(line.slice(5)); } catch { continue; }
                if (event.type === 'done') completed = true;
                if (event.type === 'error') failed = true;   // stopped on purpose, or the reply could not be made
                const row = event.data;
                if (event.type === 'message_saved' && row?.role === 'assistant' && (!row.chatId || row.chatId === chatId))
                    saved.set(row.id, row.content);
            }
        }
    } catch (e) {
        if (e?.name === 'AbortError') return;   // the user pressed Stop
    }
    if (!current()) return;
    if (!completed && !failed) return catchUp(chatId, before, current);   // the connection broke: Marinara keeps going
    if (failed || !completed || !saved.size) return;
    await new Promise((r) => setTimeout(r, 400));
    if (!current()) return;
    let msgs;
    try { msgs = await recent(chatId); } catch (e) { return console.warn('[Handy] could not read the reply', e); }
    for (const m of msgs) {
        if (!current()) return;
        if (!m || !saved.has(m.id) || m.role !== 'assistant' || typeof m.content !== 'string' || (saved.get(m.id) && saved.get(m.id) !== m.content)) continue;
        const old = handled.has(m.id) ? handled.get(m.id) : before.get(m.id);
        if (old === m.content) continue;
        await handOver(chatId, m, old);
    }
    while (handled.size > 500) handled.delete(handled.keys().next().value);
}
async function hookedFetch(input, init) {
    if (!isGenerateRequest(input, init)) {
        const url = new URL(typeof input === 'string' ? input : input?.url || String(input), location.href);
        const path = url.origin === location.origin && /^\/api\/chats\/([^/]+)\/messages(?:\/([^/]+))?$/.exec(url.pathname);
        const res = await nativeFetch.apply(window, arguments);
        if (path && res.ok) {
            const chatId = decodeURIComponent(path[1]);
            res.clone().json().then(result => {
                if (chatId !== selected) return;
                for (const row of Array.isArray(result) ? result : [result]) if (row?.id) rememberLinks(chatId, row);
                renderLinks();
            }).catch(() => {});
        }
        return res;
    }
    let body;
    try { body = JSON.parse(init.body); } catch { return nativeFetch.apply(window, arguments); }
    const chatId = typeof body.chatId === 'string' ? body.chatId : null;
    if (!chatId || body.impersonate || body.turnGameBots) return nativeFetch.apply(window, arguments);
    const composer = document.querySelector(composerSelector);
    if ((!composer && (seenComposer || body.autonomous)) || (composer && composer.dataset.chatId !== chatId)) return nativeFetch.apply(window, arguments);
    const generation = ++turn;
    const loadingScene = selectChat(chatId), ticket = navigation;
    let stopTicket = window.handyAdaptive?.stopGeneration();
    const current = () => ticket === navigation && generation === turn && scene.chatId === chatId && stopTicket === window.handyAdaptive?.stopGeneration();
    let before = null;
    try {
        await loadingScene;
        if (ticket !== navigation) return nativeFetch.apply(window, arguments);
        if (typeof body.userMessage === 'string' && body.userMessage.trim()) {
            const idx = mirror({ name: scene.name1, is_user: true, is_system: false, mes: body.userMessage, send_date: Date.now(), extra: {} });
            eventSource.emit(eventTypes.MESSAGE_SENT, idx);
            if (/^resume(?: motion)?[.!]?$/i.test(body.userMessage.trim())) stopTicket = window.handyAdaptive?.stopGeneration();
        }
        if (scene.characters.length > 1) {
            const draftId = body.characterId || body.speakerId || body.memberId || null;
            const draftName = String(body.characterName || body.speakerName || '').trim().toLowerCase();
            const draftIdx = draftId
                ? scene.characters.findIndex((c) => c.id === draftId)
                : draftName ? scene.characters.findIndex((c) => String(c.name || '').trim().toLowerCase() === draftName) : -1;
            if (draftIdx >= 0) eventSource.emit(eventTypes.GROUP_MEMBER_DRAFTED, draftIdx);
        }
        // the AI must see this turn's instructions (don't hold the reply up for long)
        try { await syncPrompt(); } catch (e) { console.warn('[Handy] prompt sync failed', e); }
        try { before = new Map((await recent(chatId)).map((m) => [m.id, m.content])); }
        catch (e) {
            console.warn('[Handy] could not snapshot recent messages', e);
            window.toastr?.warning?.('Handy skipped commands for this reply because chat history could not be verified.');
        }
    } catch (e) { console.warn('[Handy]', e); }
    const res = await nativeFetch.call(window, input, init);
    // Without a snapshot even a saved reply may include earlier commands (Continue).
    if (res.ok && before && current()) {
        let copy = null;
        try { copy = res.clone(); } catch { /* not cloneable */ }
        if (copy) afterReply(copy, chatId, before, current);
    }
    return res;
}
window.fetch = hookedFetch;

// ---------------------------------------------------------------- toasts, settings window, icons
let toastBox = null;
function compatToast(msg, type = 'info') {
    if (!toastBox) { toastBox = document.createElement('div'); toastBox.id = 'handy-toasts'; document.body.append(toastBox); }
    const t = document.createElement('div');
    t.className = `handy-toast ${type}`; t.textContent = String(msg);
    toastBox.append(t);
    window.setTimeout(() => t.remove(), type === 'error' ? 8000 : 4500);
}
const ownToastr = !window.toastr;
if (ownToastr) window.toastr = Object.fromEntries(['info', 'success', 'warning', 'error'].map((k) => [k, (m) => compatToast(m, k)]));

// index.js puts its settings into #extensions_settings2 (SillyTavern's Extensions drawer): host it in a window
const settingsWin = $(`
<div id="handy-st-settings" hidden>
  <div class="handy-st-head"><b>Handy Adaptive</b><span class="handy-st-close" title="Close">✕</span></div>
  <div class="handy-st-compat">
    <div id="handy-st-ai" class="handy-st-small"></div>
    <div class="menu_button" id="handy-st-hide-tags">Hide device tags in chat</div>
    <div class="menu_button" id="handy-st-clean-lore">Clean up unused Handy lorebooks</div>
    <div class="menu_button" id="handy-st-test-image" role="button" tabindex="0">🖼 Test inline image (POC)</div>
    <label class="handy-st-small"><input type="checkbox" id="handy-st-auto-images"> Show real images for AI picture requests (including games)</label>
    <div class="handy-st-small">Requires local image bridge: <code>node image-bridge/server.mjs</code> (port 38765).</div>
    <div id="handy-st-image-status" class="handy-st-small" aria-live="polite"></div>
  </div>
  <div id="extensions_settings2"></div>
</div>`).appendTo(document.body);
settingsWin.find('.handy-st-close').on('click', () => settingsWin.prop('hidden', true));
settingsWin.find('#handy-st-hide-tags').on('click', () => ensureHideRegex({ quiet: false }));
async function cleanupUnusedLorebooks() {
    try {
        const list = asList(await mapi('GET', '/lorebooks'));
        const prefix = `${LORE_NAME} · `;
        let removed = 0;
        for (const lb of list) {
            const id = lb?.chatId;
            if (!lb?.id || !id || id === selected || lb.isGlobal || lb.name !== prefix + id) continue;
            // Being in another chat does not make its book unused.
            try { await mapi('GET', `/chats/${enc(id)}`); continue; }
            catch (e) { if (e.status !== 404) throw e; }
            const path = `/lorebooks/${enc(lb.id)}`;
            const entries = asList(await mapi('GET', path + '/entries'));
            if (entries.length !== 1 || entries[0]?.name !== LORE_ENTRY || id === selected) continue;
            if (!window.confirm(`Delete “${lb.name}”? Its chat was not found. This cannot be undone.`)) continue;
            await mapi('DELETE', path);
            books.delete(id);
            removed++;
        }
        compatToast(removed ? `Removed ${removed} unused Handy lorebook${removed === 1 ? '' : 's'}` : 'No unused Handy lorebooks found', 'success');
    } catch (e) {
        compatToast(`Couldn't clean up Handy lorebooks: ${e.message}`, 'error');
    }
}
settingsWin.find('#handy-st-clean-lore').on('click', () => cleanupUnusedLorebooks());

// ---------------------------------------------------------------- generated pictures (Marinara's image connections)
// index.js asks for a picture; it is drawn by one of the image connections set up in Marinara (Connections →
// Image Generation), using Marinara's avatar-generation endpoint, the only one that takes a full prompt and
// reference images. The picture is saved to the chat's Gallery and attached under the AI message that asked
// for it, so it stays after a reload. Until Marinara next reloads the messages, a preview is shown in place.
const IMG_EXT = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'image/gif': 'gif', 'image/avif': 'avif' };
// Editing models (SpicyAPI's ".../edit", image-to-image, …) only work FROM a picture: asked for a new picture
// with none, SpicyAPI answers "image_urls: is required". So new pictures go to a text-to-image connection, and
// pictures drawn from one he ❤ go to an editing connection when there is one.
const EDIT_MODEL = /(^|[\/_:.-])(edit|edits|multi-edit|image-to-image|img2img|i2i|inpaint(ing)?|kontext)([\/_:.-]|$)/i;
const isEditModel = (model) => EDIT_MODEL.test(String(model || ''));
const NEEDS_PICTURE = /image_urls?[^.]*required|requires? (an? )?(input |reference |source )?image|no (input|source) image/i;
async function imageConnections() {
    return asList(await mapi('GET', '/connections')).filter((c) => c && c.provider === 'image_generation')
        .map((c) => ({ id: c.id, name: c.name || c.model || 'Image connection', model: c.model || '', agentDefault: String(c.defaultForAgents) === 'true', edit: isEditModel(c.model) }));
}
const editHelp = (c) => `“${c.name}” uses an image-editing model (${c.model}), which can only change an existing picture. In Marinara add a second image connection with the same provider's text-to-image model (for SpicyAPI's MiniMax H3, its text-to-image model) and pick it as the Image connection; keep “${c.name}” for keeping a woman the same.`;
// → { conn, note }. withRefs: the picture is drawn from pictures he ❤.
async function resolveImageConnection(wantId, chatId, withRefs = false) {
    const list = await imageConnections();
    if (!list.length) throw new Error('no image connection in Marinara yet: add one under Connections (Image Generation)');
    let pick = wantId ? list.find((x) => x.id === wantId) : null;
    if (!pick && chatId) {   // the image model chosen in this chat's settings
        try {
            const chat = await mapi('GET', `/chats/${enc(chatId)}`);
            const meta = parseMaybe(chat.metadata, {}) || {};
            pick = list.find((x) => x.id === String(meta.imageGenConnectionId || '').trim()) || null;
        } catch { /* fall through */ }
    }
    pick ||= list.find((x) => x.agentDefault) || list[0];
    if (withRefs) {
        if (!pick.edit) { const e = list.find((x) => x.edit); if (e) return { conn: e, note: `drawn from her ❤ picture with ${e.name}` }; }
        return { conn: pick, note: '' };
    }
    if (!pick.edit) return { conn: pick, note: '' };
    const alt = list.find((x) => !x.edit && x.agentDefault) || list.find((x) => !x.edit);
    if (alt) return { conn: alt, note: `${pick.name} is an editing model, so ${alt.name} was used for a new picture` };
    throw new Error(editHelp(pick));
}
const blobToDataUrl = (blob) => new Promise((ok, bad) => { const fr = new FileReader(); fr.onload = () => ok(fr.result); fr.onerror = () => bad(fr.error); fr.readAsDataURL(blob); });
async function toDataUrl(src) {
    if (/^data:image\//.test(src)) return src;
    const r = await nativeFetch.call(window, src, { headers: adminHeaders(), cache: 'force-cache' });
    if (!r.ok) throw new Error(`could not read ${src} (HTTP ${r.status})`);
    return blobToDataUrl(await r.blob());
}

// Venice directly, for pictures drawn FROM a picture he ❤. Marinara's Venice image service sends no reference
// pictures, so this calls Venice's own /image/multi-edit with the key set in the extension's settings. The
// newest ❤ picture is the base image; the prompt says what changes. safe_mode is off (Venice blurs adult
// pictures otherwise). Only pictures this extension drew and he ❤ are ever sent: never a photo of a real person.
const VENICE_EDIT = 'venice';
const venice = {
    base: () => String(extensionSettings[MODULE].veniceBase || 'https://api.venice.ai/api/v1').trim().replace(/\/+$/, ''),
    key: () => String(extensionSettings[MODULE].veniceKey || '').trim(),
    model: () => String(extensionSettings[MODULE].veniceEditModel || '').trim() || 'qwen-edit-uncensored',
    aspect(w, h) {
        const r = w / h;
        return [['1:1', 1], ['2:3', 2 / 3], ['3:4', 3 / 4], ['9:16', 9 / 16], ['3:2', 3 / 2], ['4:3', 4 / 3], ['16:9', 16 / 9]]
            .reduce((a, b) => (Math.abs(b[1] - r) < Math.abs(a[1] - r) ? b : a))[0];
    },
    why(status, msg) {
        const m = msg ? `: ${msg}` : '';
        return ({
            400: `Venice rejected the request${m}`,
            401: 'Venice rejected the API key (check it in the settings)',
            402: 'your Venice balance is empty: add credit at venice.ai',
            403: 'Venice refused this key from here (is the key IP-restricted?)',
            422: `Venice's edit model refused this picture (its content policy)${m}`,
            429: 'Venice rate limit reached: try again in a moment',
            503: 'Venice\'s edit model is busy: try again in a moment',
        })[status] || `Venice answered HTTP ${status}${m}`;
    },
    // image: a data URL. → { dataUrl, connection, usedReferences }
    async edit({ prompt, image, width = 832, height = 1216 }) {
        const key = this.key();
        if (!key) throw new Error('no Venice API key in the settings (Pictures → Venice API key)');
        const body = { modelId: this.model(), prompt: String(prompt).slice(0, 4000), images: [String(image).replace(/^data:[^,]*,/, '')],
            aspect_ratio: this.aspect(width, height), safe_mode: false };
        let r;
        try {
            r = await nativeFetch.call(window, `${this.base()}/image/multi-edit`, { method: 'POST', cache: 'no-store',
                headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json', Accept: 'image/*, application/json' }, body: JSON.stringify(body) });
        } catch (e) { throw new Error(`couldn't reach Venice from this page (${e.message}): the network or the browser blocked it`); }
        if (!r.ok) {
            let m = ''; try { const j = await r.json(); m = [j.error, j.details && JSON.stringify(j.details)].filter(Boolean).join(' ').slice(0, 200); } catch { /* not json */ }
            throw Object.assign(new Error(this.why(r.status, m)), { status: r.status });
        }
        if (String(r.headers.get('x-venice-is-content-violation')) === 'true') throw new Error('Venice refused this edit (its content policy)');
        const blob = await r.blob();
        if (!/^image\//.test(blob.type)) throw new Error('Venice returned no picture');
        return { dataUrl: await blobToDataUrl(blob), connection: `Venice (${this.model()})`, usedReferences: 1 };
    },
    // A cheap check of the key, the model and that this page may call Venice: a drawn shape becomes a photo.
    async test() {
        const cv = Object.assign(document.createElement('canvas'), { width: 512, height: 512 });
        const g = cv.getContext('2d');
        g.fillStyle = '#f2efe8'; g.fillRect(0, 0, 512, 512);
        g.fillStyle = '#c0392b'; g.beginPath(); g.arc(256, 280, 130, 0, Math.PI * 2); g.fill();
        g.fillStyle = '#6b4226'; g.fillRect(250, 120, 12, 50);
        return this.edit({ prompt: 'Turn this simple drawing into a realistic photo of a red apple on a wooden table, soft daylight.', image: cv.toDataURL('image/png'), width: 512, height: 512 });
    },
};
const REF_LINE = /^Keep the woman from the reference pictures?[^.]*\.[^.]*as described\.\s*/;
// ComfyUI on your own PC, called directly from this page (like Venice above). Kept in step with Chroma Likeness
// (RyuNinja00/chroma-likeness, extension.js): same address, same FLUX.2 Klein graph, same model files, so one
// ComfyUI set up by that project's setup script serves both extensions. FLUX.2 Klein 9B draws new pictures and,
// with the picture he ❤ as reference image 1, keeps a woman the same. Without Klein, an SDXL checkpoint (Lustify)
// draws new pictures from her look alone. ComfyUI must run with --listen --enable-cors-header (the setup's
// "Start ComfyUI for Likeness" shortcut does). Only pictures she drew and he ❤ are ever sent as references.
const LOCAL_COMFY = 'comfyui';
const comfy = {
    guess: () => (/^https?:$/.test(location.protocol) && location.hostname ? `${location.protocol}//${location.hostname}:8188` : 'http://127.0.0.1:8188'),
    address() {
        let a = String(extensionSettings[MODULE].comfyUrl || '').trim().replace(/\/+$/, '');
        if (a && !/^https?:\/\//i.test(a)) a = `http://${a}`;
        return a || this.guess();
    },
    unreachable(a) {
        if (location.protocol === 'https:' && /^http:/i.test(a)) return `this Marinara page is opened over https, so the browser blocks ComfyUI's plain http address (${a}): open Marinara with its http:// address (for example the Tailscale IP), or serve ComfyUI over https too`;
        return `couldn't reach ComfyUI at ${a}: start it with the “Start ComfyUI for Likeness” shortcut (or with --listen --enable-cors-header) and check that this address opens ComfyUI on this device`;
    },
    async json(path, opts = {}) {
        const a = this.address();
        let r;
        try { r = await nativeFetch.call(window, a + path, { cache: 'no-store', credentials: 'omit', ...opts }); } catch { throw new Error(this.unreachable(a)); }
        const body = await r.json().catch(() => ({}));
        if (!r.ok) { const e = new Error(this.why(body) || `ComfyUI answered HTTP ${r.status}`); e.body = body; throw e; }
        return body;
    },
    combo: (spec) => (Array.isArray(spec?.[0]) ? spec[0] : Array.isArray(spec?.[1]?.options) ? spec[1].options : []),
    cat: null,
    async catalog(force = false) {
        if (this.cat && !force && this.cat.address === this.address() && Date.now() - this.cat.at < 60000) return this.cat;
        const get = async (node, field) => this.combo((await this.json(`/object_info/${node}`).catch(() => null))?.[node]?.input?.required?.[field]);
        const ckpts = await get('CheckpointLoaderSimple', 'ckpt_name');   // throws "couldn't reach" first if ComfyUI is down
        // Distilled ("turbo") files first: an undistilled "base" file needs about 6× the steps (same order as Chroma Likeness).
        const isBase = (n) => /base/i.test(n) && !/turbo|distill/i.test(n);
        const klein = (await get('UNETLoader', 'unet_name')).filter((n) => /klein|flux[-_.]?2/i.test(n)).sort((a, b) => isBase(a) - isBase(b));
        const encoders = await get('CLIPLoader', 'clip_name'), vaes = await get('VAELoader', 'vae_name');
        const encoder = encoders.find((n) => /qwen[-_]?3[-_]?8b/i.test(n) && /fp8/i.test(n)) || encoders.find((n) => /qwen[-_]?3[-_]?8b/i.test(n)) || '';
        const vae = vaes.find((n) => /flux2[-_]?vae/i.test(n)) || vaes.find((n) => /full[-_]encoder[-_]small[-_]decoder|flux[-_]?2.*vae/i.test(n)) || '';
        let nodes = false;
        if (klein.length) nodes = (await Promise.all(['ReferenceLatent', 'EmptyFlux2LatentImage', 'Flux2Scheduler'].map((c) => this.json(`/object_info/${c}`).then((x) => Boolean(x?.[c])).catch(() => false)))).every(Boolean);
        const kleinReady = Boolean(klein.length && encoder && vae && nodes);
        const sdxl = [...ckpts].sort((a, b) => (/lustify/i.test(b) ? 1 : 0) - (/lustify/i.test(a) ? 1 : 0))[0] || '';
        this.cat = { address: this.address(), at: Date.now(), klein: kleinReady ? klein[0] : '', kleinFound: klein[0] || '', encoder, vae, nodes, sdxl };
        return this.cat;
    },
    problem(c) {
        if (!c.kleinFound) return 'no FLUX.2 Klein model in ComfyUI/models/diffusion_models';
        if (!c.nodes) return 'this ComfyUI is too old for FLUX.2 Klein (update it)';
        if (!c.encoder) return 'the text encoder qwen_3_8b_fp8mixed.safetensors is missing from ComfyUI/models/text_encoders';
        if (!c.vae) return 'the VAE flux2-vae.safetensors is missing from ComfyUI/models/vae';
        return '';
    },
    why(body) {
        const text = JSON.stringify(body || {});
        if (/out of memory|OutOfMemory/i.test(text)) return 'ComfyUI ran out of graphics memory: close other programs using the GPU and try again';
        if (/(unet_name|clip_name|vae_name|ckpt_name)/.test(text) && /not in list|value_not_in_list/i.test(text)) return 'ComfyUI can’t find a model file: run the setup again, restart ComfyUI and press ↻';
        if (/ReferenceLatent|EmptyFlux2LatentImage|Flux2Scheduler/.test(text) && /not found|does not exist/i.test(text)) return 'this ComfyUI is too old for FLUX.2 Klein: update it and restart';
        const nodeErrs = Object.values(body?.node_errors || {}).flatMap((n) => (n.errors || []).map((e) => e.details || e.message));
        return [body?.error?.message || body?.exception_message || (typeof body?.error === 'string' ? body.error : ''), ...nodeErrs].filter(Boolean).join(' · ').slice(0, 300);
    },
    async upload(dataUrl) {
        const comma = dataUrl.indexOf(','), mime = (/^data:([^;]+)/.exec(dataUrl) || [])[1] || 'image/png';
        const bytes = Uint8Array.from(atob(dataUrl.slice(comma + 1)), (ch) => ch.charCodeAt(0));
        const fd = new FormData();
        // named by content, so the same ❤ picture overwrites one file instead of piling up in ComfyUI's input folder
        let h = 2166136261;
        for (let i = 0; i < bytes.length; i += 7) h = Math.imul(h ^ bytes[i], 16777619) >>> 0;
        fd.append('image', new File([bytes], `handy-${h.toString(36)}-${bytes.length.toString(36)}.${IMG_EXT[mime] || 'png'}`, { type: mime }));
        fd.append('subfolder', 'likeness'); fd.append('overwrite', 'true');
        const r = await this.json('/upload/image', { method: 'POST', body: fd });
        if (!r?.name) throw new Error('ComfyUI did not accept the reference picture');
        return (r.subfolder ? `${r.subfolder}/` : '') + r.name;
    },
    // Same speed rules as Chroma Likeness's kleinSpeed() (its "Fast" setting): turbo/distilled 4 steps, CFG 1.3 for a new
    // picture and 2 from a reference (PornMaster's edit setting); an undistilled "base" file 24 steps, CFG 3.5.
    speed(unet, editing) {
        if (/base/i.test(unet) && !/turbo|distill/i.test(unet)) return { steps: 24, cfg: 3.5 };
        return { steps: 4, cfg: editing ? 2 : 1.3 };   // above CFG 1 the negative prompt counts (it's ignored at 1)
    },
    // Black Forest Labs: describe what you want. So Klein also gets this positive anatomy line (same as Chroma Likeness).
    anatomy: ' Each person has one head, one body, two arms, two legs and two hands with five fingers each, in natural proportions.',
    // Same graph as Chroma Likeness's kleinGraph(): core ComfyUI nodes only.
    kleinGraph({ unet, encoder, vae, positive, negative = '', width, height, seed, steps, cfg, refs = [] }) {
        const g = {}, at = (id, class_type, inputs) => { g[id] = { class_type, inputs }; return id; };
        at('1', 'UNETLoader', { unet_name: unet, weight_dtype: 'default' });
        let model = ['1', 0];
        if (/[-_.]kv[-_.]/i.test(unet)) model = [at('15', 'FluxKVCache', { model }), 0];
        at('2', 'CLIPLoader', { clip_name: encoder, type: 'flux2', device: 'default' });
        at('3', 'VAELoader', { vae_name: vae });
        at('4', 'CLIPTextEncode', { text: positive, clip: ['2', 0] });
        // above CFG 1 the negative prompt counts, so encode it; at CFG 1 it would be ignored, so zero-out as the template does
        if (cfg > 1 && negative) at('5', 'CLIPTextEncode', { text: negative, clip: ['2', 0] });
        else at('5', 'ConditioningZeroOut', { conditioning: ['4', 0] });
        let pos = ['4', 0], neg = ['5', 0];
        refs.forEach((name, i) => {
            const n = 20 + i * 10;
            at(String(n), 'LoadImage', { image: name });
            at(String(n + 1), 'ImageScaleToTotalPixels', { image: [String(n), 0], upscale_method: 'lanczos', megapixels: 1, resolution_steps: 1 });
            at(String(n + 2), 'VAEEncode', { pixels: [String(n + 1), 0], vae: ['3', 0] });
            pos = [at(String(n + 3), 'ReferenceLatent', { conditioning: pos, latent: [String(n + 2), 0] }), 0];
            neg = [at(String(n + 4), 'ReferenceLatent', { conditioning: neg, latent: [String(n + 2), 0] }), 0];
        });
        at('6', 'EmptyFlux2LatentImage', { width, height, batch_size: 1 });
        at('7', 'Flux2Scheduler', { steps, width, height });
        at('8', 'KSamplerSelect', { sampler_name: 'euler' });
        at('9', 'RandomNoise', { noise_seed: seed });
        at('10', 'CFGGuider', { model, positive: pos, negative: neg, cfg });
        at('11', 'SamplerCustomAdvanced', { noise: ['9', 0], guider: ['10', 0], sampler: ['8', 0], sigmas: ['7', 0], latent_image: ['6', 0] });
        at('12', 'VAEDecode', { samples: ['11', 0], vae: ['3', 0] });
        at('13', 'PreviewImage', { images: ['12', 0] });
        return g;
    },
    // Lustify (SDXL) text-to-image, with the Lustify page's settings (DMD2 files get the fast ones).
    sdxlGraph({ ckpt, positive, negative, width, height, seed }) {
        const fast = /dmd|lcm/i.test(ckpt);
        return {
            1: { class_type: 'CheckpointLoaderSimple', inputs: { ckpt_name: ckpt } },
            2: { class_type: 'CLIPTextEncode', inputs: { text: positive, clip: ['1', 1] } },
            3: { class_type: 'CLIPTextEncode', inputs: { text: negative, clip: ['1', 1] } },
            4: { class_type: 'EmptyLatentImage', inputs: { width, height, batch_size: 1 } },
            5: { class_type: 'KSampler', inputs: { model: ['1', 0], seed, steps: fast ? 8 : 30, cfg: fast ? 1 : 3.5, sampler_name: fast ? 'lcm' : 'dpmpp_2m_sde', scheduler: fast ? 'exponential' : 'karras', positive: ['2', 0], negative: ['3', 0], latent_image: ['4', 0], denoise: 1 } },
            8: { class_type: 'VAEDecode', inputs: { samples: ['5', 0], vae: ['1', 2] } },
            9: { class_type: 'PreviewImage', inputs: { images: ['8', 0] } },
        };
    },
    async run(graph) {
        const queued = await this.json('/prompt', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prompt: graph, client_id: 'handy-adaptive' }) });
        const id = queued?.prompt_id;
        if (!id) throw new Error(this.why(queued) || 'ComfyUI refused the job');
        const started = Date.now();
        for (;;) {
            await new Promise((ok) => setTimeout(ok, 1200));
            if (Date.now() - started > 600000) throw new Error('ComfyUI is still working after 10 minutes; check its window for errors');
            let h;
            try { h = await this.json(`/history/${enc(id)}`); } catch (e) { if (/couldn't reach/.test(e.message)) continue; throw e; }
            const job = h?.[id];
            if (!job) continue;
            if (job.status?.status_str === 'error') throw new Error(this.why((job.status.messages || []).find(([k]) => k === 'execution_error')?.[1] || {}) || 'ComfyUI stopped with an error');
            const img = Object.values(job.outputs || {}).flatMap((o) => o.images || [])[0];
            if (!img) { if (job.status?.completed) throw new Error('ComfyUI finished but returned no picture'); continue; }
            const q = new URLSearchParams({ filename: img.filename, subfolder: img.subfolder || '', type: img.type || 'temp' });
            const r = await nativeFetch.call(window, `${this.address()}/view?${q}`, { cache: 'no-store', credentials: 'omit' });
            const blob = await r.blob();
            if (!r.ok || !/^image\//.test(blob.type)) throw new Error('ComfyUI returned no picture');
            return blobToDataUrl(blob);
        }
    },
    // → { dataUrl, connection, usedReferences, warning? }. references: data URLs, newest last.
    async generate({ prompt, negativePrompt = '', references = [], width = 832, height = 1216 }) {
        const c = await this.catalog();
        const w = Math.round(width / 16) * 16, h = Math.round(height / 16) * 16, seed = Math.floor(Math.random() * 2 ** 32);
        if (c.klein) {
            const refs = [];
            for (const r of references.slice(-3)) refs.push(await this.upload(r));
            const text = refs.length ? `Image${refs.length > 1 ? 's 1 to ' + refs.length : ' 1'} show${refs.length > 1 ? '' : 's'} the woman to keep. ${prompt}` : prompt;
            const { steps, cfg } = this.speed(c.klein, refs.length > 0);
            const dataUrl = await this.run(this.kleinGraph({ unet: c.klein, encoder: c.encoder, vae: c.vae, positive: text + this.anatomy, negative: negativePrompt, width: w, height: h, seed, steps, cfg, refs }));
            return { dataUrl, connection: `ComfyUI (${c.klein.replace(/\.(safetensors|gguf)$/i, '')})`, usedReferences: refs.length };
        }
        if (!c.sdxl) throw new Error(`ComfyUI has no model to draw with: ${this.problem(c)}. Run the setup from the Chroma Likeness guide, restart ComfyUI and press ↻`);
        const positive = references.length ? String(prompt).replace(REF_LINE, '') : prompt;
        const dataUrl = await this.run(this.sdxlGraph({ ckpt: c.sdxl, positive: /dmd|lcm/i.test(c.sdxl) ? positive + this.anatomy : positive, negative: negativePrompt, width: w, height: h, seed }));
        return { dataUrl, connection: `ComfyUI (${c.sdxl.replace(/\.(safetensors|ckpt)$/i, '')})`, usedReferences: 0,
            ...(references.length ? { warning: `ComfyUI can’t keep her the same yet (${this.problem(c)}), so this one was drawn from her look alone.` } : {}) };
    },
};

// Live previews under a message, until Marinara renders the saved attachment itself.
const previews = {
    list: new Map(),   // url -> element
    show(messageId, url, title) {
        const el = document.querySelector(`[data-message-id="${CSS.escape(messageId)}"]`);
        if (!el || this.list.has(url)) return;
        const fig = document.createElement('figure');
        fig.className = 'handy-pic-preview'; fig.dataset.handyPic = url;
        const img = document.createElement('img'); img.src = url; img.alt = title || 'picture';
        img.addEventListener('click', () => window.open(url, '_blank', 'noopener'));
        fig.append(img);
        el.append(fig);
        this.list.set(url, fig);
        this.watch();
    },
    timer: null,
    watch() {
        if (this.timer) return;
        this.timer = setInterval(() => {
            for (const [url, fig] of this.list) {
                const host = fig.parentElement;
                const native = host && [...host.querySelectorAll('img')].some((i) => i !== fig.firstChild && (i.getAttribute('src') || '').includes(url.split('/').pop()));
                if (!host || !fig.isConnected || native) { fig.remove(); this.list.delete(url); }
            }
            if (!this.list.size) { clearInterval(this.timer); this.timer = null; }
        }, 1500);
    },
    clear() { for (const fig of this.list.values()) fig.remove(); this.list.clear(); },
};
// The browser client and native Chroma worker both read extra.handyPicture.
// Marinara merges top-level keys, but replaces entire attachment arrays.
function picturePath({ chatId, messageId, swipeIndex }) {
    const swipe = Number.isInteger(swipeIndex) ? '?swipeIndex=' + swipeIndex : '';
    return `/chats/${enc(chatId)}/messages/${enc(messageId)}/extra${swipe}`;
}
async function pictureExtra(target, releasing = false) {
    const rows = await mapi('GET', `/chats/${enc(target.chatId)}/messages?limit=60`);
    const msg = Array.isArray(rows) && rows.find(m => m.id === target.messageId);
    if (!msg || msg.role !== 'assistant' || (!releasing && msg.content !== target.original) ||
        (msg.activeSwipeIndex ?? 0) !== (target.swipeIndex ?? 0)) {
        throw new Error('The original reply changed or is no longer available');
    }
    const extra = parseMaybe(msg.extra, null);
    if (msg.extra && (!extra || typeof extra !== 'object' || Array.isArray(extra) ||
        (extra.attachments != null && !Array.isArray(extra.attachments)))) throw new Error('Unreadable reply metadata');
    return extra || {};
}
function pictureTaken(extra) {
    return chromaMedia(extra) || extra.likenessLocked || extra.hiddenFromAI || extra.hiddenFromAICharacterIds?.length ||
        extra.attachments?.some(a => a?.type === 'image' || a?.type === 'video');
}
function pictureMarker(target, state) {
    return { state, at: Date.now(), requestId: target.requestId };
}
const imageHost = {
    available: () => true,
    // Marinara's image connections, plus ComfyUI on this PC (called directly, see `comfy` above).
    async connections() {
        const list = await imageConnections().catch((e) => { if (extensionSettings[MODULE].imageConnection === LOCAL_COMFY || extensionSettings[MODULE].imageEditConnection === LOCAL_COMFY) return []; throw e; });
        return [...list, { id: LOCAL_COMFY, name: 'ComfyUI on your PC (local, free)', model: 'FLUX.2 Klein, or Lustify', edit: false, local: true }];
    },
    comfyCheck: async () => { const c = await comfy.catalog(true); return { ...c, problem: comfy.problem(c), address: comfy.address() }; },
    toDataUrl,
    veniceTest: () => venice.test(),
    // → { dataUrl, connection, usedReferences, warning? }. references: picture URLs or data URLs of the same
    // woman (pictures he liked), oldest first.
    async generate({ prompt, negativePrompt = '', references = [], width = 832, height = 1216, chatId = scene.chatId }) {
        const s = extensionSettings[MODULE];
        // ComfyUI on this PC: for new pictures when chosen above, and for pictures from her ❤ picture when chosen
        // for keeping a woman the same (or "Same as above" with ComfyUI above).
        const comfyEdit = s.imageEditConnection === LOCAL_COMFY || (!s.imageEditConnection && s.imageConnection === LOCAL_COMFY);
        if (references.length ? comfyEdit : s.imageConnection === LOCAL_COMFY) {
            const refs = [];
            for (const r of references.slice(-3)) { try { refs.push(await toDataUrl(r)); } catch (e) { console.warn('[Handy] reference skipped', e); } }
            const out = await comfy.generate({ prompt: refs.length ? prompt : String(prompt).replace(REF_LINE, ''), negativePrompt, references: refs, width, height });
            if (references.length && !refs.length) out.warning = 'Her saved reference could not be read. This picture uses her written look.';
            return out;
        }
        if (references.length > 0 && s.imageEditConnection === VENICE_EDIT) {
            try {
                const image = await toDataUrl(references[references.length - 1]);
                // multi-edit has no negative prompt. Naming body faults in the prompt can add them, so anatomy is described
                // positively (comfy.anatomy) and only the other terms (minors, text) are folded in as "Do not show".
                const keep = String(negativePrompt || '').split(',').map((x) => x.trim()).filter((x) => x && !/head|face|body|bodies|limb|arm|leg|hand|finger|anatom|proportion/i.test(x));
                const text = [prompt + comfy.anatomy, keep.length ? `Do not show: ${keep.join(', ')}.` : ''].filter(Boolean).join(' ');
                return await venice.edit({ prompt: text, image, width, height });
            } catch (e) {
                // A different connection may be remote. Only send text after explicit opt-in.
                if (!s.veniceTextFallback || !(e.status === 402 || e.status === 429 || e.status >= 500)) throw e;
                console.warn('[Handy] Venice edit failed, drawing without the reference', e);
                const out = s.imageConnection === LOCAL_COMFY ? await comfy.generate({ prompt: String(prompt).replace(REF_LINE, ''), negativePrompt, width, height }) : await this.generate({ prompt: String(prompt).replace(REF_LINE, ''), negativePrompt, references: [], width, height, chatId });
                return { ...out, warning: `Venice editing failed (${e.message}), so this one was drawn without her ❤ picture.` };
            }
        }
        const refs = [];
        for (const r of references.slice(0, 4)) { try { refs.push(await toDataUrl(r)); } catch (e) { console.warn('[Handy] reference skipped', e); } }
        const warning = references.length && !refs.length ? 'Her saved reference could not be read. This picture uses her written look.' : '';
        if (warning) prompt = String(prompt).replace(REF_LINE, '');
        const useEdit = refs.length > 0 && s.imageEditConnection && s.imageEditConnection !== VENICE_EDIT;
        const { conn, note } = await resolveImageConnection(useEdit ? s.imageEditConnection : s.imageConnection === LOCAL_COMFY ? '' : s.imageConnection, chatId, refs.length > 0);
        const name = 'handy-picture';
        let out;
        try {
            out = await mapi('POST', '/characters/avatar-generation', {
                connectionId: conn.id, name, appearance: String(prompt).slice(0, 2000), purpose: 'avatar',
                width: Math.round(width), height: Math.round(height),
                ...(refs.length ? { referenceImages: refs } : {}),
                promptOverrides: [{ id: `avatar:${name}`, prompt: String(prompt), negativePrompt: String(negativePrompt || '') }],
            });
        } catch (e) {
            // an editing model that the name didn't give away
            if (!refs.length && NEEDS_PICTURE.test(String(e.message))) throw new Error(editHelp({ ...conn, model: conn.model || 'an editing model' }));
            throw e;
        }
        if (!out || typeof out.image !== 'string' || !out.image.startsWith('data:image/')) throw new Error('the image connection returned no picture');
        return { dataUrl: out.image, connection: conn.name, usedReferences: refs.length, warning, ...(note ? { note } : {}) };
    },
    async reserve(target) {
        const extra = await pictureExtra(target);
        const note = extra.handyPicture;
        if (pictureTaken(extra) || note?.state === 'done' ||
            (note?.state === 'drawing' && Date.now() - Number(note.at || 0) < 600000)) return false;
        // This nonce identifies our own writes even if another tab is drawing.
        const bytes = crypto.getRandomValues(new Uint32Array(4));
        target.requestId = bytes.join('-');
        await mapi('PATCH', picturePath(target), { handyPicture: pictureMarker(target, 'drawing') });
        const fresh = await pictureExtra(target);
        if (fresh.handyPicture?.requestId !== target.requestId || fresh.handyPicture.state !== 'drawing')
            throw new Error('Could not confirm the picture reservation');
        return !pictureTaken(fresh);
    },
    async release(target) {
        if (!target.requestId) return;
        try {
            const note = (await pictureExtra(target, true)).handyPicture;
            if (note?.requestId === target.requestId && note.state === 'drawing')
                await mapi('PATCH', picturePath(target), { handyPicture: pictureMarker(target, 'failed') });
        } catch (e) { console.warn('[Handy] could not release the picture reservation', e); }
    },
    // Save to the chat's Gallery and attach under the message. → { url, galleryId }
    async attach(target) {
        const { chatId, messageId, dataUrl, prompt = '', title = '' } = target;
        // Marinara permits data: in img-src, but its connect-src blocks fetch(dataUrl).
        const comma = dataUrl.indexOf(',');
        const match = /^data:(image\/[\w.+-]+);base64$/i.exec(dataUrl.slice(0, comma));
        if (comma < 0 || !match) throw new Error('Expected a base64-encoded image');
        const mime = match[1].toLowerCase();
        const bytes = Uint8Array.from(atob(dataUrl.slice(comma + 1)), (c) => c.charCodeAt(0));
        const blob = new Blob([bytes], { type: mime });
        const fd = new FormData();
        fd.append('prompt', String(prompt).slice(0, 4000));
        fd.append('provider', 'image_generation'); fd.append('model', 'Handy Adaptive');
        fd.append('file', blob, `handy-picture.${IMG_EXT[mime] || 'png'}`);
        const r = await nativeFetch.call(window, `/api/gallery/${enc(chatId)}/upload`, { method: 'POST', body: fd, headers: { 'x-marinara-csrf': '1', ...adminHeaders() }, cache: 'no-store' });
        if (!r.ok) { let m = ''; try { m = (await r.json()).error || ''; } catch { /* not json */ } throw new Error(`saving to the Gallery failed (HTTP ${r.status}${m ? `: ${m}` : ''})`); }
        const saved = await r.json();
        if (messageId) {
            const entry = { type: 'image', url: saved.url, prompt: String(prompt).slice(0, 2000), galleryId: saved.id, name: title || 'picture', filename: title || 'picture' };
            // Recheck on both initial delivery and delayed repair. Another extension
            // may have filled the slot, or the user may have edited or swiped.
            const put = async () => {
                const extra = await pictureExtra(target);
                const have = extra.attachments || [];
                if (have.some(a => a?.url === saved.url)) return false;
                if (pictureTaken(extra) || (extra.handyPicture && extra.handyPicture.requestId !== target.requestId))
                    throw new Error('Another picture or reservation is already on this reply');
                await mapi('PATCH', picturePath(target), {
                    attachments: [...have, entry], handyPicture: pictureMarker(target, 'done'),
                });
                return true;
            };
            try {
                await put();
                if (chatId === scene.chatId) previews.show(messageId, saved.url, title);
                // Marinara can still be finishing the reply (agents, trackers) and then write its own copy of the message
                // over ours, which would drop the picture. Look again shortly after, and put it back if that happened.
                setTimeout(() => put().then((again) => { if (again) console.warn('[Handy] the picture was lost from the reply and has been put back'); }, (e) => console.warn('[Handy] picture check', e)), 5000);
            } catch (e) { return { url: saved.url, galleryId: saved.id, warning: `Picture saved in the Gallery but could not be attached to the reply (${e.message}).` }; }
        }
        return { url: saved.url, galleryId: saved.id };
    },
};

// ---------------------------------------------------------------- real pictures from PornPics (opt-in, local bridge)
// <pics="query"/> or <handy pics="query"/> in a reply: the local image bridge (node image-bridge/server.mjs)
// finds a matching PornPics picture, shown under the message for this browser session only. This is separate
// from the pictures she draws: these are never saved, never sent to an image model and never used as a reference.
const TEST_IMAGE_URL = 'https://placehold.co/640x360/png?text=Handy+Adaptive+Image+Test';
const imagePreviewSeen = new Set();
let lastImagePreviewAt = 0;
const IMAGE_PREVIEW_COOLDOWN = 45000;
// Same whole-query check as search links and the standalone bridge.
const PICS_BLOCK = /\b(?:teens?|teenage\w*|underage\w*|minors?|kids?|child\w*|preteen\w*|school(?:girl|boy)s?|loli\w*|shota\w*|(?:young|little)\s+(?:girl|boy|daughter|son)s?|1[0-7]|(?:[1-9]|1[0-7])[\s-]*(?:yo|years?[\s-]*old)|hidden[\s-]*cam(?:era)?s?|spycam\w*|upskirt\w*|leaked|stolen|revenge porn|drunk|passed out|asleep|unconscious|forced|rape|raped|raping|non[\s-]?con\w*|abuse)\b/i;
const pictureQuery = (content) => {
    // Models sometimes emit <pics="query"/> instead of <handy pics="query"/>. Accept both.
    const source = String(content || '');
    const patterns = [
        /<handy\b([^>]*?)\/?>(?:\s*<\/handy>)?/gi,
        /<pics\s*=\s*(["'])(.*?)\1\s*\/?\s*>/gi,
    ];
    for (const pattern of patterns) {
        for (const match of source.matchAll(pattern)) {
            const raw = pattern === patterns[1] ? match[2] : [...match[1].matchAll(/\bpics\s*=\s*(["'])(.*?)\1/gi)][0]?.[2] || '';
            if (PICS_BLOCK.test(raw)) continue;
            const cleaned = raw.toLowerCase().replace(/[^\p{L}\p{N}\s-]/gu, ' ').replace(/\s+/g, ' ').trim().slice(0, 90);
            if (cleaned) return cleaned;
        }
    }
    return null;
};

async function testInlineImage(query = null, messageId = null) {
    const status = settingsWin.find('#handy-st-image-status');
    const candidates = [
        '[data-message-id]', '[data-testid="message"]', '[data-testid="chat-message"]',
        '.chat-message', '.message', '[role="article"]',
    ];
    let target = messageId ? document.querySelector(`[data-message-id="${CSS.escape(messageId)}"]`) : null;
    for (const selector of messageId ? [] : candidates) {
        const matches = [...document.querySelectorAll(selector)].filter((el) =>
            !el.closest('#handy-st-settings, #handy_panel, #handy-toasts') &&
            el.getBoundingClientRect().width > 100 && el.getBoundingClientRect().height > 10);
        if (matches.length) { target = matches[matches.length - 1]; break; }
    }
    if (!target) {
        status.text('No recognizable chat message found. Open a conversation with at least one message, then retry.');
        compatToast('Image POC: no chat message container found', 'warning');
        return;
    }
    if (!query) document.querySelectorAll('[data-handy-image-poc]').forEach((el) => el.remove());
    const preview = document.createElement('figure');
    preview.dataset.handyImagePoc = 'true';
    preview.style.cssText = 'margin:12px 0;padding:10px;border:1px dashed #888;border-radius:8px;max-width:660px;';
    const img = document.createElement('img');
    if (!query) img.src = TEST_IMAGE_URL;
    img.alt = 'Handy Adaptive test image';
    img.style.cssText = 'display:block;width:100%;max-width:640px;height:auto;border-radius:5px;';
    img.onload = () => { status.text(query ? 'Matching image loaded from local bridge.' : 'Test placeholder loaded in chat.'); };
    img.onerror = () => { status.text('Image request failed: check browser network/CSP restrictions.'); };
    const caption = document.createElement('figcaption');
    caption.textContent = query ? `Picture search: ${query}` : 'Handy Adaptive image POC — temporary browser preview, not saved to chat';
    if (query) {
        const link = document.createElement('a');
        link.href = `https://www.pornpics.com/?q=${encodeURIComponent(query)}`;
        link.target = '_blank'; link.rel = 'noopener noreferrer';
        link.textContent = 'Open matching picture search';
        caption.append(' · ', link);
    }
    caption.style.cssText = 'font-size:12px;opacity:.8;margin-top:6px;';
    preview.append(img, caption);
    target.append(preview);
    status.text(query ? 'Searching for matching image through local bridge…' : 'Preview inserted. Waiting for image to load…');
    if (query) {
        try {
            const response = await nativeFetch('http://127.0.0.1:38765/image?q=' + encodeURIComponent(query), { signal: AbortSignal.timeout(25000) });
            if (!response.ok) throw new Error((await response.text()).slice(0, 200));
            const blob = await response.blob();
            if (!blob.type.startsWith('image/')) throw new Error('Bridge returned non-image data');
            const objectUrl = URL.createObjectURL(blob);
            img.onload = () => { URL.revokeObjectURL(objectUrl); status.text('Matching image loaded from PornPics search.'); };
            img.onerror = () => { URL.revokeObjectURL(objectUrl); status.text('Downloaded image could not be displayed.'); };
            img.src = objectUrl;
            const source = response.headers.get('X-Image-Source');
            if (source) {
                const link = document.createElement('a');
                link.href = source; link.target = '_blank'; link.rel = 'noopener noreferrer';
                link.textContent = 'Image source'; caption.append(' · ', link);
            }
        } catch (error) {
            img.remove();
            status.text('Local image bridge unavailable or search failed: ' + error.message);
            caption.prepend('Could not retrieve image. ');
        }
    }
}
settingsWin.find('#handy-st-test-image').on('click', () => testInlineImage());
settingsWin.find('#handy-st-auto-images').prop('checked', !!extensionSettings[MODULE].imagePreviewPoc).on('change', function () {
    extensionSettings[MODULE].imagePreviewPoc = this.checked;
    saveSettingsDebounced();
});
function scheduleImagePreview(messageId, content) {
    if (!extensionSettings[MODULE].imagePreviewPoc) return;
    const query = pictureQuery(content);
    if (!query || imagePreviewSeen.has(messageId) || Date.now() - lastImagePreviewAt < IMAGE_PREVIEW_COOLDOWN) return;
    imagePreviewSeen.add(messageId);
    lastImagePreviewAt = Date.now();
    const ticket = navigation;
    setTimeout(() => { if (ticket === navigation && extensionSettings[MODULE].imagePreviewPoc) void testInlineImage(query, messageId); }, 700);
}


function refreshCompatStatus() {
    const s = extensionSettings[MODULE];
    $('#handy-st-ai').text(!s.enabled || s.injectProfile === false || !promptText ? 'AI instructions: off'
        : lore.ok === true ? `AI instructions: active (lorebook “${LORE_NAME}”)`
        : lore.ok === false ? `AI instructions: ⚠ ${lore.error}` : 'AI instructions: connecting…');
}
// once the extension has built its panel: a ⚙ that opens the settings window
jQuery(() => setTimeout(() => {
    if (!$('#handy_settings_btn').length) {
        $('<i id="handy_settings_btn" class="fa-solid fa-gear" title="Settings"></i>').insertBefore('#handy_collapse')
            .on('click', () => { settingsWin.prop('hidden', !settingsWin.prop('hidden')); refreshCompatStatus(); });
    }
    refreshCompatStatus();
}, 0));

// Esc. index.js listens on `document`, but Marinara's context menus and overlays catch keys on `window` in
// the capture phase and stop them. So Esc is caught first here: it stops the device even while a Marinara
// menu is open, and Marinara still gets the key afterwards. (index.js handles the calibration arrows the
// same way itself.)
const onKeyCapture = (e) => {
    const h = window.handyAdaptive, s = extensionSettings[MODULE];
    if (h && e.key === 'Escape' && s.enabled !== false && s.escStops !== false) h.userPause('Esc');
};
window.addEventListener('keydown', onKeyCapture, true);
const flushOnHide = () => { if (saveDirty) { clearTimeout(saveTimer); void persist(); } };
const onVisChange = () => { if (document.hidden) flushOnHide(); };
document.addEventListener('visibilitychange', onVisChange);
window.addEventListener('pagehide', flushOnHide);

let renderTimer = null;
const observer = new MutationObserver(() => {
    observeChat();
    if (!renderTimer && viewingRows.size) renderTimer = setTimeout(() => { renderTimer = null; renderLinks(); }, 50);
});
observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-chat-id','data-message-id'] });
observeChat();
syncPrompt();
ensureHideRegex();
marinara.log.info('Handy Adaptive loaded (SillyTavern compatibility layer)');

marinara.onCleanup(async () => {
    if (window.fetch === hookedFetch) window.fetch = nativeFetch;
    window.removeEventListener('keydown', onKeyCapture, true);
    document.removeEventListener('visibilitychange', onVisChange);
    window.removeEventListener('pagehide', flushOnHide);
    navigation++; observer.disconnect(); clearTimeout(syncTimer); clearTimeout(renderTimer);
    try { await window.handyAdaptive?.stop?.('extension disabled'); } catch { /* best effort */ }
    clearTimeout(saveTimer); await persist();
    clearTimeout(syncTimer);
    if (selected) await syncPrompt(selected, '');
    previews.clear(); clearInterval(previews.timer);
    $('[data-handy-image-poc], [data-handy-viewing]').remove();
    $('#handy_panel, #handy_calib, #handy-st-settings, #handy-toasts').remove();
    if (ownToastr) delete window.toastr;
    delete window.handyAdaptive;
});
