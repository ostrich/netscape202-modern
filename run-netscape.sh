#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
app=$root/build/app
font_path=$root/build/fonts/75dpi

if [[ ! -x $app/netscape.elf ]]; then
    echo 'Run ./setup.sh first.' >&2
    exit 1
fi
if [[ -z ${DISPLAY:-} ]]; then
    echo 'Set DISPLAY to a running X11 or Xwayland session.' >&2
    exit 1
fi
runner=()
if [[ ${1:-} == --trace ]]; then
    command -v strace >/dev/null || { echo 'Missing required command: strace' >&2; exit 1; }
    runner+=(strace -f --kill-on-exit
        -e 'raw=getrandom,read,pread64,readv,recv,recvfrom,recvmsg,write,writev,send,sendto,sendmsg')
    shift
fi
if (( $# == 0 )); then
    set -- about:
fi

# Preserve the desktop's authentication when only the browser's HOME changes.
export XAUTHORITY=${XAUTHORITY:-$HOME/.Xauthority}
profile=${NETSCAPE202_HOME:-$root/state/home}
(umask 077; mkdir -p -- "$profile")
profile=$(cd -- "$profile" && pwd)
exec 9>"$profile/.netscape202.lock"
flock -n 9 || { echo 'Netscape 2.02 is already running with this profile.' >&2; exit 1; }

font_added=false
clean_up() {
    if $font_added; then
        xset -fp "$font_path" >/dev/null 2>&1 || true
    fi
}
stop_browser() {
    kill -TERM "$browser_pid" 2>/dev/null || true
    wait "$browser_pid" || true
    exit 143
}
trap clean_up EXIT
if [[ ${NETSCAPE202_FONTS:-1} != 0 ]]; then
    if font_paths=$(xset q 2>/dev/null | sed -n '/^Font Path:/{n;s/^[[:space:]]*//;p;}'); then
        if [[ ,$font_paths, != *,"$font_path",* ]]; then
            if xset +fp "$font_path" >/dev/null 2>&1; then
                font_added=true
            else
                echo 'Could not register the bundled X core fonts.' >&2
            fi
        fi
    else
        echo 'Could not query X core fonts with xset.' >&2
    fi
fi

# Netscape's Best visual may use ARGB, but its image pixels supply only RGB.
env -u LD_AOUT_PRELOAD -u LD_AOUT_LIBRARY_PATH -u LD_KEEPDIR \
    HOME="$profile" LC_ALL=C LANG=C CLASSPATH="$app/moz2_02.zip${CLASSPATH:+:$CLASSPATH}" XNLSPATH="$app/nls" XKEYSYMDB="$app/XKeysymDB" \
    "${runner[@]}" "$app/netscape.elf" -visual Default "$@" 9>&- &
browser_pid=$!
trap stop_browser HUP INT TERM
wait "$browser_pid"
