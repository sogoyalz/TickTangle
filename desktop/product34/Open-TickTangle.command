#!/bin/zsh
set -eu
umask 077
cd "$(dirname "$0")"
/usr/bin/python3 -B verify_release.py >&2
exec /usr/bin/python3 -B server.py "$@"
