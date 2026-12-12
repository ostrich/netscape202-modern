#!/usr/bin/env bash
set -euo pipefail
unset CDPATH

caller_dir=$PWD
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
APP_NAME='Netscape Navigator 2.02'
source "$root/scripts/common.sh"
source "$root/scripts/setup-common.sh"

cd -- "$root"
umask 022
begin_setup
[[ $(uname -s)/$(uname -m) == Linux/x86_64 ]] || die "Setup requires x86-64 Linux."
require_commands ar as flock gcc gzip ld nm objcopy python3 sha256sum tar

archive_name=netscape-v202.tar.gz
archive_url=https://netscape.retropc.se/2/netscape-v202-export.i486-unknown-linux.tar.gz
download_sha=76fdec0eb705b561893b705e44f886f517caf01d3893e400aa87fe29f5f5ac00
tar_sha=6892150f93b3f2f2aaeefa477925fed7379bc5ebafa25601873b36a355a847d8
mirror=https://archive.debian.org/debian
mkdir -p build/downloads
lock_runtime "$root/build/setup.lock"
stage=$(mktemp -d "$root/build/setup.XXXXXXXX")
trap cleanup_setup EXIT

setup_step "Resolving Navigator archive"
if local_media NETSCAPE202_ARCHIVE "$archive_name"; then
    archive=$media_path
else
    result=$?
    (( result == 1 )) || exit "$result"
    archive=$root/build/downloads/$archive_name
    fetch_verified "$archive_url" "$archive" "$download_sha"
fi
setup_step "Verifying the Navigator archive"
gzip -dc -- "$archive" >"$stage/netscape.tar"
verify_sha256 "$stage/netscape.tar" "$tar_sha"

setup_step "Resolving runtime dependencies"
fetch_verified "$mirror/dists/bo/main/binary-i386/libs/libc4_4.6.27-15.deb" "$root/build/downloads/libc4.deb" \
    d99d9361062726ac1cf8e5e5ddedbea3049543a512de12a70c100c53965d0a04
fetch_verified "$mirror/pool/main/l/ld.so/ldso_1.9.11-15_i386.deb" "$root/build/downloads/ldso.deb" \
    4fa51282dbd03e40dbdccae8500b924caa16393981fb5df817b6216d811dbcc6
fetch_verified "$mirror/dists/slink/main/binary-i386/x11/xfonts-75dpi_3.3.2.3a-11.deb" "$root/build/downloads/fonts75.deb" \
    52462c6baad7d3aa030591cda3ab8bc80cd179dc78f3814d5f94c445e9fa4ef1

setup_step "Extracting Navigator, libraries, and fonts"
mkdir "$stage/original"
tar -xf "$stage/netscape.tar" -C "$stage/original"
ar p build/downloads/libc4.deb data.tar.gz | tar -xzOf - lib/libc.so.4.6.27 >"$stage/libc.so.4"
ar p build/downloads/libc4.deb data.tar.gz | tar -xzOf - lib/libm.so.4.6.27 >"$stage/libm.so.4"
ar p build/downloads/ldso.deb data.tar.gz | tar -xzOf - ./lib/ld.so.1.9.11 >"$stage/ld.so"
ar p build/downloads/fonts75.deb data.tar.gz | tar -xzf - -C "$stage" \
    --strip-components=5 usr/X11R6/lib/X11/fonts/75dpi

setup_step "Building the Navigator bootstrap"
python3 tools/build-image.py "$stage"
setup_step "Staging the runtime"
install -d "$stage/install/app/nls" "$stage/install/fonts/75dpi"
install -m 0644 "$stage/original/nls/"* "$stage/install/app/nls/"
install -m 0644 "$stage/original/"{XKeysymDB,LICENSE,moz2_02.zip} "$stage/install/app/"
install -m 0644 "$stage/75dpi/"* "$stage/install/fonts/75dpi/"
install -m 0755 "$stage/netscape.elf" "$stage/install/app/netscape.elf"
setup_step "Installing the runtime"
publish_paths "$stage/install" "$root/build" app fonts
setup_ready run-netscape.sh
