#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")/.."
python=build/wselob-venv/bin/python
if [ ! -x "$python" ]; then python=python3; fi
echo 'TickTangle checks the eight expected filenames in Downloads. No market replay.'
echo 'Keep this window open for up to 60 minutes. Press Control-C to stop.'
"$python" -B tools/control_center.py --open scan --minutes 60
echo 'Monitor finished. See build/control-center/index.html.'
