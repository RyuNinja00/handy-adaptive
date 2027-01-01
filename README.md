# Handy Adaptive (SillyTavern + Marinara Engine) v0.28.0

The AI describes **what** is happening in the scene, the extension improvises **how** the device moves using motion learned from your hand-scripted videos, and your live feedback tunes it to your taste over time.

**[Download the Windows trainer](dist/handy-adaptive-trainer.zip)** · [Setup guide](TRAINING.md#hybrid-trainer-on-windows)

Extract the ZIP, start LM Studio with a vision model on port 1234 and double-click **Start Trainer.bat**. The trainer opens on this computer. Choose a folder and click **Install & train**. Import the resulting motion_library.json in Handy Adaptive. A trainer-only update does not require reinstalling the extension.

**Updating an existing trainer?** Save, exit and back up your existing installation. Merge the contents of the extracted Handy Trainer folder into the original folder. Keep your cache and environment. In step 4 choose **Sequence recovery · offline · 0.28** and **Preview changes**. The optional **Sequence recovery + verify in LM Studio · 0.28** mode checks strong remaining candidates on fresh frames. [Compare results and save the 0.28 library](TRAINING.md#personal-classifier). No extension or runtime reinstall is needed for a working 0.27 setup.

**[Adaptive matching](TRAINING.md#adaptive-matching)** is an optional comparison for saved training. Check which earlier predictions it fixes or misses, then jump to a short list of useful checks. It writes a separate library.

**[Refine from saved labels](TRAINING.md#refine-from-saved-labels)** learns from your checked examples and tests them on other videos before applying changes to a separate motion library. The original predictions remain available.

**[Automatic consensus](TRAINING.md#automatic-consensus-without-review)** can use saved evidence offline or double-check selected conflicts while training. It produces a separate library and needs no manual review.

**[Personal visual learning](TRAINING.md#personal-visual-learning)** updates when you save checked labels. Use **Best to teach first** to prioritize unfamiliar scenes and disagreements. Existing users can keep their cache and choose **Fill missing examples** to import earlier examples without running LM Studio.

## Install or update

This development build keeps the standard export available for comparison with [0.23.1](https://github.com/RyuNinja00/handy-adaptive/tree/af05ceb9a75b396aab9b6dd2c28b8efa555058a7). Use a separate installation and a copy of your cache. Select your media folder before review or refinement. Open [the behavior notes](docs/BEHAVIOR.md) for the comparison protocol and rollback steps.

**0.24.1 calibration fix.** Older builds could show a stuck-slider warning after two successful jogs on API v3. [Update the Marinara extension in place](docs/MARINARA.md#updating). Keep your Application ID, transport and saved setups. No trainer update or retraining is needed.

**Playback changes.** Act names must match a library entry after normalizing spaces, case and hyphens. The starter set includes an independent estimated `reverse_cowgirl` profile. Imported libraries replace that set. The panel warns when a request is missing and leaves playback unchanged. Use Stop to end existing motion.

**Feedback changes.** Not this rates the current motion. Less of this act toggles a request for fewer appearances in the predictive summary. Less of this scene separately rates the active visual focus. The summary has its own checkbox and preview in settings. Pacing is still optional.

- [Marinara extension](dist/handy-adaptive-marinara.zip) · [Marinara installation](docs/MARINARA.md)
- [SillyTavern extension and full trainer](dist/handy-adaptive-v0.28.0.zip) · [Complete user guide](docs/USER_GUIDE.md)

Using both extensions? Follow [Handy with Chroma Likeness](docs/MARINARA.md#using-handy-with-chroma-likeness). For Chroma Docker installations, pair client `4.5.1-server.40` with worker `0.13.2`. Handy runs in the browser. The optional [Handy trainer container](https://github.com/RyuNinja00/handy-adaptive/blob/main/docs/DOCKER.md) is separate.

See the [handoff and archive checksums](docs/HANDOFF.md#release-verification) for build details.

## Install (SillyTavern)
1. Copy the `handy-adaptive` folder into `SillyTavern/data/<your-user>/extensions/` (or `public/scripts/extensions/third-party/`), or push it to a git repo and use **Extensions → Install extension**.
2. Reload. Open **Extensions → Handy Adaptive**, paste your connection key, set your max speed and stroke limits, and click **Test connection**.
3. Train a motion library from your videos. See **[TRAINING.md](TRAINING.md)**. Until you do, it uses rough starter profiles.

## How to Use

### 1. Basic Start
1. **Connect your Handy**: Open **Extensions → Handy Adaptive** (or click the **⚙** gear icon on the floating Handy panel in Marinara), paste your Handy **Connection Key**, set your **Max speed** and **Stroke limits**, and click **Test connection**.
   - *Firmware 4 users*: Add your Handy **API v3 Application ID** and select **Buffered streaming** as the Transport for the smoothest playback.
2. **Import a Motion Library (optional to start)**: Click **Import motion_library.json** under *Motion library* if you've trained one from your scripted videos (see [TRAINING.md](TRAINING.md)). Otherwise, the extension starts with built-in starter profiles.
3. **Calibrate to your body**: Press the **📏** button on the panel (or **Calibrate to my body** in settings) to set your **tip** and **base** positions slowly and safely. On future sessions, Handy Adaptive asks whether your setup is the same before moving; save multiple positions (lying down, sitting, mount) under **Saved setups**.
4. **Start a session**: Open any 1-on-1 or group chat and send a message—the AI controls motion automatically with hidden `<handy .../>` tags, adapting to each character's style. You can also start manually at any time by choosing an act in the panel dropdown and pressing **▶**.
5. **Explore what it learned**: Open **Taste, Character & Signature Inspector** under *Learned taste* in settings to view your phase favorites (`low` / `mid` / `high`), learned category progressions, banned phrases (with one-click **Unban**), and signature move stats. Turn on **Predictive pacing** if you want the engine to automatically progress to a learned successor act whenever a stretch runs past your typical duration without a new AI tag.

### 2. Using the Feedback Buttons
While the device is moving, tap the panel buttons to steer in real time—every tap adjusts the current motion *and* trains your personal taste profile plus the active character's style:
- Use **Faster / Slower**, **Longer / Shorter**, **Tip / Base**, and **Wilder / Smoother** to dial in the exact feel. If a character's **signature move** is playing, steering it also gently evolves that move's saved settings toward your sweet spot.
- Tap **❤ Love this** when a phrase hits right (teaches phase-aware motif taste, phrase-to-phrase combos, and act progressions) or **👎 Not this** to swap away immediately (reaction-delay weighting avoids penalizing the previous phrase; three rejections retire a phrase until you unban it in the Inspector).
- Tap **🔥 I'm close** when nearing the edge, **⚡ Finish me** to start a climax build, or **🥂 Finished** to wind down gently and log your strongest learning signal.

### 3. Playing Games
1. Pick a mode from the **Game selector** near the bottom of the floating panel:
   - **Edging game** — character-led edging session with scene picks; she decides allow, ruin, or deny.
   - **Porn roulette** — switches to a new scene every few minutes; score by getting through each scene without edging.
   - **Goon trance** — slow, steady plateau where time on the edge is the score.
   - **Mommy's stamina training** — structured stamina build toward a growing time goal, ending in a long finish.
   - **Fucktoy**, **Daddy's girl**, **Two-girl rivalry**, **Watch party**, **Cuckqueen**, **Panty game**, and **Story mode** (a surprise chain of three games).
2. Press **Start**. In SillyTavern the AI opens the game automatically; in Marinara, send a short message (e.g., *"ready"*) to trigger her opening reply.
3. Follow the live game status bar and any mode-specific action buttons that appear below it (such as **Good girl** / **Yes, make daddy cum** / **Make her wait** in *Daddy's girl*, or focus choices in *Fucktoy*).
4. After finishing, tap **💧 Small**, **💦 Good**, or **🌊 Huge** if prompted so the extension learns what works best. Press **End** at any time to stop the game.

### 4. What Each Button Does

#### Safety & Live Steering (Top of Panel)
| Button / Control | What it does |
|---|---|
| **STOP** | Immediately halts the device, cancels queued reply tags, and pauses motion until you resume or start again. (**Esc**, typing `"stop"`, your safeword, or the physical button on the Handy also stop immediately.) |
| **Paused by you · Resume motion** | Appears while paused after a manual stop; resumes motion when you're ready. |
| **Hold here** | Locks in the current motion and tells the AI to stay right where it is without changing acts or intensity. |
| **Surprise me** | Asks the engine to mix things up with a fresh variation or phrase. |
| **Bring that back** | Recalls the previous scene and motion moment right before the last change. |

#### Feedback & Learning Grid
| Button | What it does |
|---|---|
| **Faster / Slower** | Steps speed up or down by ~15% right away and nudges your learned speed preference for this act (and active signature move). |
| **Longer / Shorter** | Widens or tightens stroke length by ~15% and updates your learned amplitude preference. |
| **Tip / Base** | Shifts the stroke center toward your calibrated tip or deeper toward your base. |
| **Wilder / Smoother** | Increases or decreases stroke irregularity and variation. |
| **❤ Love this** | Strong positive reward for the active phrase, phase band (`low`/`mid`/`high`), phrase transition, act progression, active character, and active signature move. |
| **👎 Not this** | Rejects the active phrase (or active detail touch without penalizing the phrase before it) and swaps immediately. Three rejections retire a phrase until unbanned in the Inspector. |
| **🔥 I'm close** | Records an edge, eases off immediately (unless in a climax push), updates your arousal pace, and tells the AI so it can edge, hold, or push you over. |
| **⚡ Finish me** | Starts a steady climax build using your proven finishing motifs (or counts as begging in edging/permission games). |
| **🥂 Finished** | Winds motion down gently (or stops at once, per settings), records the finishing act/motif/signature move, and opens the **How big?** rating buttons. |

#### Playback, Calibration & Status Controls
| Control | What it does |
|---|---|
| **Act picker + ▶** | Lets you manually pick any act in your motion library and start playing it immediately. |
| **⭐ (Save favorite)** | Saves what is currently playing—including its defining motif—as a named favorite (or as the active character's **signature move**). |
| **Favorites & signature moves menu** | Instantly replays any saved favorite or character signature move, prioritizing the active character's moves at the top. |
| **📏 (Calibrate)** | Opens the guided tip-and-base calibration wizard (starts from your last marks if already calibrated). |
| **Intensity slider** | Manually sets current intensity (`0.0` to `1.0`) in real time. |
| **Setup selector** | Switches between saved body/mount calibrations (stops motion safely first). |
| **Base ↔ Tip bar** | Shows live estimated sleeve position within your calibrated range. |
| **Arousal bar (+ BPM)** | Shows the running arousal estimate and live Bluetooth heart-rate reading if a strap is connected. |
| **Game selector + Start / End** | Picks a game mode and starts or ends the active game. |
| **💧 Small / 💦 Good / 🌊 Huge** | Appears briefly after **🥂 Finished** to rate intensity of the finish for long-term learning. |
| **⚙ (Marinara panel header)** | Opens the full Handy Adaptive settings window, including **Hide device tags in chat**, **Clean up unused Handy lorebooks**, **Predictive pacing**, and the **Taste, Character & Signature Inspector**. |

## How the AI controls it
The AI writes hidden tags, for example:
```
<handy act="blowjob" intensity="0.4" depth="0.3"/>
<handy act="blowjob" intensity="0.8" blend="handjob:0.4"/>
<handy act="cowgirl" intensity="0.6" variation="0.7"/>
<handy climax="30"/>
<handy save="Velvet Spiral"/>
<handy stop/>
```
Several tags in one reply play in order at reading pace, so a reply's build and release happen as you read them. `climax` builds steadily to a peak using what has made you finish before; `save` lets a character name a signature move it can call back with `favorite`.
It doesn't choose speeds or patterns directly. It chooses the act, how intense it is, tip vs base, and optionally a blend with other acts. The engine then builds the motion from phrases learned from your scripted videos. It starts out exploring, then increasingly chains the phrases and phrase combinations you've rated highly for that act, using your learned speed, length and depth settings. See TRAINING.md §7. The old `<handy pattern="wave" .../>` tags still work as a simple fallback (under Buffered streaming they are played by the act engine).

## Panel
STOP · Faster · Slower · Longer · Shorter · Tip · Base · Wilder · Smoother · ❤ Love this · 👎 Not this · 🔥 I'm close (edging: eases off at once and tells the AI, which decides whether to pull back, hold or push you over) · ⚡ Finish me (climax push) · 🥂 Finished (winds down gently, then stops; the strongest learning signal) · arousal bar · a live position bar (base ↔ tip) · act picker + ▶ · intensity slider · ⭐ save favorite · favorites menu · 📏 calibrate · the style of the character in control.

## Safety
- Big STOP button; **Esc** stops; a short message such as “stop”, “stop, please” or “ok halt” stops at once without waiting for the AI (“don't stop” and questions never do), and so does your optional safeword anywhere in a message; auto-stop when idle (default 10 min), on chat change and on page close. Stop holds the device where it is, and also cancels a start that is still in progress.
- A `<handy stop/>` tag cancels what earlier tags in the same reply started; a tag placed after it in the text still plays when you reach it. A typed stop cancels those waiting tags too.
- A hard max-speed (capped at 100% whatever is typed) and stroke range that no generated motion can exceed, including the first stroke of a start, wherever the device happens to be resting. Lowering either while the device is moving takes effect at the next turning point. Unticking **Enabled** stops the device.
- In streaming mode each move uses stop-on-target, so the device halts if the connection drops. After several failed commands in a row the extension stops and tells you.
- The physical button on the device always works.

## Notes
- **Buffered streaming (firmware 4, API v3)** keeps ~5 s of motion stored on the device and tops it up, so motion stays smooth on slow networks and in background tabs, and changes still land in ~½ s at a turning point. It needs an API v3 Application ID from Handy's developer portal, and falls back to Streaming if v3 isn't available.
- **Following the story**: a reply with no tag still nudges the motion from what it describes (faster, slower, deeper, pauses). It never starts or stops the device.
- **Detail touches**: flutters at the tip, slow drags and deep pulses between phrases, chosen per act and character and rated like any phrase.
- **Two characters at once**: `with="NAME"` on a tag makes two characters take turns in their own styles, or move as one.
- **Saved setups**: a calibration per position (lying down, sitting, a mount), switched from the panel.
- **Session memory**: each character keeps short recaps of your sessions and can refer back to them.
- **Games**: the *edging game* is a gooning session run by the character: dirty talk, porn scenes she picks (the Handy plays the same act), edge after edge, and she decides whether you're allowed, ruined or denied. *Porn roulette* switches to a new scene every few minutes, and you score by getting through each one without edging. *Goon trance* is a slow, hypnotic plateau where time on the edge is the score. *Mommy's stamina training* is a mommy roleplay with MILF porn and praise, working toward a stamina goal that grows with how long you last, and ending with a long, intense finish.
- **More games**: *Fucktoy* (you pick what you use, degrading talk), *Daddy's girl* (adult taboo roleplay where praise makes her bolder and she must ask before making you cum), *Two-girl rivalry* (two girls compete to edge you), *Watch party*, *Cuckqueen* (she gets off on you enjoying other women and learns your type) and the *Panty game* (cuts, fabrics, colors, and a drawer that grows). Every game hides secrets, 32 in all. After each finish you rate how big it was, so she learns what makes you cum hardest.
- **Video and picture suggestions**: she can add a link to Pornhub, xHamster or XVideos search results, or to PornPics picture results, for what she's describing. Ordinary descriptions are preserved. Queries flagged for minors or nonconsent are skipped in full.
- **Pictures she sends (Marinara)**: in the games she can show you pictures, drawn by your Marinara image connection (for example SpicyAPI's MiniMax H3) and attached under her message. Each woman keeps the same look all session. ❤ a picture and later pictures of her are drawn from it (by an editing connection, or by Venice's editing API directly), so she stays the same woman, and a cast member keeps that look in later games. Only ever invented adult women.
- **Story mode, the cast, triggers, confessions, depth levels**: a surprise chain of three games; a recurring cast of invented women; trigger phrases that are learned and saved for the finish; confession questions that feed your taste; games that deepen as you play.
- **Her voice and heart rate**: replies read aloud with a deep stroke on key words, and an optional Bluetooth heart-rate strap that drives the arousal meter and eases off before you edge.
- **Learns what gets you there**: every scene and focus she has you watch is credited with your edges, finishes, ❤ and 👎. She's told your finishers, your fastest triggers, your slow burners and your strongest themes, and uses them strategically in each game.
- **Arousal estimate**: a running guess at how close you are, from motion, time and your own signals. It is shown on the panel and given to the AI for pacing. It never claims the edge without your "I'm close", and it learns your pace.
- **Character styles**: every character gets their own way of moving the Handy (tempo, stroke length, focus, wildness, teasing, eagerness, experience), read from their card. It is refined by your feedback while they're in control and remembered per character, and it works in group chats. Inexperienced characters grow more confident over time. Cards are read by a connection profile of your choice (e.g. a local model), with a keyword reading as the fallback. View or adjust styles under *Character styles* in the settings.
- **Calibration**: *Calibrate to my body* walks you through moving the sleeve to your tip and your base; all motion is then mapped onto that range, so "tip" means your tip. A ruler button on the panel recalibrates mid-session, starting from last time's positions, and before the first motion of each session it asks whether the setup is the same (nothing moves until you answer).
- *Streaming* needs the SillyTavern tab to stay visible: browsers slow the timers of background tabs to about one per second, which reduces streaming to roughly one stroke per second. If SillyTavern will be hidden behind another tab or a full-screen window, use *Script sync*, where the device plays the script by itself.
- *Streaming* also depends on network delay. **Test connection** shows the round trip in ms. When the network can't keep up with a fast rhythm, the motion slows down smoothly; it never skips strokes or speeds past your limit.
- *Script sync* pauses for a moment each time a new script is loaded: on every change, and about every two minutes.
- *Streaming* (HDSP) and *Script sync* (HSSP) use Handy REST API v2 (firmware 3); *Buffered streaming* uses API v3 (firmware 4). Streaming reacts instantly; Script sync uploads 2-minute generated scripts and is smoother but slower to react. If an endpoint changes, the `api` and `api3` objects near the top of `index.js` are the only places to edit.
- Larger instruction-following models use the tags more reliably.

## Project layout
| path | what |
|---|---|
| `manifest.json`, `index.js`, `synth.js`, `charstyle.js`, `style.css` | the SillyTavern extension (repo root, so **Extensions → Install extension** with this repo's URL works) |
| `marinara/` | Marinara Engine support: `st-compat.js` (the slice of SillyTavern the extension uses, backed by Marinara), `compat.css`, a vendored jQuery |
| `scripts/build-marinara.mjs` | builds `dist/handy-adaptive-marinara.zip` from the unmodified extension (`npm run build:marinara`) |
| `docs/MARINARA.md` | Marinara install and usage guide |
| `trainer/trainer.py` | video + funscript → `motion_library.json` (run with no options for guided mode) |
| `Train.bat` / `train.command` | double-click to start the trainer in guided mode (Windows / macOS) |
| `docs/USER_GUIDE.md` | complete step-by-step guide (start here) |
| `TRAINING.md` | how the training and learning work |
| `tests/` | markup check, synthesizer checks, learning simulation, the extension run against a simulated Handy (`tests/device.sim.mjs`), a real-browser smoke test of the panel (`tests/browser.smoke.cjs`; skipped without Playwright), trainer end-to-end test with a mock vision model, the Marinara build in a browser against Marinara's extension runtime (`tests/marinara_e2e.mjs`) (`npm test`; needs Node, Python 3, ffmpeg) |
| `dist/` | packaged release zips: SillyTavern (`handy-adaptive-v*.zip`) and Marinara (`handy-adaptive-marinara.zip`, `marinara/`) |
| `tools/` | an earlier, separate trainer prototype; its library format is **not** compatible with this extension (kept for reference) |

Your training videos, labels, cache, generated library and exported taste profile are git-ignored so they never get committed.
