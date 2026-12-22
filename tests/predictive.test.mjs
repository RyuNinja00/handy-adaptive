// Unit and integration tests for predictive pattern learning, reaction-delay credit,
// phase-aware motif selection, signature-move recall, and Marinara character mapping.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { synthesize, pickMotif, reinforce, phaseBand, creditWeight, REWARD } from '../synth.js';
import { boot } from './sim/bench.mjs';

let passed = 0, failed = 0;
function check(name, cond, detail = '') {
    if (cond) { passed++; console.log(`ok   ${name}${detail ? `  (${detail})` : ''}`); }
    else { failed++; console.error(`FAIL ${name}${detail ? `  (${detail})` : ''}`); }
}

// 1. Reaction-delay-aware credit weighting
{
    const now = 20000;
    const current = { from: 16500, to: 20500 };      // active at tPeak (18500)
    const justEnded = { from: 15000, to: 18800 };    // ended 1.2s ago (within reaction lag)
    const older = { from: 11000, to: 14500 };        // ended 5.5s ago
    const expired = { from: 4000, to: 11000 };       // outside 8s window
    const wCur = creditWeight(current, now, 8000, 1500);
    const wEnd = creditWeight(justEnded, now, 8000, 1500);
    const wOld = creditWeight(older, now, 8000, 1500);
    const wExp = creditWeight(expired, now, 8000, 1500);
    check('creditWeight peaks on active/recent phrases and decays smoothly',
        wCur === 1 && wEnd === 1 && wOld > 0 && wOld < 0.5 && wExp === 0,
        `cur=${wCur} end=${wEnd} old=${wOld} exp=${wExp}`);
}

// 2. Explicit negative preservation under passive neutral decay
{
    const scores = { m_bad: -0.6 };
    for (let i = 0; i < 40; i++) reinforce(scores, 'm_bad', REWARD.neutral, 0.15, { preserveNegative: true });
    check('preserveNegative keeps rejected motifs negative under neutral playback',
        scores.m_bad <= -0.05, `score=${scores.m_bad.toFixed(3)}`);
    reinforce(scores, 'm_bad', REWARD.love, 0.5, { preserveNegative: false });
    check('explicit positive feedback can still rehabilitate a motif',
        scores.m_bad > 0, `score=${scores.m_bad.toFixed(3)}`);
}

// 3. Phase-band bucketing and phase-aware motif selection
{
    check('phaseBand classifies low, mid, and high phases',
        phaseBand(0.25, 0.2, false) === 'low'
        && phaseBand(0.55, 0.5, false) === 'mid'
        && phaseBand(0.85, 0.5, false) === 'high'
        && phaseBand(0.4, 0.8, false) === 'high'
        && phaseBand(0.3, 0.2, true) === 'high');

    const motifs = [
        { id: 'm_low', rate: 1.5, amp: 50, center: 60, strokes: [[300, 35], [300, 85]] },
        { id: 'm_high', rate: 1.5, amp: 50, center: 60, strokes: [[300, 35], [300, 85]] },
    ];
    const prefs = {
        motifs: { m_low: 0.4, m_high: 0.4 },
        phaseMotifs: { 'low:m_low': 1.2, 'low:m_high': -0.4, 'high:m_high': 1.2, 'high:m_low': -0.4 },
        trans: {},
    };
    let lowHits = 0, highHits = 0;
    for (let i = 0; i < 100; i++) {
        if (pickMotif(motifs, prefs, 'catA', null, 1.5, 0.1, {}, false, null, false, { phase: 'low' }).id === 'm_low') lowHits++;
        if (pickMotif(motifs, prefs, 'catA', null, 1.5, 0.1, {}, false, null, false, { phase: 'high' }).id === 'm_high') highHits++;
    }
    check('pickMotif adapts motif choice to session phase band',
        lowHits >= 85 && highHits >= 85, `lowHits=${lowHits}% highHits=${highHits}%`);
}

// 4. Transition chain learning and untried liked-pair curiosity
{
    const motifs = [
        { id: 'm1', rate: 1.5, amp: 50, center: 60, strokes: [[300, 35], [300, 85]] },
        { id: 'm2', rate: 1.5, amp: 50, center: 60, strokes: [[300, 35], [300, 85]] },
        { id: 'm3', rate: 1.5, amp: 50, center: 60, strokes: [[300, 35], [300, 85]] },
    ];
    const prefs = { motifs: { m1: 0.8, m2: 0.8, m3: 0.8 }, trans: { 'm1>m2': 1.0, 'm1>m3': -0.3 } };
    let chainHits = 0;
    for (let i = 0; i < 100; i++) {
        if (pickMotif(motifs, prefs, 'catA', 'm1', 1.5, 0.1, {}, false, null, false).id === 'm2') chainHits++;
    }
    check('learned positive transition strongly guides next motif',
        chainHits >= 85, `m1->m2=${chainHits}%`);
}

// 5. Signature move motif recall in synthesize()
{
    const motifs = Array.from({ length: 8 }, (_, i) => ({
        id: 'sig_' + i, rate: 1.5, amp: 45, center: 60,
        strokes: [[320, 38], [320, 82], [320, 38], [320, 82]],
    }));
    const lib = { acts: { handjob: { rate: { mean: 1.5 }, amp: { mean: 45 }, center: { mean: 60 }, irregularity: 0.2, asym: 1.0, pause_frac: 0.05, amp_std: 5, motifs } } };
    const prefs = { acts: { handjob: { rateMul: 1, ampMul: 1, centerShift: 0, variation: 0.35, score: 0.5, n: 10, loves: 5 } }, motifs: {}, trans: {}, exploreBias: 0.4 };
    let recalled = 0;
    for (let i = 0; i < 40; i++) {
        const res = synthesize({ lib, intent: { act: 'handjob', intensity: 0.5, preferMotif: 'sig_5' }, prefs, limits: { maxVel: 490 }, durationMs: 12000 });
        if (res.used.some((u) => u.motif === 'sig_5')) recalled++;
    }
    check('signature move recall channels its defining motif',
        recalled >= 32, `recalled ${recalled}/40`);
}

// 6. End-to-end integration: signature move stats, predictive taste brief, act transitions, character dislikes
{
    const motifs = Array.from({ length: 6 }, (_, i) => ({
        id: 'm_' + i, rate: 1.5, amp: 45, center: 60,
        strokes: [[330, 38], [330, 82], [330, 38], [330, 82]],
    }));
    const lib = {
        acts: {
            handjob: { rate: { mean: 1.5 }, amp: { mean: 45 }, center: { mean: 60 }, irregularity: 0.2, asym: 1.0, pause_frac: 0.05, amp_std: 5, motifs },
            blowjob: { rate: { mean: 1.6 }, amp: { mean: 48 }, center: { mean: 68 }, irregularity: 0.2, asym: 1.0, pause_frac: 0.05, amp_std: 5, motifs },
        },
    };
    const h = await boot({
        seed: 77,
        settings: { library: lib, injectProfile: true },
    });
    Object.assign(h.st, {
        characters: [{ name: 'Aria', avatar: 'marinara:aria-1', description: 'playful and teasing partner' }],
        characterId: 0,
    });
    h.message('<handy act="handjob" intensity="0.5"/>', { name: 'Aria', original_avatar: 'marinara:aria-1' });
    await h.advance(5000);
    h.H.feedback('love');
    await h.advance(3000);
    // Transition to blowjob and love it -> should learn handjob>blowjob transition
    h.message('<handy act="blowjob" intensity="0.65"/>', { name: 'Aria', original_avatar: 'marinara:aria-1' });
    await h.advance(4000);
    h.H.feedback('love');
    await h.advance(2000);

    const pr = h.st.extensionSettings.handy_adaptive.profile;
    check('act transition score recorded on positive shift',
        (pr.actTrans?.['handjob>blowjob'] ?? 0) > 0, `score=${pr.actTrans?.['handjob>blowjob']}`);
    check('phaseMotifs populated during feedback',
        Object.keys(pr.phaseMotifs || {}).length > 0, `entries=${Object.keys(pr.phaseMotifs || {}).length}`);

    // Character saves signature move with motif + stats and recalls it
    h.message('Let me try something special. <handy save="Aria Special"/>', { name: 'Aria', original_avatar: 'marinara:aria-1' });
    await h.advance(1000);
    const favs = pr.favorites || [];
    const sig = favs.find((m) => m.name === 'Aria Special');
    check('signature move captures owner, defining motif, and stats container',
        Boolean(sig && sig.owner === 'marinara:aria-1' && sig.stats && typeof sig.stats.uses === 'number'), `owner=${sig?.owner ?? 'none'} motif=${sig?.motif ?? 'none'}`);

    h.message('Back to it. <handy favorite="Aria Special"/>', { name: 'Aria', original_avatar: 'marinara:aria-1' });
    await h.advance(3000);
    h.H.feedback('love');
    await h.advance(1000);
    check('signature move playback tracks uses and loves',
        sig.stats.uses >= 1 && sig.stats.loves >= 1, `uses=${sig.stats.uses} loves=${sig.stats.loves}`);

    const prompt = h.st.prompts.filter(Boolean).pop() || '';
    check('AI prompt includes PREDICTIVE TASTE brief and signature stats',
        prompt.includes('PREDICTIVE TASTE:') && prompt.includes('Aria Special'),
        `hasPredictive=${prompt.includes('PREDICTIVE TASTE:')} hasSig=${prompt.includes('Aria Special')}`);
}

// 7. Marinara st-compat.js structural contract check
{
    const compat = fs.readFileSync(new URL('../marinara/st-compat.js', import.meta.url), 'utf8');
    check('marinara/st-compat.js wires GROUP_MEMBER_DRAFTED, charId fallback, refreshUi, and hide flush',
        compat.includes("GROUP_MEMBER_DRAFTED: 'group_member_drafted'")
        && compat.includes('chat.characterId')
        && compat.includes('refreshUi?.()')
        && compat.includes('visibilitychange')
        && compat.includes('pagehide'));
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
