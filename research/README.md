# Handy Research for Glimmer Workshop

This is a private development companion to Handy Adaptive 0.23.0. The comparison point is [main at 052acea](https://github.com/RyuNinja00/handy-adaptive/tree/052aceaf060ee2091b190b429037e03b3327e23b). The companion works independently of the Glimmer Workshop distribution and leaves the trainer, extension, prompt, settings, models and all release ZIPs intact.

## First run on Windows

1. Sign into GitHub and [download the entire development branch ZIP](https://github.com/RyuNinja00/handy-adaptive/archive/refs/heads/dev/glimmer-research.zip). Extract All into a fresh folder, separate from the installed trainer and Workshop. The ZIPs inside dist are unchanged releases. They do not contain these tools.
2. Finish saving any reviews. Pause training for a consistent snapshot. Open **Start Glimmer Research.bat** at the root. Use **1** and choose the existing **handy_cache** folder. Python 3.10–3.13 with Tcl/Tk is sufficient. The command line also works without Tk when a folder is supplied. No model, Git, GPU, FFmpeg or online service is needed for this audit.
3. In the new results folder under your home directory, find **Handy-Research-…md**. In Glimmer Workshop, use **Add files** for this one file. Paste the contents of **First-question.txt** into a new Workshop chat with your local text model. If a filename changed on import, substitute the actual Inbox filename.
4. Ask Glimmer to rank the next tests by likely reduction in review minutes. Keep **Private-review.json** on your PC. It names up to 12 unverified cases, at least 15 seconds apart per file, with a maximum of three per analysis. It targets unresolved cases outside the consensus routes. Watch the named intervals in the existing review UI before deciding. It never applies labels.

The audit scans trusted top-level analysis JSON only. It never opens a referenced video, a visual database or the device. It creates a fresh directory in %USERPROFILE%\HandyResearchRuns. The generated Markdown and audit.json contain aggregate metrics, including built-in categories. Custom names are pooled. No paths, frame data, raw notes or credentials appear in the Markdown. Reports can still reveal preferences. Keep the files private. Workshop may have network tools enabled. Use a trusted local model and keep this work offline.

## Optional direct tools

Choose **2** to run the audit and host an independent, local MCP server on 127.0.0.1 port 18872. Keep the console open. This does not add tools to the distributed assistant or change its registration. You may use the file workflow without ever enabling a connector.

In [Unsloth Studio’s custom MCP setup](https://unsloth.ai/docs/basics/mcp), use a private test assistant or chat. Add **Handy Research** using the URL printed by the launcher. Leave OAuth disabled. Add the header named **Authorization**. Its value is **Bearer** followed by one space and the temporary token displayed in the console. Test the connection, then enable this server only where intended. A saved connector can also be visible to other chats on the same installation. Never paste this token into chat or include local registrations in distributed files. If the client rejects loopback HTTP, use option 1.

Try this request in the private local chat.

> Call inspect_training_cache, analyze_classification_errors and benchmark_frame_sampling with empty arguments. Tell me what can run unattended, what needs original videos and what we can measure. Cite the exact counters. Compare guided and fixed sampling at zero and ±150 ms. Keep accuracy separate from scripted movement. Do not change any files or use the web.

| Tool | Evidence returned |
|---|---|
| inspect_training_cache | Saved checks, provisional rows, unresolved intervals and independent source groups |
| analyze_classification_errors | Historical disagreements and pending verification evidence |
| find_redundant_labels | Same-label adjacency and source support, with no automatic removal |
| benchmark_frame_sampling | Fixed four, fixed plus shifted eight and guided four at five timing offsets |
| evaluate_classifier_accuracy | Exact historical accuracy, coverage, precision, errors and abstentions |
| compare_vision_models | Paired trial summary if two result files were supplied at startup |
| run_preservation_tests | Fresh results from the two fixed repository checks |
| generate_research_report | Full Markdown snapshot, including startup check results |

Tools take no arguments. All except the fixed test rerun use a frozen snapshot. Restart the server after saving more checks. Ctrl+C stops it and the next start generates a new token. Update or remove the local connector. Tools have no path selector, general shell, branch write, network inference, deployment or device control. The server uses stateless MCP over HTTP with JSON responses, a loopback Host check and a session token.

## How to interpret the audit

- The historical comparison uses checked rows with usable original answers. It skips stale timing, invalid replies, missing vision keys, personal shortcut results and unknown, idle, none or broad-only targets. The original confidence cutoff is 0.5. Selected reviews can overrepresent errors. Zero scored rows means no measurement. It does not erase learning.
- Source grouping uses transitive script, known media and normalized path links. The candidate count applies the 96-per-label-per-file cap before checking whether features can actually be retrieved. The snapshot cannot determine the state of an absent visual cache. The four-group minimum for a nested audit is only a starting condition.
- Timing uses stored script points and nonprovisional four-frame VLM rows lasting at least two seconds with at least 30 units of position span fully inside the trace. For each quarter, consider the midpoint and offsets of plus or minus 1/16 of the total duration. Among the 81 choices, maximize summed script span under offsets of −80, 0 and +80 ms. Prefer fewer moved points on ties. Stress-test at ±150 ms. Only the positions are simulated. The eight-frame alternative models both passes on every eligible row. Real consensus uses selective second reads.
- More span does not imply fewer classification errors. A candidate is ready for further trials when it reduces errors at matched coverage or reduces review time at matched error, across new source families. Keep the original settings available for comparison. Automatic guesses are never human votes.

## Optional blind first-pass vision comparison

This is a separate experiment for trusted, locally hosted OpenAI-compatible vision servers. It needs FFmpeg on PATH or HANDY_FFMPEG set to its executable. It uses the existing trainer prompt and parser with no learned prompt hints. It scores first-pass VLM responses, excluding later hybrid, consensus and adaptive logic. A text-only Glimmer profile cannot run this experiment. Use an actual 1.5-compatible vision projector and backend. Verify locally with a harmless image first.

**Data flow** — Only the vision command sends four decoded frames, the category menu including custom descriptions, timing and script context to the loopback port you select. No checked answer or prior prediction is sent. Use an inference service you trust to process locally. A local proxy could forward requests elsewhere. The program disables HTTP proxies and redirects for this client. An optional HANDY_RESEARCH_KEY environment variable supplies a local bearer credential. Keep it out of command history and reports.

Run these PowerShell examples from the extracted folder. Replace the example paths, model IDs and ports with the ones on your PC. Start with one checked window per label. The default is three. On a 12 GB card unload one model before starting the next. There is no automatic model switch.

```powershell
$cache = 'D:\Handy Trainer\handy_cache'
$media = 'D:\Training'
py -3.12 -I -B research/lab.py vision $cache --media-root $media --model "YOUR_QWEN_ID" --port 1234 --mode fixed --per-label 1 --send-local-frames
py -3.12 -I -B research/lab.py vision $cache --media-root $media --model "YOUR_QWEN_ID" --port 1234 --mode guided --per-label 1 --send-local-frames
# After changing to the local Glimmer vision model, use its actual server port.
py -3.12 -I -B research/lab.py vision $cache --media-root $media --model "YOUR_GLIMMER_ID" --port 8080 --mode fixed --per-label 1 --send-local-frames
```

The trial checks the original absolute video path, allowed media root and stored media ID based on path, file size and modification time. This is a metadata check. It cannot prove file contents are identical. Moved or unverified files are skipped. Only configured exact checks with motion features and sufficient script span qualify. The sample spreads across groups within each label. No frames are stored. Each trial writes a new **Private-trial.json** with hashed identifiers and answers. Hashes of known categories can be guessed. Keep trials private.

Compare the first run with the second to test timing or the first with the third to test models. Supply the printed paths in order.

```powershell
$a = 'C:\path\to\first\Private-trial.json'
$b = 'C:\path\to\second\Private-trial.json'
py -3.12 -I -B research/lab.py compare $a $b
py -3.12 -I -B research/lab.py serve $cache --compare $a $b
```

The comparator requires matching samples, truth, script features, menu, baseline and groups. With the same schedule it also requires identical decoded frame hashes. With different schedules it requires the same requested model ID. Record model builds and settings independently, as servers can alias model IDs. Invalid responses count as abstentions and are listed separately. Fully invalid runs stop. Failed requests leave previous reports alone. A fresh trial is a selected-check diagnostic. A representative, blinded holdout is still required to claim improved accuracy.

## Development and rollback

```powershell
py -3.12 -I -B research/lab.py audit $cache
py -3.12 -I -B research/lab.py verify
py -3.12 -I -B tests/research.py
```

The tests use FFmpeg, synthetic motion, fixtures, disposable directories and loopback mock inference. The research tests are included in npm test. A clean Git checkout on dev/glimmer-research can also run `py -3.12 -I -B research/lab.py branch timing-test` to create **dev/experiment-timing-test** locally. This verifies baseline ancestry and cannot check out, push, replace or merge branches. A source ZIP does not have Git history.

To roll back, stop the connector, remove its private registration and continue using the installed trainer. Remove only the separate research folder and unwanted run directories. No reinstall or cache migration is needed. Keep all future work off both main branches, including any changes to the Glimmer project itself.
