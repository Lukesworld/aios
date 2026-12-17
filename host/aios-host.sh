#!/bin/sh
# Start the AIOS self-running host in the foreground (Ctrl-C stops cleanly).
# Serves http://127.0.0.1:18765 (localhost only).
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$DIR/aios-host.py" serve "$@"
