#!/bin/sh
cd -P "$(dirname "$0")" || exit 1
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
fail() {
    printf '%s\n' "$1" >&2
    if [ -t 0 ]; then
        printf 'Press Return to close. ' >&2
        read -r answer
    fi
    exit 1
}
[ -f desktop.py ] || fail 'Extract the entire CodeTwin-Desktop folder before starting.'
node -e "process.exit(Number(process.versions.node.split('.')[0]) >= 18 ? 0 : 1)" >/dev/null 2>&1 ||
    fail 'CodeTwin requires Node.js 18 or newer on PATH.'
python3 -c 'import sys, tkinter; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1 ||
    fail 'CodeTwin requires Python 3.11 or newer with tkinter.'
python3 -B desktop.py || fail 'CodeTwin exited with an error. See the message above.'
