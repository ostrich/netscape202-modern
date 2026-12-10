#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
umask 022

if [[ $(uname -s)/$(uname -m) != Linux/x86_64 ]]; then
    echo 'This launcher requires x86-64 Linux.' >&2
    exit 1
fi

for tool in ar as curl flock gcc gzip ld nm objcopy python3 sha256sum tar; do
    command -v "$tool" >/dev/null || { echo "Missing required command: $tool" >&2; exit 1; }
done

archive_name=netscape-v202.tar.gz
archive_url=https://netscape.retropc.se/2/netscape-v202-export.i486-unknown-linux.tar.gz
download_sha=76fdec0eb705b561893b705e44f886f517caf01d3893e400aa87fe29f5f5ac00
tar_sha=6892150f93b3f2f2aaeefa477925fed7379bc5ebafa25601873b36a355a847d8
mirror=https://archive.debian.org/debian
mkdir -p build/downloads
exec 9>build/setup.lock
flock 9
stage=$(mktemp -d "$PWD/build/setup.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT

verify() {
    printf '%s  %s\n' "$1" "$2" | sha256sum --check --status
}

fetch() {
    local name=$1 url=$2 checksum=$3
    local cached=build/downloads/$name
    if [[ -f $cached ]] && verify "$checksum" "$cached"; then
        return
    fi
    curl -fL --retry 2 -o "$stage/$name" "$url"
    verify "$checksum" "$stage/$name" || {
        echo "SHA-256 mismatch for download: $url" >&2
        return 1
    }
    mv -f -- "$stage/$name" "$cached"
}

if [[ -v NETSCAPE202_ARCHIVE ]]; then
    archive=$NETSCAPE202_ARCHIVE
elif [[ -f $archive_name ]]; then
    archive=$archive_name
else
    archive=build/downloads/$archive_name
    fetch "$archive_name" "$archive_url" "$download_sha"
fi
if ! gzip -dc -- "$archive" >"$stage/netscape.tar" ||
    ! verify "$tar_sha" "$stage/netscape.tar"; then
    echo "Expected the original Netscape 2.02 Linux archive at $archive." >&2
    exit 1
fi
fetch libc4.deb "$mirror/dists/bo/main/binary-i386/libs/libc4_4.6.27-15.deb" \
    d99d9361062726ac1cf8e5e5ddedbea3049543a512de12a70c100c53965d0a04
fetch ldso.deb "$mirror/pool/main/l/ld.so/ldso_1.9.11-15_i386.deb" \
    4fa51282dbd03e40dbdccae8500b924caa16393981fb5df817b6216d811dbcc6
fetch fonts75.deb "$mirror/dists/slink/main/binary-i386/x11/xfonts-75dpi_3.3.2.3a-11.deb" \
    52462c6baad7d3aa030591cda3ab8bc80cd179dc78f3814d5f94c445e9fa4ef1

mkdir "$stage/original"
tar -xf "$stage/netscape.tar" -C "$stage/original"
ar p build/downloads/libc4.deb data.tar.gz | tar -xzOf - lib/libc.so.4.6.27 >"$stage/libc.so.4"
ar p build/downloads/libc4.deb data.tar.gz | tar -xzOf - lib/libm.so.4.6.27 >"$stage/libm.so.4"
ar p build/downloads/ldso.deb data.tar.gz | tar -xzOf - ./lib/ld.so.1.9.11 >"$stage/ld.so"
ar p build/downloads/fonts75.deb data.tar.gz | tar -xzf - -C "$stage" \
    --strip-components=5 usr/X11R6/lib/X11/fonts/75dpi

python3 tools/build-image.py "$stage"
install -d build/app/nls build/fonts/75dpi
install -m 0644 "$stage/original/nls/"* build/app/nls/
install -m 0644 "$stage/original/"{XKeysymDB,LICENSE,moz2_02.zip} build/app/
install -m 0644 "$stage/75dpi/"* build/fonts/75dpi/
mv -f -- "$stage/netscape.elf" build/app/netscape.elf
echo 'Ready. Run ./run-netscape.sh from an X11 or Xwayland session.'
