#!/usr/bin/env bash
# docs/demo.sh: records docs/demo.gif, agent-upgrade's README demo. Two throwaway Claude Code agents (Haiku) in a
# throwaway herdr (herdr-sandbox) on a hidden X display (Xvfb), filmed with ffmpeg: the idle one restarted in place,
# the busy one asked to wind down, then restarted once it says RESTART-READY. Captions are added afterwards; the
# GIF plays at 2x. ~3 min.
# Needs: herdr, herdr-sandbox, Claude Code, Xvfb, alacritty, xdotool, ffmpeg.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
[[ -n ${HERDR_SANDBOX:-} ]] || exec herdr-sandbox bash "$ROOT/docs/demo.sh" "$@"
D=${AU_DEMO_DIR:-$HOME/.cache/au-demo}/app
OUT=${AU_DEMO_OUT:-$ROOT/docs}
W=$(mktemp -d)
# the agents start on the newest Claude Code but one, so the pass upgrades them for real (nothing forced)
OLD=$(ls -d $HOME/.local/share/claude/versions/* | sort -V | tail -2 | head -1)
NEW=$(ls -d $HOME/.local/share/claude/versions/* | sort -V | tail -1)
[[ $OLD != "$NEW" ]] || { echo "needs two Claude Code versions in ~/.local/share/claude/versions"; exit 1; }
mkdir -p "$W/bin"; ln -s "$OLD" "$W/bin/claude"; CL=$W/bin/claude   # herdr knows an agent by its name, claude
DISP=:77
mkdir -p "$D"; [[ -d $D/.git ]] || git -C "$D" init -q
rm -rf "$W/state"

cleanup() {
  for p in /proc/[0-9]*; do [[ $(readlink "$p/cwd" 2>/dev/null) == "$D" ]] && kill "${p#/proc/}" 2>/dev/null; done
  [[ -n ${REC:-} ]] && kill -INT $REC 2>/dev/null; [[ -n ${TERMPID:-} ]] && kill $TERMPID 2>/dev/null
  [[ -n ${XPID:-} ]] && kill $XPID 2>/dev/null
}
trap cleanup EXIT
waitfor() { local end=$((SECONDS + $1)); shift; until "$@"; do (( SECONDS < end )) || return 1; sleep 1; done; }
typein() { herdr pane send-text "$1" "$2" >/dev/null; }
press() { herdr pane send-keys "$1" "$2" >/dev/null; }
run() { typein "$1" "$2"; press "$1" enter; }
on_screen() { herdr pane read "$1" | grep -qF -- "$2"; }
status() { herdr agent list | python3 -c 'import json,sys; print(next((a.get("agent_status") for a in json.load(sys.stdin)["result"]["agents"] if a["pane_id"]==sys.argv[1]), ""))' "$1"; }
idle() { [[ $(status "$1") =~ ^(idle|done)$ ]]; }
T0=0; cap() { echo "$(( $(date +%s%N) / 1000000 - T0 )) $*" >> "$W/captions"; }   # a caption from now on

echo "onboarding = false" >> "$XDG_CONFIG_HOME/herdr/config.toml"   # no welcome box over the panes
herdr server >/dev/null 2>&1 &
waitfor 20 herdr pane list >/dev/null 2>&1 || exit 1
Xvfb $DISP -screen 0 1280x960x24 >/dev/null 2>&1 & XPID=$!
sleep 1
P1=$(herdr workspace create --cwd "$D" --label app | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["root_pane"]["pane_id"])')
P3=$(herdr pane split "$P1" --direction down --ratio 0.72 | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["pane"]["pane_id"])')
P2=$(herdr pane split "$P1" --direction right | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["pane"]["pane_id"])')
DISPLAY=$DISP alacritty -o font.size=11 -o window.dimensions.columns=170 -o window.dimensions.lines=45 \
  -o window.position.x=0 -o window.position.y=0 -o window.decorations='"None"' -e herdr >/dev/null 2>&1 & TERMPID=$!
sleep 3
DISPLAY=$DISP xdotool mousemove 1279 959   # the pointer off the frame
# plain shells (no rc: nothing personal on screen; herdr's pane variables kept, agent-upgrade needs them); the upgrader's settings exported before filming
for p in $P1 $P2 $P3; do run $p "exec env PS1='\$ ' bash --norc"; done
sleep 1
run $P3 "export AGENT_UPGRADE_ONLY_CWD=$D AGENT_UPGRADE_STATE=$W/state AGENT_UPGRADE_TELL=; alias agent-upgrade='python3 $ROOT/agent_upgrade.py'; cd $D"
for p in $P1 $P2; do
  run $p "cd $D && clear && $CL --model haiku"
  # a new folder: Claude asks once whether to trust it
  waitfor 30 eval "on_screen $p 'trust this folder' || idle $p"
  on_screen $p "trust this folder" && { press $p down; press $p enter; }
done
waitfor 60 eval "idle $P1 && idle $P2" || { echo "agents did not start"; exit 1; }
typein $P2 "Reply only: docs are up to date"; press $P2 alt+enter
waitfor 60 eval "on_screen $P2 'up to date' && idle $P2"
run $P3 "clear"
sleep 2

geo=$(DISPLAY=$DISP xdotool search --pid $TERMPID 2>/dev/null | head -1 | xargs -r -I{} env DISPLAY=$DISP xdotool getwindowgeometry --shell {})
eval "$geo"; WW=$(( ${WIDTH:-1280} / 2 * 2 )); WH=$(( ${HEIGHT:-760} / 2 * 2 ))
ffmpeg -loglevel error -y -f x11grab -video_size ${WW}x${WH} -framerate 12 -i $DISP+0,0 -c:v libx264 -crf 18 -pix_fmt yuv420p "$W/raw.mp4" & REC=$!
T0=$(( $(date +%s%N) / 1000000 ))
cap "Two Claude Code agents on ${OLD##*/}, one busy, one idle. ${NEW##*/} is out."
typein $P1 "Run sleep 20 with the Bash tool (a long build), then reply: build done."; press $P1 alt+enter
sleep 10
cap "The idle one restarts in place; the busy one is asked to wind down first"
run $P3 "agent-upgrade once"
waitfor 90 on_screen $P3 "restarted,"; sleep 3
cap "It finishes its build, then says RESTART-READY. Nothing is killed."
waitfor 150 eval "idle $P1 && herdr pane read $P1 | grep -q RESTART-READY" || echo "no RESTART-READY"
sleep 3
cap "Next pass: it restarts on ${NEW##*/} too, in the same conversation"
run $P3 "clear; agent-upgrade once"
waitfor 90 on_screen $P3 "restarted,"; waitfor 30 idle $P1; sleep 4
cap "agent-upgrade: github.com/Benjmhart/agent-upgrade"
sleep 4
kill -INT $REC; wait $REC 2>/dev/null; REC=
for p in $P1 $P2 $P3; do echo "=== $p"; herdr pane read $p; done > "$OUT/demo-panes.txt"

# captions: each from its time to the next one's
python3 - "$W/captions" "$W/filters" <<'PY'
import sys
caps = [ln.rstrip("\n").split(" ", 1) for ln in open(sys.argv[1])]
out = []
for i, (t, text) in enumerate(caps):
    a, b = int(t) / 1000, (int(caps[i + 1][0]) / 1000 if i + 1 < len(caps) else 9999)
    text = text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’").replace(",", "\\,")
    out.append(f"drawtext=fontfile=/usr/share/fonts/TTF/JetBrainsMono-Bold.ttf:text='{text}':fontsize=22:fontcolor=white:"
               f"box=1:boxcolor=black@0.82:boxborderw=12:x=(w-text_w)/2:y=h-th-28:enable='between(t,{a},{b})'")
open(sys.argv[2], "w").write(",".join(out))
PY
ffmpeg -loglevel error -y -i "$W/raw.mp4" -vf "$(cat "$W/filters"),setpts=PTS/2,fps=8,scale=1000:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer" "$OUT/demo.gif"
cp "$W/raw.mp4" "$OUT/demo-raw.mp4"
ls -la "$OUT/demo.gif"
