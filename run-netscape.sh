#!/usr/bin/env bash
set -euo pipefail
unset CDPATH

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
APP_NAME='Netscape Navigator 2.02'
source "$root/scripts/common.sh"
source "$root/scripts/launch-common.sh"

app=$root/build/app
font_path=$root/build/fonts/75dpi

require_runtime -d "$root/build"
require_commands flock
require_display
lock_runtime "$root/build/setup.lock" --shared
require_runtime -x "$app/netscape.elf"

runner=()
if [[ ${1:-} == --trace ]]; then
    require_commands strace
    runner+=(strace -f --kill-on-exit
        -e 'raw=getrandom,read,pread64,readv,recv,recvfrom,recvmsg,write,writev,send,sendto,sendmsg')
    shift
fi
if (( $# == 0 )); then
    set -- about:
fi

# Preserve the desktop's authentication when only the browser's HOME changes.
use_host_xauthority
profile=${NETSCAPE202_HOME:-$root/state/home}
(umask 077; mkdir -p -- "$profile")
profile=$(cd -- "$profile" && pwd)
exec 7>"$profile/.netscape202.lock"
flock -n 7 || die "$APP_NAME is already running with this profile."

trap unregister_session_font EXIT
if [[ ${NETSCAPE202_FONTS:-1} != 0 ]]; then
    register_session_font "$font_path"
fi

# Netscape's Best visual may use ARGB, but its image pixels supply only RGB.
run_application direct env -u LD_AOUT_PRELOAD -u LD_AOUT_LIBRARY_PATH -u LD_KEEPDIR \
    HOME="$profile" LC_ALL=C LANG=C CLASSPATH="$app/moz2_02.zip${CLASSPATH:+:$CLASSPATH}" XNLSPATH="$app/nls" XKEYSYMDB="$app/XKeysymDB" \
    "${runner[@]}" "$app/netscape.elf" -visual Default "$@"
