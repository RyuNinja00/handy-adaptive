# Using Handy Adaptive with Marinara Engine

Handy Adaptive also runs in [Marinara Engine](https://github.com/Pasta-Devs/Marinara-Engine). It isn't a separate port: the Marinara package contains **the same extension code** as the SillyTavern version, plus a small compatibility layer that connects it to Marinara. Every feature works the same way, including the motion library, taste learning, calibration and setups, character styles, "I'm close" / "Finish me", reply pacing and session memory. A fix or new feature in the SillyTavern version reaches Marinara with the next build.

This page replaces Parts 3–6 of the [User Guide](USER_GUIDE.md) (installing, configuring and connecting the chat side). Everything else is identical: your Handy, training and the motion library, calibration, daily use, teaching it, backups and safety.

## Why it needs "Full page access"

Marinara runs extensions in a locked sandbox by default. That sandbox blocks internet requests and hides chat messages, and Handy Adaptive needs both: it must reach the Handy's API, and it must read the AI's replies to find the `<handy/>` tags. So it uses Marinara's **Full page access** mode, which Marinara only allows for extensions you import yourself and approve by their exact code fingerprint.

Full page access means the code runs with the same access as Marinara's own page. All of the source is in this repository, and Marinara shows you the exact code before you approve it. The extension only talks to:
- the Handy API (`handyfeeling.com`), and
- your own Marinara server: its chat, character, lorebook, regex, extension-storage, image-generation and Gallery endpoints, described below.

## Step 1. Allow imported extensions (once)

1. On the computer that runs Marinara, open the `.env` file in Marinara's folder and add or change this line:
   ```
   ENABLE_EXTERNAL_EXTENSIONS=true
   ```
   Save it and **restart Marinara**.
2. In Marinara, open **Settings → Advanced → Danger Zone**. Scroll below the data-deletion controls, read the warning, and turn on **Allow third-party extension imports**.

> Using Marinara from another device, such as a phone or another PC? Managing extensions then needs the admin secret. Set `ADMIN_SECRET=…` in the server's `.env` and enter the same value under **Settings → Advanced → Admin Access**.

## Step 2. Import the extension

1. Download [Handy Adaptive for Marinara](../dist/handy-adaptive-marinara.zip) from this repository. (On GitHub, open the file and click the download button.)
2. In Marinara, open **Settings → Addons**. Under **External Extensions**, choose **Import Extension File** and pick the zip.
3. Open the new **Handy Adaptive** draft. It starts disabled. Check:
   - **Requested access** shows **Full page access**, and
   - the code is what you expect. It's built from `index.js`, `synth.js`, `charstyle.js` and `marinara/st-compat.js`, plus a private copy of jQuery 3.6.1.
4. Choose **Review and Run** and confirm, including the extra Full page access acknowledgement.

The **Handy** panel appears at the bottom-right, the same panel as in SillyTavern.

## Step 3. Set it up

1. Click **⚙** in the panel's title bar. The settings window opens. It holds the same settings SillyTavern shows in its Extensions drawer.
2. Paste your **connection key** and click **Test connection**.
3. Set **Max speed %** (start at 40–50) and the stroke limits, then go through the rest of the settings as in Part 4 of the User Guide.
4. Check that the line at the top says **AI instructions: active**.
5. Calibrate (📏 in the panel) and do the hardware test from Part 5 of the User Guide.

To train on Windows, [download the trainer ZIP](../dist/handy-adaptive-trainer.zip), extract it and open **Start Trainer.bat**. See [quick setup](../TRAINING.md#hybrid-trainer-on-windows). To use your trained motion library, use **Import motion_library.json** in the settings window. The file is the same one SillyTavern uses.

## What it adds to Marinara

The first time it runs, the extension creates two things in your Marinara library. Leave them in place.

| Item | Where | What it does |
|---|---|---|
| **Handy Adaptive (managed)** | Lorebooks | Each chat has a separate book identified by its chat ID. Its entry updates when the instructions or feedback change. Upgrading disables the legacy global book. It sits one message from the end of the chat as a system note, the same place SillyTavern puts it. |
| **Handy Adaptive: hide device tags** | Presets → Regexes | A display-only regex, so `<handy …/>` tags don't show in the chat. The model still sees its earlier tags, which helps it stay consistent. |

The **Clean up unused Handy lorebooks** button checks for managed books whose chat no longer exists. It skips books with extra entries and asks before deleting each orphan. Deletion is permanent.

If you delete either one, the extension recreates it. Click **Hide device tags in chat** for the regex, or just send a message for the lorebook. When you turn the extension off, the lorebook entry is emptied so the AI stops writing tags.

## How it works in a chat

- **Before each AI reply:** your own message is checked first. A typed "stop", your safeword, and "I'm close" or "I'm cumming" all work. Then the instructions are refreshed.
- **When a reply finishes:** the extension reads it and runs its `<handy …/>` tags, pacing them at your reading speed. If there are no tags, it follows what the text describes. Regenerated replies run their new tags. **Continue** only runs tags in the newly added text.
- **Characters:** the chat's character cards are read for each character's stroking style. In group chats, whoever wrote the tag takes control.
- **Switching chats** stops the device, as it does in SillyTavern. So do **Esc**, **STOP**, the device's own button and the idle timer.
- Requests to impersonate you are left alone.

## Differences from SillyTavern

Marinara doesn't let an extension start an AI reply or call connection profiles, so three things change:

| SillyTavern feature | In Marinara |
|---|---|
| "AI replies automatically to ❤/👎", and the AI reacting right away after **I'm close**, **Finish me** or **Finished** | The device side happens at once, as usual. The AI reacts in its **next** reply, once you send a message. The option is hidden. |
| Reading character cards with a connection profile (more accurate) | The keyword reading of the card is used. The profile option and the **Re-read with model** button are hidden. |
| Group chats: the next speaker's style goes into the prompt before they write | The prompt uses the character currently in control (the one whose tag is playing). |

Also:
- Settings and learned taste are kept in Marinara's private extension storage. A very large motion library is kept in the browser instead, so on a new browser you'll need to re-import `motion_library.json`. Export your taste profile as a backup either way.
- After **you** switch chats in Marinara, the device stops when you send your first message there, not the moment you click the other chat. Use STOP or Esc if you leave a chat mid-scene.

**Games in Marinara.** All ten games work, including their buttons, secrets, learning and the "How big?" rating. Because an extension can't start a reply here:
- After you press **Start**, send a message (anything, even "hi") and she opens the game. A toast reminds you.
- Game buttons (Good girl, Make her wait, the Fucktoy use buttons) act on the device at once. Her spoken reaction comes in her next reply, and a toast tells you once per game.
- Timed events (a roulette spin, a surprise) show a toast. Send a message to hear her side of it.
- If you open another chat, press **Start**, and then say hi, the game comes with you. A game that has already had a reply ends when you change chats.
- With search links enabled, video and picture searches appear as clickable links on the originating reply. The extension saves these links in swipe metadata and renders them on reload. A viewing game can also use its scene tag to build the video search.
- Her voice and the heart-rate sensor work in Marinara as well. The sensor needs Chrome or Edge, with Marinara opened on `localhost` (or https).

## Calibration in 0.24.1

With Buffered streaming, a working slider could trigger the stuck warning on older builds. The extension now converts fractional API v3 feedback to percentages before checking movement. Keep your Application ID and existing calibration. If motion is unexpected or the warning persists, use **STOP / cancel** and check for other active controllers before retrying. You can [update in place](#updating) without changing the trainer.

## What changes in 0.24.0

After importing the new extension, reload the tab and check the library summary. A missing category is reported and the command is skipped. **Not this** rates motion. **Less of this act** changes the optional predictive summary. **Less of this scene** rates the active visual focus. Review the summary in settings. Disable the main instructions switch to suppress the whole Handy prompt.

If the pre-reply chat history cannot be read, Handy warns you and skips commands for that reply to avoid replaying earlier instructions. When using direct Venice editing, fallback to your configured new-image connection requires a separate opt-in and only applies to billing, rate-limit and server errors. Explicitly named fictional adult speakers can now appear in pictures.

## Pictures she sends

In Marinara the games can show you pictures drawn by your own Marinara image connection. They're saved in the chat's **Gallery** and attached under her message. See **Pictures she sends** in Part 12 of the [User Guide](USER_GUIDE.md) for setup (including a second, image-editing connection that keeps a woman you ❤ looking the same, or **Venice directly**, which sends her ❤ picture to Venice's own editing API because Marinara's Venice service sends none).

**ComfyUI on your own PC (local, free).** Pick **ComfyUI on your PC (local, free)** as the **Image connection**, and leave **For keeping a woman the same** on *Same as above*. FLUX.2 Klein 9B then draws new pictures, and draws later pictures of a woman you ❤ from that picture (sent as its reference image 1). The extension calls ComfyUI directly from the page, like Venice, so no Marinara connection is needed. Set up ComfyUI with the Chroma Likeness setup (`docs/LOCAL-COMFYUI.md` in the chroma-likeness repository): both extensions share the same ComfyUI, address and model files. **ComfyUI address** can stay empty when ComfyUI runs on the same computer as Marinara; otherwise enter the address the setup shows (your PC's Tailscale address, port 8188). **Check ComfyUI** says whether FLUX.2 Klein is ready. Without Klein, an SDXL checkpoint such as Lustify still draws new pictures, from her look alone. Only pictures she drew and you ❤ are ever sent to ComfyUI as references.

Otherwise the extension draws them through Marinara's own endpoints: `POST /api/characters/avatar-generation` (the endpoint that takes a full prompt and reference pictures), `POST /api/gallery/<chat>/upload` and `PATCH /api/chats/<chat>/messages/<message>/extra`. Your API keys stay in Marinara. The picture appears under the message straight away, and Marinara shows its own copy of the attachment the next time it loads the messages.

### Using Handy with Chroma Likeness

Handy works on its own, with the Chroma browser client, or alongside its Docker worker. Compatibility was checked against [Chroma Likeness](https://github.com/RyuNinja00/chroma-likeness/tree/main) client `4.5.1-server.40` and worker [`0.13.2`](https://github.com/RyuNinja00/chroma-likeness/commit/29a2e6cb548946541e675d8f0399678ef2f841d8).

**Already on Chroma client server.40?** Keep it. Browser-only users need no worker. For Docker, pause jobs, wait for the worker to drain and back up its data. Update the existing worker using [Unraid](https://github.com/RyuNinja00/chroma-likeness/blob/main/server/UNRAID.md#upgrading-picture-controls) or [Compose](https://github.com/RyuNinja00/chroma-likeness/blob/main/server/README.md#install-or-upgrade). Check for worker 0.13.2 in the Chroma panel before resuming.

1. Enable the two extensions in Marinara and reload. In Chroma, choose browser monitoring or enable server monitoring for the chats you want. Run one worker per installation. Check its heartbeat in Chroma. Handy needs no Docker address, volume, or Chroma secrets.
2. Leave **Let her send pictures** enabled in Handy for cast pictures. Turn it off if you prefer Chroma alone to decide which replies get pictures. This leaves motion controls enabled. Turning Handy pictures off does not forward requests to Chroma.
3. For local ComfyUI, Handy’s direct connection needs an address reachable from your browser. Chroma’s optional [shared scheduler](https://github.com/RyuNinja00/chroma-likeness/tree/main/server#shared-marinara-media-scheduling-and-comfyui) uses Marinara’s connection and workflow. A Docker hostname may only work inside that network. Handy’s direct calls do not enter the worker queue. The two extensions keep their own references, ratings and provider settings.

**How they coordinate.** Handy confirms a drawing marker on the saved reply before asking a provider. Chroma defers or skips that reply. Handy yields to existing images, locked replies and Chroma jobs. If a different picture arrives while Handy is drawing, Handy keeps its result in the Gallery without replacing the other picture. A failed reservation or generation leaves motion independent. Chroma may reconsider a failed picture under its own policy.

**Limits.** Marinara merges message fields without an atomic lock. Two outstanding requests can still race, particularly when a browser reconnects after the worker has started. Conversation photos can also be separate messages. Closing the browser leaves Docker monitoring active but stops Handy’s browser-side processing. The browser client and worker 0.13.2 strip Handy controls from writer context. The worker allows 25 seconds from the reply timestamp for an explicit picture request, then checks tagged replies again before rendering and delivery. A picture rendered before a late claim may remain in the Gallery and incur a provider charge.

## Updating

1. Back up your saved settings and download the [Marinara ZIP](../dist/handy-adaptive-marinara.zip). Use this ZIP directly. The trainer and full SillyTavern archives serve different purposes.
2. **Settings → Addons → Import Extension File** and pick it. Marinara recognizes the same name and asks to update it.
3. Any code change disables the extension until you approve the new fingerprint. Choose **Review and Run** again and reload all open Marinara tabs. Confirm that only one Handy Adaptive copy is enabled.

Settings, calibration, setups, character styles and learned taste carry over. Version 0.15 disables the old global instruction book and creates a scoped book for each chat.

**A dropped connection (a phone that sleeps).** Marinara keeps writing a reply even when your phone loses the connection, and shows it when you come back. Handy Adaptive does the same: if the reply stream breaks, it keeps looking at the chat for up to 10 minutes and, as soon as the saved reply is there and has stopped changing, runs its tags as usual. Nothing is run for a reply you stopped yourself, or once you have sent another message.

## Troubleshooting

- **Calibration arrows all raise the sleeve.** Your Handy is most likely on firmware 4, reading positions on a 0–1 scale. Calibration checks this and switches by itself; if it can't tell, press **Try the other position format** on the calibration screen. With an API v3 Application ID in the settings, calibration uses the newer API instead. If ▼ raises and ▲ lowers instead, press **Flip direction** on the calibration screen. More in the User Guide, Part 5.

| Problem | Fix |
|---|---|
| No **Import Extension File** button | Do both parts of Step 1, and restart Marinara after editing `.env`. From another device, also set the admin secret. |
| The panel doesn't appear after **Review and Run** | Reload the page. Check the extension shows as enabled in **Settings → Addons**. Open the browser console (F12) and look for messages tagged `[Personal Extension Handy Adaptive]` or `[Handy]`. |
| **AI instructions: ⚠ …** in the settings window | The extension couldn't write its lorebook. From another device, set the admin secret (Step 1). Check that **Handy Adaptive (managed)** isn't locked or disabled. |
| The AI never writes tags | Check the status says *active* and the book for this chat is enabled. Check the chat's lorebook list doesn't switch it off. A larger, instruction-following model helps. |
| Tags show in the chat | Click **Hide device tags in chat** in the settings window, and check the regex is enabled under **Presets → Regexes**. |
| The instructions get cut off | Raise the managed lorebook's **Token Budget** on its Overview tab. The extension sets 8192. |
| The extension stopped after an update | Expected: approve the new code with **Review and Run**. |

## For developers

```
node scripts/build-marinara.mjs      # → dist/marinara/Handy Adaptive/ and dist/handy-adaptive-marinara.zip
node tests/marinara_e2e.mjs          # browser test against Marinara's full page runtime (Playwright)
```
The build bundles, in order: Marinara's managed timers (as `setTimeout`/`setInterval`), a private jQuery, `marinara/st-compat.js`, then `synth.js`, `charstyle.js` and `index.js` unchanged. Keep `index.js` using only the SillyTavern features listed at the top of `st-compat.js`. When it needs a new one, add a matching stand-in there.

## Local PornPics image bridge (opt-in)

The **Show real images for AI picture requests (including games)** option uses a local Node.js 20+ companion service. It is **not** bundled as an executable inside the Marinara ZIP. The ZIP contains the updated extension client; the bridge must be started separately from the repository directory:

```powershell
node image-bridge/server.mjs
```

By default it listens only on `127.0.0.1:38765`. Check `http://127.0.0.1:38765/health` in the same browser. In Handy Adaptive's ⚙ settings, enable **Show real images for AI picture requests (including games)**. When an AI reply includes `<pics="black lace thong">` or `<handy pics="black lace thong"/>`, the extension asks the bridge for a matching PornPics search result, downloads it as a browser blob and inserts it under the exact assistant message that requested it. The raw tag remains hidden by the display regex.

**Limitations:** Search uses publicly accessible HTML image candidates and may stop working if PornPics changes its markup, blocks automated requests or requires JavaScript. The first downloadable candidate is not guaranteed to match the requested description. The inserted image is temporary DOM content and is not persisted with the chat. The manual **Test inline image (POC)** button continues to show a placeholder and does not exercise the bridge. Automatic requests have a 45-second cooldown. Before searching, the query loses the same words the extension strips from search links (anything pointing at minors or non-consent). These real pictures are separate from **Pictures she sends**: they're never saved, never sent to an image model and never used as a reference for a drawn picture. Only use this feature for lawful adult material and respect site terms.

The bridge accepts HTTP and HTTPS pages on localhost, loopback, private LAN and Tailscale IP addresses by default. For named hosts or a stricter list, set `HANDY_IMAGE_ORIGINS` to a comma-separated list of exact origins, including scheme and port, before starting the bridge. This replaces the defaults. Browsers may block a loopback HTTP service from an HTTPS page depending on security settings.
