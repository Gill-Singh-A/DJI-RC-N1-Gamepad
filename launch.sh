#!/usr/bin/env bash
# Start the GUI (default) or the headless driver: ./launch.sh [--headless] [--profile NAME]
DIR="$(cd "$(dirname "$0")" && pwd)"
if [[ "$1" == "--headless" ]]; then shift; CMD=(python3 "$DIR/rc_gamepad.py" "$@")
else CMD=(python3 "$DIR/gui.py" "$@"); fi
# Until you re-login after joining 'dialout', run with that group via sg.
if id -nG | grep -qw dialout; then exec "${CMD[@]}"
else exec sg dialout -c "$(printf '%q ' "${CMD[@]}")"; fi
