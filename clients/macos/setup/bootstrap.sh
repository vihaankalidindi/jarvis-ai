#!/bin/bash
set -euo pipefail
umask 077

resources=$(CDPATH= cd "$(dirname "$0")" && pwd -P)
support=$1
session=$2
operation=$3
python_dir="$support/runtime/cpython-3.12.16"
python="$python_dir/bin/python3.12"
scratch=''
child=''

cleanup() {
    if [ -n "$child" ]; then
        kill -TERM "$child" 2>/dev/null || true
        wait "$child" 2>/dev/null || true
    fi
    if [ -n "$scratch" ]; then
        /bin/rm -rf -- "$scratch"
    fi
}

step() {
    local result=0
    "$@" &
    child=$!
    wait "$child" || result=$?
    child=''
    return "$result"
}

trap cleanup EXIT
trap 'exit 130' INT TERM HUP

if [ "$operation" = start ]; then
    if [ ! -x "$python" ]; then
        printf '%s\n' 'Installing Python 3.12 for Jarvis' > "$session/status"
        /bin/mkdir -p "$support/runtime"
        scratch=$(/usr/bin/mktemp -d "$support/runtime/python-download.XXXXXX")
        archive="$scratch/python.tar.gz"
        url='https://github.com/astral-sh/python-build-standalone/releases/download/20261124/cpython-3.12.16%2B20261124-aarch64-apple-darwin-install_only_stripped.tar.gz'
        step /usr/bin/curl --fail --location --show-error --retry 2 --connect-timeout 20 --proto '=https' --proto-redir '=https' --output "$archive" "$url"
        printf '%s  %s\n' '9d6d9d0d85feda3f9cb4eb3e048f0fed21ed280feda087927eaa4fbc7124826f' "$archive" | /usr/bin/shasum -a 256 -c
        step /usr/bin/tar -xzf "$archive" -C "$scratch"
        test -x "$scratch/python/bin/python3.12"
        if [ ! -e "$python_dir" ]; then
            /bin/mv "$scratch/python" "$python_dir"
        fi
        cleanup
        scratch=''
    fi
fi

if [ ! -x "$python" ]; then
    printf '%s\n' 'Choose Set Up & Start first.' >&2
    exit 1
fi

unset PYTHONPATH PYTHONHOME
export PYTHONPATH="$resources/jarvis"
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
exec "$python" "$resources/setup_worker.py" "$support" "$session" "$operation"
