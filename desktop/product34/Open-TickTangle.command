#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
python3 -B verify_release.py >&2
exec python3 -B server.py "$@"
