# Netscape Navigator 2.02 on modern Linux

Run the original 1996 Linux/i486 release of Netscape Navigator 2.02.

**No system-wide install.** Run setup and launch as your regular user. The scripts leave host packages and system configuration untouched. The runtime, downloads, and default app profile live in this checkout.

## Setup and launch

```sh
./setup.sh
./run-netscape.sh
```

Setup downloads Navigator and its dependencies into `build/downloads/`. Setup verifies the downloads and the decompressed Navigator archive by SHA-256. [Netscape archive](https://netscape.retropc.se/2/netscape-v202-export.i486-unknown-linux.tar.gz)

To use a local copy, place `netscape-v202.tar.gz` in the checkout or run `NETSCAPE202_ARCHIVE=/path/to/netscape-v202.tar.gz ./setup.sh`.

## Requirements

- x86-64 Linux with i386 execution, `modify_ldt`, a mounted `/proc`, and permission to map memory at 64 KiB. Launch from an X11 or Xwayland session.
- Setup needs Bash, GNU binutils, GCC with 32-bit code generation, Python 3, `gzip`, `tar`, `sha256sum`, and `flock`. Install `curl` for automatic downloads.
- The launcher optionally uses `xset` to register bundled X11 core fonts for the session. Set `NETSCAPE202_FONTS=0` to use the X server's existing fonts.
- Hostname lookups use `/usr/bin/getent`.

## Using Navigator

Preferences and cache live in `state/home/`. Set `NETSCAPE202_HOME` to use a different profile.

The launcher opens `about:` by default. Pass a URL to open it on startup. Use a simple HTTP page to try browsing.

For system call tracing, run `./run-netscape.sh --trace` with `strace` installed.

## How it works

The ELF bootstrap maps the original QMAGIC a.out executable and the legacy linker, libc4 and libm. An x86 code segment preserves the original instruction addresses. References to inline data below 64 KiB use the readable code alias. The bootstrap shares the libc text mappings while the old linker applies libm's fixups, and a signal trampoline switches back to the legacy segment for Navigator's handlers.

The launcher supplies the original X11 locale and keysym files, registers core fonts, and selects the display's default visual. Navigator gets its startup random seed from Linux and uses the host resolver for IPv4 lookups. The image builder also clears a stale reload flag after Navigator installs the HTTP charset, preventing a later HTML META tag from interrupting the active load. [libc4 and libm](https://archive.debian.org/debian/dists/bo/main/binary-i386/libs/libc4_4.6.27-15.deb), [ld.so](https://archive.debian.org/debian/pool/main/l/ld.so/ldso_1.9.11-15_i386.deb), [75dpi X core fonts](https://archive.debian.org/debian/dists/slink/main/binary-i386/x11/xfonts-75dpi_3.3.2.3a-11.deb)

## License

The [MIT License](LICENSE) covers this project's launcher, shims, and documentation. Downloaded software retains its original license.
