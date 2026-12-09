#!/bin/sh
# Handy Adaptive trainer: one-command install and update for Unraid. See docs/DOCKER.md.
#
#   export GITHUB_TOKEN=github_pat_...        (read-only token; the repository is private)
#   curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" \
#     https://raw.githubusercontent.com/RyuNinja00/handy-adaptive/main/docker/install-unraid.sh | sh
#
# Run it again at any time to update. It downloads the newest code, rebuilds the image and replaces the
# container. Your training (in the results folder) is never touched.
#
# Options:   --reconfigure   ask the questions again (model address, model name, share, port, rescan)
#            --remove        stop and delete the container and image (your training is kept)
# Settings can also be given as variables: VLM_URL VLM_MODEL WATCH_HOURS SHARE PORT GITHUB_TOKEN
set -eu

NAME=handy-trainer
IMAGE=handy-trainer
REPO=${HANDY_REPO:-RyuNinja00/handy-adaptive}
BRANCH=${HANDY_BRANCH:-main}
APPDATA=${HANDY_APPDATA:-/mnt/user/appdata/handy-trainer}
SRC=${HANDY_SRC:-/mnt/user/appdata/handy-adaptive-src}
CONF=$APPDATA/install.env
RECONFIG=0
REMOVE=0

say() { printf '%s\n' "$*"; }
warn() { printf 'Warning: %s\n' "$*"; }
die() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }

have_tty() { (: </dev/tty) 2>/dev/null; }

# ask VAR "question" "default": keeps a value that is already set, unless --reconfigure.
ask() {
  eval "cur=\${$1-}"
  if [ -n "$cur" ] && [ "$RECONFIG" != 1 ]; then return 0; fi
  def=${cur:-$3}
  ans=
  if have_tty; then
    printf '%s%s: ' "$2" "${def:+ [$def]}" >/dev/tty
    IFS= read -r ans </dev/tty || ans=
  fi
  eval "$1=\${ans:-\$def}"
}

# Saved answers from the last install. Anything already set (a variable on the command line) wins.
load_saved() {
  [ -f "$CONF" ] || return 0
  while IFS='=' read -r k v; do
    case $k in VLM_URL|VLM_MODEL|WATCH_HOURS|SHARE|PORT|GITHUB_TOKEN) ;; *) continue ;; esac
    eval "cur=\${$k-}"
    [ -n "$cur" ] || eval "$k=\$v"
  done < "$CONF"
}

save_conf() {
  ( umask 077
    {
      printf 'VLM_URL=%s\n' "$VLM_URL"
      printf 'VLM_MODEL=%s\n' "$VLM_MODEL"
      printf 'WATCH_HOURS=%s\n' "$WATCH_HOURS"
      printf 'SHARE=%s\n' "$SHARE"
      printf 'PORT=%s\n' "$PORT"
      [ -z "${GITHUB_TOKEN-}" ] || printf 'GITHUB_TOKEN=%s\n' "$GITHUB_TOKEN"
    } > "$CONF" )
}

fetch() { # url, output file
  if [ -n "${GITHUB_TOKEN-}" ]; then
    curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" -o "$2" "$1" </dev/null
  else
    curl -fsSL -o "$2" "$1" </dev/null
  fi
}

# Sets SRC_DIR to a folder holding trainer/ and docker/: this checkout, or a fresh download.
get_source() {
  here=$(cd "$(dirname "$0")" 2>/dev/null && pwd) || here=
  if [ -n "$here" ] && [ -f "$here/Dockerfile" ] && [ -f "$here/../trainer/trainer.py" ]; then
    SRC_DIR=$(cd "$here/.." && pwd)
    say "Using the copy of Handy Adaptive this script is in ($SRC_DIR)."
    return 0
  fi
  command -v curl >/dev/null 2>&1 || die "curl is needed to download Handy Adaptive."
  tmp=$SRC.download
  rm -rf "$tmp"; mkdir -p "$tmp/x"
  url=https://api.github.com/repos/$REPO/tarball/$BRANCH
  say "Downloading the newest Handy Adaptive ($REPO, $BRANCH)..."
  if ! fetch "$url" "$tmp/src.tgz"; then
    if [ -z "${GITHUB_TOKEN-}" ] && have_tty; then
      say "That did not work. If the repository is private, paste a read-only GitHub token (nothing shows as you type)."
      printf 'Token: ' >/dev/tty
      stty -echo </dev/tty 2>/dev/null || true
      IFS= read -r GITHUB_TOKEN </dev/tty || GITHUB_TOKEN=
      stty echo </dev/tty 2>/dev/null || true
      printf '\n' >/dev/tty
    fi
    if [ -z "${GITHUB_TOKEN-}" ] || ! fetch "$url" "$tmp/src.tgz"; then
      rm -rf "$tmp"
      die "could not download $REPO. The repository is private, so a read-only GitHub token is needed: run
  export GITHUB_TOKEN=github_pat_...
and start the install command again (see docs/DOCKER.md). If that is already set, check the token has Contents: Read access and has not expired."
    fi
  fi
  tar -xzf "$tmp/src.tgz" -C "$tmp/x" --strip-components=1 </dev/null \
    || { rm -rf "$tmp"; die "the download was not a readable archive."; }
  [ -f "$tmp/x/trainer/trainer.py" ] && [ -f "$tmp/x/docker/Dockerfile" ] \
    || { rm -rf "$tmp"; die "the download did not contain the trainer (wrong repository or branch?)."; }
  rm -rf "$SRC"
  mv "$tmp/x" "$SRC"
  rm -rf "$tmp"
  SRC_DIR=$SRC
}

# Adds http:// and /v1 when they were left off: 192.168.1.50:11434 -> http://192.168.1.50:11434/v1
tidy_url() {
  u=$1
  case $u in http://*|https://*) ;; *) u=http://$u ;; esac
  while :; do case $u in */) u=${u%/} ;; *) break ;; esac; done
  rest=${u#*://}
  case $rest in */*) ;; *) u=$u/v1 ;; esac
  printf '%s' "$u"
}

remove_container() {
  if docker inspect "$NAME" >/dev/null 2>&1 </dev/null; then
    say "Stopping $NAME (it saves its training first)..."
    docker stop -t 60 "$NAME" >/dev/null </dev/null || true
    docker rm "$NAME" >/dev/null </dev/null || true
  fi
}

start_container() {
  case $WATCH_HOURS in 0|0.0|0.) restart=no ;; *) restart=unless-stopped ;; esac
  set -- run -d --name "$NAME" --init --user 99:100 --restart "$restart" \
    -e "VLM_URL=$VLM_URL" -e "VLM_MODEL=$VLM_MODEL" -e "WATCH_HOURS=$WATCH_HOURS" \
    -v "$SHARE:/data:ro" -v "$APPDATA:/config" -p "$PORT:8765" \
    --label "net.unraid.docker.webui=http://[IP]:[PORT:8765]/" \
    "$IMAGE"
  docker "$@" >/dev/null </dev/null
}

server_address() {
  ip=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n 1) || ip=
  case $ip in ''|127.*) ip=$(hostname 2>/dev/null) || ip= ;; esac
  printf '%s' "${ip:-<server address>}"
}

main() {
  while [ $# -gt 0 ]; do
    case $1 in
      --reconfigure) RECONFIG=1 ;;
      --remove) REMOVE=1 ;;
      -h|--help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
      *) die "unknown option $1 (try --help)" ;;
    esac
    shift
  done

  command -v docker >/dev/null 2>&1 || die "Docker was not found. On Unraid, open Settings > Docker and set Enable Docker to Yes."
  docker info >/dev/null 2>&1 </dev/null || die "Docker is not running. On Unraid, open Settings > Docker and set Enable Docker to Yes."

  if [ "$REMOVE" = 1 ]; then
    remove_container
    docker rmi "$IMAGE" >/dev/null 2>&1 </dev/null || true
    say "Removed the container and image. Your training is still in $APPDATA."
    exit 0
  fi

  mkdir -p "$APPDATA"
  load_saved
  ask VLM_URL "Address of the vision model on your PC (Ollama or LM Studio), such as 192.168.1.50:11434" ""
  [ -n "${VLM_URL-}" ] || die "the vision model address is needed. Run the command again with it, for example:
  VLM_URL=192.168.1.50:11434 VLM_MODEL=gemma4 sh install-unraid.sh"
  ask VLM_MODEL "Vision model name (as shown by: ollama list)" "gemma4"
  ask SHARE "Folder with your videos and scripts" "/mnt/user/Private"
  ask PORT "Port for the Pause / Resume page" "8765"
  ask WATCH_HOURS "Look for new videos every N hours (0 = train once, then stop)" "0"

  VLM_URL=$(tidy_url "$VLM_URL")
  case $PORT in ''|*[!0-9]*) die "the port must be a number, not $PORT." ;; esac
  case $WATCH_HOURS in ''|*[!0-9.]*) die "rescan hours must be a number (0 for none), not $WATCH_HOURS." ;; esac
  [ -d "$SHARE" ] || die "$SHARE is not a folder. Check the share name (Unraid > Shares), then run with --reconfigure."

  if curl -fsS -m 6 -o /dev/null "$VLM_URL/models" </dev/null 2>/dev/null; then
    say "The vision model answers at $VLM_URL."
  else
    warn "nothing answered at $VLM_URL/models. Training stops with a message until the PC is on and Ollama listens on the network (OLLAMA_HOST=0.0.0.0, port allowed in the firewall). Carrying on."
  fi

  get_source
  save_conf
  chown 99:100 "$APPDATA" 2>/dev/null || warn "could not give the results folder to Unraid's user (99:100); if the trainer cannot write there, run: chown 99:100 $APPDATA"
  cp "$SRC_DIR/docker/install-unraid.sh" "$APPDATA/install.sh" 2>/dev/null && chmod +x "$APPDATA/install.sh" || true

  say "Building the image (a few minutes the first time)..."
  ( cd "$SRC_DIR" && docker build -q -f docker/Dockerfile -t "$IMAGE" . >/dev/null </dev/null ) \
    || die "the image did not build. Run this to see why: cd $SRC_DIR && docker build -f docker/Dockerfile -t $IMAGE ."

  remove_container
  say "Starting $NAME..."
  start_container || die "the container did not start. Run docker logs $NAME for details."

  sleep "${HANDY_WAIT:-5}"
  state=$(docker inspect -f '{{.State.Status}}' "$NAME" 2>/dev/null </dev/null) || state=missing
  code=$(docker inspect -f '{{.State.ExitCode}}' "$NAME" 2>/dev/null </dev/null) || code=1
  if [ "$state" != running ] && [ "$code" != 0 ]; then
    say "The trainer stopped right away:"
    docker logs --tail 15 "$NAME" </dev/null 2>&1 || true
    die "see the message above. Fix it, then run the install command again."
  fi
  say ""
  say "----- Recent output -----"
  docker logs --tail 8 "$NAME" </dev/null 2>&1 || true
  say "-------------------------"
  say ""
  if [ "$state" = running ]; then say "The trainer is running."; else say "The trainer finished already (nothing new to train)."; fi
  say ""
  say "Pause / Resume page:  http://$(server_address):$PORT/   (also on the Docker tab: click handy-trainer > WebUI)"
  if command -v tailscale >/dev/null 2>&1; then
    ts=$(tailscale ip -4 2>/dev/null | head -n 1) || ts=
    [ -z "$ts" ] || say "From your phone (Tailscale):  http://$ts:$PORT/"
  fi
  say "Watch it:             docker logs -f $NAME"
  say "Your library:         $APPDATA/motion_library.json"
  say "Update later:         sh $APPDATA/install.sh        (change settings: add --reconfigure)"
  say "Remove:               sh $APPDATA/install.sh --remove"
}

main "$@"
