# Training on a big library, in Docker (Unraid)

For a library of hundreds of videos, run the trainer as a container on your server. It searches your **Private**
share, every folder in it, finds each video's script, and trains on the ones it hasn't trained on yet. It doesn't
list what it finds. You get one summary, then one line per video as it trains.

```
Found 412 video(s) in 87 folder(s): 380 with a script, 32 left out (listed in /config/handy_cache/unpaired.txt).
  322 already trained (skipped), 58 to train.
[1/58] scene01.mp4
    done in 4:12  (blowjob 130s, handjob 90s)
...
Library saved to /config/motion_library.json. Import it in Handy Adaptive.
```

## What it needs

- **A vision model on another machine.** The server has no GPU, so the model runs on your PC (Ollama or LM Studio),
  which has to be on while it trains. For Ollama, set `OLLAMA_HOST=0.0.0.0` on the PC (then restart Ollama) so the
  server can reach it, and allow port 11434 through the PC's firewall. Use the PC's address on your network or its
  Tailscale address: `http://<address>:11434/v1`. The model name is whatever `ollama list` shows.
- **Your Private share**, mounted into the container **read-only**. The trainer only reads it.
- **A folder for the results**, such as `/mnt/user/appdata/handy-trainer`. It holds `handy_cache` (everything
  learned) and `motion_library.json`. **Back it up**: once you delete a video, its training exists only there.

## Set it up: one command

Open the Unraid terminal (the `>_` button at the top right of the Unraid page). It needs two things from you:
the address of the PC that runs the vision model, and a read-only GitHub token (this repository is private, so
the server has to prove it may download it).

**1. Make a token (once).** On GitHub: Settings → Developer settings → Personal access tokens → Fine-grained
tokens → Generate new token. Under *Repository access* choose **Only select repositories** and pick
`handy-adaptive`. Under *Permissions → Repository permissions* set **Contents** to **Read-only**. Pick an expiry
you are comfortable with, generate it, and copy it (it starts with `github_pat_`).

**2. Paste this** in the Unraid terminal, with your token and your PC's address (Ollama's port is 11434):
```
export GITHUB_TOKEN=github_pat_PASTE_YOURS_HERE
export VLM_URL=192.168.1.50:11434
curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" https://raw.githubusercontent.com/RyuNinja00/handy-adaptive/main/docker/install-unraid.sh | sh
```
If you leave out `VLM_URL` the installer asks for it. The model name is `gemma4` unless you also set
`VLM_MODEL` (the name `ollama list` shows).

That is all. The installer checks Docker and your **Private** share, downloads the newest code, builds the image,
starts the container with the right folders, and prints the address of the Pause / Resume page. It also adds the
**WebUI** link on the Unraid Docker tab. The first build takes a few minutes. It does not print every video: you
see the same summary and one line per video as below.

It remembers your answers (and the token, in `/mnt/user/appdata/handy-trainer/install.env`, readable only by
root). To **update** later, or to start it again after a reboot, run:
```
sh /mnt/user/appdata/handy-trainer/install.sh
```
That downloads the newest code, rebuilds, and replaces the container. Your training is never touched. Other
forms: add `--reconfigure` to change the model address, model name, share, port or rescan hours, or `--remove`
to delete the container and image (your training stays in `/mnt/user/appdata/handy-trainer`).

Things to know:
- Defaults: share `/mnt/user/Private`, results in `/mnt/user/appdata/handy-trainer`, page on port `8765`. Change
  them with `SHARE=…`, `PORT=…` (before the `curl` line) or `--reconfigure`.
- `WATCH_HOURS=6` keeps the container running and looks for new videos every 6 hours; Docker then also
  restarts it after a reboot (restart policy "unless stopped"). With the default (0) it trains once and stops, so after a reboot run the update
  command above to carry on (a paused run stays paused until you press Resume).
- If the PC is off or Ollama does not answer, the installer says so and still starts the container; the trainer
  stops with the same message until the PC is ready, and you run the update command again.
- The token only needs to stay valid for updates. If it expires, make a new one and run the install lines again.

### Set it up by hand instead

1. Copy this repository to the server: download it as a ZIP from GitHub and unzip it to, say,
   `/mnt/user/appdata/handy-adaptive-src`. (If the server has `git`, clone it instead.)
2. Build the image from the Unraid terminal:
   ```
   cd /mnt/user/appdata/handy-adaptive-src
   docker build -f docker/Dockerfile -t handy-trainer .
   ```
   Build it again after updating the repo.
3. Start it. Pick one:
   - **Unraid template.** Copy `docker/unraid-template.xml` to
     `/boot/config/plugins/dockerMan/templates-user/my-handy-trainer.xml`. On the Docker tab choose **Add Container**
     and pick `handy-trainer`. Check the four paths and settings and press Apply.
   - **Compose** (Compose Manager plugin): edit the three `CHANGE` lines in `docker/docker-compose.yml`, then
     `docker compose -f docker/docker-compose.yml up --build`.
   - **Plain command:**
     ```
     docker run --rm --init --user 99:100 --name handy-trainer \
       -e VLM_URL=http://192.168.1.50:11434/v1 -e VLM_MODEL=gemma4 \
       -v /mnt/user/Private:/data:ro -v /mnt/user/appdata/handy-trainer:/config \
       handy-trainer
     ```

Watch it with **Logs** on the Docker tab (or `docker logs -f handy-trainer`).

## How it picks and skips videos

- **Folders.** Every sub-folder of the share is searched. Hidden folders, `#recycle`, and the `._name` files macOS
  leaves on network shares are ignored.
- **Pairing.** A video's script has the **same name** (capitals and accent forms don't matter; `name.mp4.funscript`
  also works). It must be in the **same folder**, or in a **parallel folder with the same name** (for example
  `Videos/Creator/scene.mp4` and `Scripts/Creator/scene.funscript`), or be the **only** script with that name
  anywhere. If it isn't clear, the video is left out and listed in `unpaired.txt` in the results folder: a wrong
  pairing would teach the wrong motion, so it never guesses. A script is never shared by videos in different folders.
- **Length check.** A script that runs more than 30 seconds past the end of its video can't be that video's script
  (or is for a longer cut), so it isn't trained on and is listed in `unpaired.txt` with the reason.
- **Already trained.** A video is recognised by what its script *does*, not its name or folder. Videos you've moved,
  renamed or copied aren't trained twice, and neither are ones whose videos you've deleted. A run that was stopped
  part-way carries on where it stopped. If you save a newer `labels.csv` for a video, it's applied again, with no new
  questions to the model.
- **The library only counts finished videos.** One that was stopped part-way is left out until it's finished.
- **A refusing model.** If the vision model gives no usable answer for half or more of a video's slices (some models refuse explicit images), that video is not counted as trained, and a warning shows. After three in a row the run stops with an explanation instead of spending hours on nothing. Switch to a different vision model and start it again: those videos are asked again.
- **A bad script** (unreadable, or under four moves) is counted and skipped; one broken file never stops the rest.

## Pause and Resume

Open the control page at `http://<server address>:8765/` (on Unraid, the container's **WebUI** link). It shows
what the trainer is doing and has two buttons.

- **Pause and save** stops at once. It writes `motion_library.json` from the videos that are **finished** (a
  half-done video is left out of the library, but its progress is kept) and puts a dated copy in `exports/` next to
  it. The page lists the copies for download. The newest 10 are kept.
- **Resume** carries on where it stopped, with the half-done video continuing from its last saved slice.

Pausing is remembered on disk. If the server or container restarts while paused, it **stays paused** until you press
Resume. If it restarts without having been paused (a reboot, a power cut), it carries on by itself: progress is saved
after every slice, so at most the slice in progress is repeated. The page has no password, so keep the port on your
home network or Tailscale and don't forward it.

Stopping is safe: `docker stop` (or Stop in Unraid) saves what's done and the next start carries on. If the
vision model can't be reached the run stops with its error message; fix that and start it again.

## Running it again later

Add new videos and scripts anywhere in the share and start the container again: it trains only the new ones, then
rebuilds `motion_library.json` from everything. Or leave it running and let it look for new files itself: set
**Rescan every N hours** (`WATCH_HOURS`), for example `6`.

Options go after the image name, for example a smaller window or a quick trial run on 5 videos:
```
docker run ... handy-trainer /data --window 6 --frames 6 --limit 5
```
`--no-build` trains without rebuilding the library. `--verbose` shows every slice. `--help` lists the rest.

## Using the result

`motion_library.json` is in your results folder. Import it in the extension (Extensions → Handy Adaptive → Import
motion_library.json), as in [TRAINING.md](../TRAINING.md#6-load-it-in-sillytavern). Your exported taste profile is
used if you save it as `handy-profile.json` in the results folder.

The label review page isn't part of the container. To correct a video's labels, save a `<video>.labels.csv` next to
the video, or as `<name>.labels.csv` in `handy_cache`, and start the container again.

## If something's wrong

- **"is not a folder (is the share mounted?)"**: check the `/data` path in the container settings.
- **"The vision model had a problem"**: the message above it says what the server answered. Usually the PC is off,
  Ollama isn't listening on the network, or the model name is wrong.
- **Videos missing from the count**: look in `unpaired.txt` in the results folder. It says why each was left out.
- **"folder(s) could not be read"**: the container's user can't open some folders; fix their permissions.
- **Can't write to the results folder**: the container runs as Unraid's `nobody` user (99:100). Let that user write
  to the folder, or change `--user`.
