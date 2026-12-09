#!/usr/bin/env bash
# Tests docker/install-unraid.sh without Docker or the network: stand-in `docker` and `curl` commands record
# what they are asked to do. Runs the installer under dash/sh and under bash (Unraid's sh is bash).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
REPO_SCRIPT="$REPO/docker/install-unraid.sh"
W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
FAILS=0
ok()   { echo "  ok: $1"; }
fail() { echo "  FAIL: $1"; FAILS=$((FAILS + 1)); }
check() { if eval "$2"; then ok "$1"; else fail "$1"; fi; }

# The installer is run from a lone copy (as when piped from curl), so it has to download the code.
mkdir -p "$W/solo"; cp "$REPO_SCRIPT" "$W/solo/install-unraid.sh"; SCRIPT="$W/solo/install-unraid.sh"

# A fake GitHub tarball holding the files the installer needs.
mkdir -p "$W/tarsrc/repo-abc/trainer" "$W/tarsrc/repo-abc/docker"
cp "$REPO/trainer/trainer.py" "$W/tarsrc/repo-abc/trainer/"
cp "$REPO/docker/Dockerfile" "$REPO/docker/install-unraid.sh" "$W/tarsrc/repo-abc/docker/"
tar -czf "$W/fake.tgz" -C "$W/tarsrc" repo-abc

BIN="$W/bin"; mkdir -p "$BIN"
cat > "$BIN/docker" <<'EOF'
#!/bin/sh
# Records every call, one line each, arguments separated by spaces.
echo "$*" >> "$FAKE_LOG"
case "$1" in
  info) [ "${FAKE_DOCKER_DOWN-}" = 1 ] && exit 1; exit 0 ;;
  inspect)
    case "$*" in
      *State.Status*) echo "${FAKE_STATE:-running}"; exit 0 ;;
      *State.ExitCode*) echo "${FAKE_EXIT:-0}"; exit 0 ;;
      *) [ "${FAKE_EXISTING-}" = 1 ] && exit 0; exit 1 ;;
    esac ;;
  build) [ "${FAKE_BUILD_FAIL-}" = 1 ] && exit 1; exit 0 ;;
  logs) echo "fake trainer output"; exit 0 ;;
  *) exit 0 ;;
esac
EOF
cat > "$BIN/curl" <<'EOF'
#!/bin/sh
echo "curl $*" >> "$FAKE_LOG"
out=; url=; auth=
while [ $# -gt 0 ]; do
  case $1 in
    -o) out=$2; shift ;;
    -H) auth=$2; shift ;;
    -m) shift ;;
    -*) ;;
    *) url=$1 ;;
  esac
  shift
done
case $url in
  */models) [ "${FAKE_VLM_OK:-1}" = 1 ] && exit 0; exit 7 ;;
  https://api.github.com/*)
    if [ "${FAKE_PRIVATE-}" = 1 ] && [ "$auth" != "Authorization: Bearer secret-token" ]; then exit 22; fi
    cp "$FAKE_TARBALL" "$out"; exit 0 ;;
esac
exit 22
EOF
chmod +x "$BIN/docker" "$BIN/curl"
export FAKE_TARBALL="$W/fake.tgz"

# run_install SHELL [VAR=value ...] [-- installer args]; sets RUN, LOG, OUT, RC. SCRIPT is the file to run.
n=0
run_install() {
  local sh=$1; shift
  local vars=() args=()
  while [ $# -gt 0 ] && [ "$1" != "--" ]; do vars+=("$1"); shift; done
  [ "${1-}" = "--" ] && shift
  args=("$@")
  n=$((n + 1))
  RUN="$W/run$n"; mkdir -p "$RUN/share"
  LOG="$RUN/calls.log"; : > "$LOG"
  OUT="$RUN/out.txt"
  ( cd "$RUN" && env -i PATH="$BIN:/usr/bin:/bin" HOME="$RUN" FAKE_LOG="$LOG" FAKE_TARBALL="$FAKE_TARBALL" \
      HANDY_APPDATA="$RUN/appdata" HANDY_SRC="$RUN/src" HANDY_WAIT=0 SHARE="$RUN/share" "${vars[@]}" \
      $sh "$SCRIPT" "${args[@]}" >"$OUT" 2>&1 < /dev/null )
  RC=$?
}
runline() { grep '^run ' "$LOG" | head -n 1; }

for SH in "sh" "bash --posix"; do
  echo "== installer under: $SH"

  echo "- first install, public repository, address typed without http:// and /v1"
  run_install "$SH" VLM_URL=192.168.1.50:11434 VLM_MODEL=qwen3-vl
  check "exits 0" '[ $RC = 0 ]'
  check "downloads the tarball" 'grep -q "api.github.com/repos/RyuNinja00/handy-adaptive/tarball/main" "$LOG"'
  check "no token sent when none given" '! grep -q "Authorization" "$LOG"'
  check "builds with the Dockerfile" 'grep -q "^build -q -f docker/Dockerfile -t handy-trainer \." "$LOG"'
  check "runs as Unraid user with init" 'runline | grep -q -- "--init --user 99:100"'
  check "adds http:// and /v1" 'runline | grep -q -- "-e VLM_URL=http://192.168.1.50:11434/v1"'
  check "passes the model" 'runline | grep -q -- "-e VLM_MODEL=qwen3-vl"'
  check "share is read-only /data" 'runline | grep -q -- "-v $RUN/share:/data:ro"'
  check "results folder is /config" 'runline | grep -q -- "-v $RUN/appdata:/config"'
  check "publishes the control port" 'runline | grep -q -- "-p 8765:8765"'
  check "Unraid WebUI label" 'runline | grep -q -- "net.unraid.docker.webui=http://\[IP\]:\[PORT:8765\]/"'
  check "train once does not restart by itself" 'runline | grep -q -- "--restart no"'
  check "settings saved" 'grep -q "^VLM_URL=http://192.168.1.50:11434/v1$" "$RUN/appdata/install.env"'
  check "update script saved" '[ -x "$RUN/appdata/install.sh" ]'
  check "prints the control page" 'grep -q ":8765/" "$OUT"'
  check "no old container to remove" '! grep -q "^stop" "$LOG"'

  echo "- update: saved settings are reused, old container replaced, newest code downloaded again"
  APP="$RUN/appdata"; SRCD="$RUN/src"
  run_install "$SH" FAKE_EXISTING=1 HANDY_APPDATA="$APP" HANDY_SRC="$SRCD"
  check "exits 0 with no variables" '[ $RC = 0 ]'
  check "reuses the saved address" 'runline | grep -q -- "-e VLM_URL=http://192.168.1.50:11434/v1"'
  check "stops the old container before replacing it" 'grep -q "^stop -t 60 handy-trainer" "$LOG" && grep -q "^rm handy-trainer" "$LOG"'
  check "stop comes before run" '[ "$(grep -n "^stop" "$LOG" | head -1 | cut -d: -f1)" -lt "$(grep -n "^run" "$LOG" | head -1 | cut -d: -f1)" ]'

  echo "- the saved update script works on its own (as the printed command says)"
  SCRIPT_BAK=$SCRIPT; SCRIPT="$APP/install.sh"
  run_install "$SH" HANDY_APPDATA="$APP" HANDY_SRC="$SRCD"
  SCRIPT=$SCRIPT_BAK
  check "exits 0 with no variables" '[ $RC = 0 ] && grep -q "api.github.com" "$LOG"'

  echo "- rescan hours keep it running across restarts"
  run_install "$SH" VLM_URL=http://pc:1234/v1 WATCH_HOURS=6
  check "restart unless-stopped" 'runline | grep -q -- "--restart unless-stopped"'
  check "passes the hours" 'runline | grep -q -- "-e WATCH_HOURS=6"'
  check "keeps a full /v1 address as is" 'runline | grep -q -- "-e VLM_URL=http://pc:1234/v1 "'

  echo "- private repository"
  run_install "$SH" VLM_URL=pc:11434 FAKE_PRIVATE=1
  check "stops with the token instructions" '[ $RC != 0 ] && grep -q "read-only GitHub token" "$OUT"'
  check "does not build or run" '! grep -q "^build\|^run" "$LOG"'
  run_install "$SH" VLM_URL=pc:11434 FAKE_PRIVATE=1 GITHUB_TOKEN=secret-token
  check "works with the token" '[ $RC = 0 ] && grep -q "Authorization: Bearer secret-token" "$LOG"'
  check "token saved privately" '[ "$(stat -c %a "$RUN/appdata/install.env")" = 600 ] && grep -q "^GITHUB_TOKEN=secret-token$" "$RUN/appdata/install.env"'
  check "token never printed" '! grep -q secret-token "$OUT"'

  echo "- things that should stop with a plain message"
  run_install "$SH"
  check "no model address (no terminal to ask on)" '[ $RC != 0 ] && grep -q "vision model address is needed" "$OUT" && ! grep -q "^run" "$LOG"'
  run_install "$SH" VLM_URL=pc:11434 SHARE="$W/missing"
  check "missing share" '[ $RC != 0 ] && grep -q "is not a folder" "$OUT" && ! grep -q "^build" "$LOG"'
  run_install "$SH" VLM_URL=pc:11434 FAKE_DOCKER_DOWN=1
  check "Docker not running" '[ $RC != 0 ] && grep -q "Docker is not running" "$OUT"'
  run_install "$SH" VLM_URL=pc:11434 PORT=abc
  check "bad port" '[ $RC != 0 ] && grep -q "port must be a number" "$OUT"'
  run_install "$SH" VLM_URL=pc:11434 FAKE_BUILD_FAIL=1
  check "build failure explained, container not started" '[ $RC != 0 ] && grep -q "did not build" "$OUT" && ! grep -q "^run" "$LOG"'
  run_install "$SH" VLM_URL=pc:11434 FAKE_STATE=exited FAKE_EXIT=1
  check "trainer that stops at once shows its log" '[ $RC != 0 ] && grep -q "fake trainer output" "$OUT"'
  run_install "$SH" VLM_URL=pc:11434 FAKE_STATE=exited FAKE_EXIT=0
  check "trainer that finished at once is fine" '[ $RC = 0 ] && grep -q "finished already" "$OUT"'
  run_install "$SH" VLM_URL=pc:11434 FAKE_VLM_OK=0
  check "unreachable model only warns" '[ $RC = 0 ] && grep -q "nothing answered" "$OUT"'

  echo "- remove"
  run_install "$SH" FAKE_EXISTING=1 -- --remove
  check "removes container and image, keeps training" '[ $RC = 0 ] && grep -q "^rm handy-trainer" "$LOG" && grep -q "^rmi handy-trainer" "$LOG" && grep -q "still in" "$OUT"'

  echo "- from a checkout, nothing is downloaded"
  SCRIPT_BAK=$SCRIPT; SCRIPT=$REPO_SCRIPT
  run_install "$SH" VLM_URL=pc:11434
  SCRIPT=$SCRIPT_BAK
  check "uses this repository copy" '[ $RC = 0 ] && ! grep -q "api.github.com" "$LOG" && grep -q "this script is in" "$OUT"'
done

echo
if [ "$FAILS" = 0 ]; then echo "ALL OK"; else echo "$FAILS FAILED"; exit 1; fi
