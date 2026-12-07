#!/bin/bash
# demo-rec.sh — record a jam session for a demo video / web page:
# voice (USB mic), screen (GNOME Shell screencast, no sound), screenshots of
# the JamCapture web UI and a timestamped journal. The instrument audio is
# recorded by JamCapture itself (REC button).
#
#   ./demo-rec.sh start [name]     default name: demo — creates ~/Videos/<name>-YYYY-MM-DD-HHMM
#   ./demo-rec.sh note "text"      add a timestamped line to the journal
#   ./demo-rec.sh shot [label]     screenshot of the JamCapture UI (+ journal line)
#   ./demo-rec.sh status
#   ./demo-rec.sh stop             stop, then build
#   ./demo-rec.sh build [dir]      default: the last session — transcript (Whisper),
#                                  journal, demo.mp4 with the JamCapture takes
#
# Recorders run detached (setsid), so they survive the terminal that started
# them. GNOME shows no red dot for a screencast started over D-Bus.
#
# Use headphones: speakers would leak into the voice mic.
#
# Env: DEMO_MIC (PipeWire source node name), DEMO_MIC_CARD / DEMO_MIC_GAIN
# (ALSA card id and capture gain set at start, default Microphone / 30 of 47), DEMO_URL (default
# http://localhost:8080/), DEMO_FPS (default 30), DEMO_ROOT (default ~/Videos).

set -euo pipefail

MIC=${DEMO_MIC:-alsa_input.usb-Neat_Microphones_Bumblebee_II_USB_Microphone-00.mono-fallback}
MIC_CARD=${DEMO_MIC_CARD:-Microphone}
MIC_GAIN=${DEMO_MIC_GAIN:-30}
URL=${DEMO_URL:-http://localhost:8080/}
FPS=${DEMO_FPS:-30}
ROOT=${DEMO_ROOT:-$HOME/Videos}
STATE=${XDG_RUNTIME_DIR:-/tmp}/demo-rec.current   # holds the current session dir
HERE=$(cd "$(dirname "$0")" && pwd)

die() { echo "demo-rec: $*" >&2; exit 1; }
current() { [ -f "$STATE" ] && cat "$STATE" || die "no session running (demo-rec.sh start)"; }
alive() { [ -f "$1" ] && kill -0 "$(cat "$1")" 2>/dev/null; }
log() { local d=$1; shift; echo "- $(date +%H:%M:%S) — $*" >> "$d/journal.md"; }

start() {
    [ -f "$STATE" ] && die "session already running: $(cat "$STATE")"
    local dir="$ROOT/${1:-demo}-$(date +%F-%H%M)"
    mkdir -p "$dir/screenshots"
    cat > "$dir/journal.md" <<EOF
# ${1:-demo} — $(date '+%F %H:%M')

Fichiers : voix.flac (micro), ecran.mp4 (écran, sans son), screenshots/.
Le son de l'instrument est dans l'enregistrement JamCapture.

## Étapes
EOF
    echo "Casque sur les oreilles ? (les haut-parleurs repassent dans le micro)"
    # A capture gain at max (47) clips the voice: pin it at every start.
    amixer -q -c "$MIC_CARD" sset Mic capture "$MIC_GAIN" \
        || echo "demo-rec: cannot set the gain of card $MIC_CARD (DEMO_MIC_CARD)" >&2
    setsid pw-record --target "$MIC" --channels 1 --rate 48000 "$dir/voix.flac" \
        </dev/null >"$dir/voix.log" 2>&1 &
    echo $! > "$dir/voix.pid"
    setsid python3 "$HERE/screencast.py" "$dir/ecran.mp4" "$FPS" \
        </dev/null >"$dir/ecran.log" 2>&1 &
    echo $! > "$dir/ecran.pid"
    echo "$dir" > "$STATE"
    sleep 2
    status
    log "$dir" "Début de l'enregistrement (voix + écran)"
    shot accueil >/dev/null || true
}

stop() {
    local dir; dir=$(current)
    log "$dir" "Fin de l'enregistrement"
    alive "$dir/ecran.pid" && kill -TERM "$(cat "$dir/ecran.pid")"
    alive "$dir/voix.pid" && kill -INT "$(cat "$dir/voix.pid")"
    sleep 2
    rm -f "$STATE" "$dir"/*.pid
    build "$dir"
}

build() {
    local dir=${1:-$(ls -dt "$ROOT"/*-20??-??-??-???? 2>/dev/null | head -1)}
    [ -d "$dir" ] || die "no session directory found in $ROOT"
    python3 "$HERE/build.py" "$dir"
    echo "fichiers dans : $dir"
    ls -lh "$dir"
}

status() {
    local dir; dir=$(current)
    echo "session: $dir"
    for r in voix ecran; do
        if alive "$dir/$r.pid"; then echo "  $r: recording"; else echo "  $r: STOPPED (see $dir/$r.log)"; fi
    done
}

note() { local dir; dir=$(current); log "$dir" "$*"; }

shot() {
    local dir; dir=$(current)
    local n; n=$(find "$dir/screenshots" -name '*.png' | wc -l)
    local f; f=$(printf '%02d-%s.png' $((n + 1)) "${1:-capture}")
    timeout 40 google-chrome --headless=new --disable-gpu --window-size=1400,900 \
        --user-data-dir="$dir/.chrome" --screenshot="$dir/screenshots/$f" "$URL" >/dev/null 2>&1 \
        || die "screenshot failed ($URL)"
    rm -rf "$dir/.chrome"
    log "$dir" "Capture : screenshots/$f"
    echo "$f"
}

cmd=${1:-}; shift || true
case "$cmd" in
    start|stop|status|note|shot|build) "$cmd" "$@" ;;
    *) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
