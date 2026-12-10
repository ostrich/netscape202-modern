#!/usr/bin/env python3
"""Package the pinned QMAGIC binary and libraries for native i386 execution."""

import struct
import subprocess
import sys
from pathlib import Path

PAGE = 4096
CODE_BASE = 0x80000000
LIBC_BASE = 0x5FFFF000
RUNTIME_SYMBOLS = {
    "libc4_h_errno": 0x600903AC,
    "libc4_environ": 0x60090B34,
    "libc4_inet_aton": 0x60001950,
    "libc4_inet_ntoa": 0x60000778,
    "netscape_random_update": 0x234AE8,
}


def align(size):
    return (size + PAGE - 1) & -PAGE


def replace(image, offset, expected, replacement):
    if len(expected) != len(replacement) or image[offset:offset + len(expected)] != expected:
        raise ValueError(f"unexpected instructions at file offset {offset:#x}")
    image[offset:offset + len(expected)] = replacement


def syscall_hook(image, offset, address, argument_load, target, number=86):
    # Keep the original argument load and the caller's error handling.
    syscall = b"\xb8" + struct.pack("<I", number) + argument_load + b"\xcd\x80"
    displacement = target - (address + len(argument_load) + 5)
    call = b"\xe8" + struct.pack("<i", displacement)
    replace(image, offset, syscall, argument_load + call + b"\x90\x90")


def elf32(entry, bootstrap, bss_size):
    ident = b"\x7fELF\x01\x01\x01" + bytes(9)
    image = bytearray(PAGE)
    # The kernel maps only the bootstrap. Keep the normal stack non-executable.
    struct.pack_into("<16sHHIIIIIHHHHHH", image, 0, ident, 2, 3, 1, entry,
                     52, 0, 0, 52, 32, 3, 0, 0, 0)
    struct.pack_into("<8I", image, 52, 1, PAGE, entry, entry,
                     len(bootstrap), len(bootstrap), 5, PAGE)
    bss_address = entry + PAGE
    struct.pack_into("<8I", image, 84, 1, 0, bss_address, bss_address,
                     0, bss_size, 6, PAGE)
    struct.pack_into("<8I", image, 116, 0x6474E551, 0, 0, 0, 0, 0, 6, 16)
    image.extend(bootstrap)
    return image


def main(stage):
    app = bytearray((stage / "original/netscape").read_bytes())
    libc = bytearray((stage / "libc.so.4").read_bytes())
    libm = (stage / "libm.so.4").read_bytes()
    loader = bytearray((stage / "ld.so").read_bytes())

    # QMAGIC includes its header at the start of the text mapping.
    header = struct.unpack_from("<8I", app)
    if header != (0x6400CC, 0x386000, 0x51000, 0x95E0, 0, 0x1020, 0, 0):
        raise ValueError("unexpected Netscape a.out header")
    _, text_size, data_size, bss_size, _, app_entry, _, _ = header
    app_base = 0x1000
    if app[app_entry - app_base:app_entry - app_base + 5] != bytes.fromhex("e8 cb 5b 38 00"):
        raise ValueError("unexpected Netscape entry stub")
    app_link_entry = 0x386BF0
    app_bss = app_base + text_size + data_size
    boot_address = align(app_bss + bss_size)

    # libc4 is QMAGIC. Its header occupies the first bytes of the text mapping.
    if struct.unpack_from("<8I", libc) != (0x6400CC, 0x90000, 0xB000, 0x2EE98, 0, 0x5FFFF020, 0, 0):
        raise ValueError("unexpected libc4 a.out header")
    libc_size = 0x9B000
    if struct.unpack_from("<8I", libm) != (0x6400CC, 0x18000, 0x3000, 0, 0, 0x600DF020, 0, 0):
        raise ValueError("unexpected libm a.out header")
    libm_size = 0x1B000

    # One ELF load segment in ld.so, at offset zero.
    loader_address = 0x62EFF000
    loader_file_size, loader_memory_size = 0x18394, 0x18C3C
    if struct.unpack_from("<8I", loader, 52) != (
        1, 0, loader_address, loader_address, loader_file_size, loader_memory_size, 7, PAGE
    ):
        raise ValueError("unexpected ld.so load segment")

    # Linux loads only the bootstrap. It maps the original text, data, and
    # legacy libraries from the pages after its own PT_LOAD.
    app_offset = 2 * PAGE
    app_data_offset = app_offset + text_size
    libc_offset = app_data_offset + data_size
    libm_offset = libc_offset + libc_size
    loader_offset = libm_offset + libm_size
    shim = Path(__file__).resolve().parents[1] / "shim"
    obj, linked, boot = (stage / f"start.{suffix}" for suffix in ("o", "elf", "bin"))
    compat_objects = [stage / f"{module}.o" for module in ("dns", "signals", "random")]
    subprocess.run([
        "as", "--32", "--defsym", f"CODE_BASE={CODE_BASE:#x}",
        "--defsym", f"APP_ENTRY={app_entry:#x}",
        "--defsym", f"APP_LINK_ENTRY={app_link_entry:#x}",
        "--defsym", f"APP_BASE={app_base:#x}",
        "--defsym", f"APP_TEXT_SIZE={text_size:#x}",
        "--defsym", f"APP_DATA_SIZE={data_size:#x}",
        "--defsym", f"BOOT_ADDRESS={boot_address:#x}",
        "--defsym", f"APP_DATA_PAGE={app_data_offset // PAGE}",
        "--defsym", f"LIBM_PAGE={libm_offset // PAGE}",
        "--defsym", f"LIBC_PAGE={libc_offset // PAGE}",
        "--defsym", f"LDSO_PAGE={loader_offset // PAGE}", "-o", obj, shim / "start.S"
    ], check=True)
    for compat_obj in compat_objects:
        subprocess.run([
            "gcc", "-m32", "-march=i386", "-mpreferred-stack-boundary=2",
            "-mincoming-stack-boundary=2", "-Os", "-ffreestanding", "-fno-pie",
            "-fno-stack-protector", "-fno-asynchronous-unwind-tables", "-Wall", "-Wextra",
            "-c", shim / compat_obj.with_suffix(".c").name, "-o", compat_obj
        ], check=True)
    subprocess.run([
        "ld", "-m", "elf_i386", "-T", shim / "bootstrap.ld",
        f"--defsym=BOOT_ADDRESS={boot_address:#x}",
        *(f"--defsym={name}={address:#x}" for name, address in RUNTIME_SYMBOLS.items()),
        "-o", linked, obj, *compat_objects
    ], check=True)
    subprocess.run(["objcopy", "-O", "binary", "-j", ".text", linked, boot], check=True)
    symbols = {}
    for line in subprocess.check_output(["nm", "-P", linked], text=True).splitlines():
        name, _, address, *_ = line.split()
        symbols[name] = int(address, 16)
    shim_address = symbols["uselib_compat"]

    # Redirect libc4's stable jump entries, including callers in its own code.
    for address, expected, target in (
        (0x600005B8, "e9 c3 60 01 00", "dns_gethostbyaddr"),
        (0x600005C0, "e9 bb 5d 01 00", "dns_gethostbyname"),
    ):
        jump = b"\xe9" + struct.pack("<i", symbols[target] - address - 5)
        replace(libc, address - LIBC_BASE, bytes.fromhex(expected), jump)

    sigaction_syscall = 0x6002EBBF
    syscall_hook(libc, sigaction_syscall - LIBC_BASE, sigaction_syscall,
                 bytes.fromhex("8b 55 10"), symbols["sigaction_compat"], number=67)

    syscall_hook(app, 0x386B01 - app_base, 0x386B01,
                 bytes.fromhex("8b 5c 24 08"), shim_address)
    # Profile, Motif, and dialog code read these strings from low text.
    for instruction, opcode, pointer in (
        (0x361A, 0x68, 0x35C6),
        (0x365A, 0x68, 0x35D5),
        (0x946C, 0x68, 0x35D5),
        (0x4B52, 0x68, 0x49C3),
        (0x5292, 0x68, 0x49C3),
        (0x52EB, 0x68, 0x49C3),
        (0x53C7, 0x68, 0x49C3),
        (0x59E6, 0x68, 0x49C3),
        (0x5033, 0xBE, 0x49DA),
        (0x78AF, 0x68, 0x49DA),
        (0x8D24, 0x68, 0x49DA),
        (0x9BE8, 0x68, 0x49DA),
        (0x8CA9, 0xB8, 0x8B3F),
        (0x8CB7, 0xB8, 0x8B38),
        (0x8D61, 0x68, 0x8B47),
        (0x8FB3, 0xBF, 0x7E98),
        (0x8FE6, 0xBF, 0x7E90),
        (0x9010, 0xBE, 0x7EB7),
        (0x9040, 0xBE, 0x7F0E),
        (0x9070, 0xBE, 0x7E85),
        (0x9FB8, 0xBF, 0x7E98),
        (0xB1B9, 0x68, 0xB0C6),
        (0xB362, 0x68, 0xB0C6),
        (0xC3A5, 0x68, 0xC08B),
        (0xC3B8, 0x68, 0xC08B),
        (0xC3CE, 0x68, 0xC08B),
        (0xC3E1, 0x68, 0xC08B),
        (0xC78D, 0x68, 0xC4A6),  # Window menu creates dynamic windowButton widgets.
        (0xCCEC, 0x68, 0xCCC4),
        (0xCD1C, 0x68, 0xCCFE),
        (0xCD57, 0x68, 0xCD2C),
        (0xD13D, 0x68, 0xD087),
        (0xD328, 0x68, 0xD08E),
        (0xD35A, 0x68, 0xD095),
        (0xD427, 0x68, 0xD0A0),
        (0xD43E, 0x68, 0xD0AA),
        (0xD4C3, 0x68, 0xD0B6),
        (0xD511, 0x68, 0xD0BB),
        (0xD63F, 0x68, 0xD0C2),
        (0xDD94, 0x68, 0xDCC8),
        (0xE33D, 0x68, 0xD0B6),
        (0xEF30, 0x68, 0xEDFA),
        (0xEFA0, 0x68, 0xEE02),
        (0xF03E, 0x68, 0xEE0F),
        (0xF054, 0x68, 0xEE1B),
        (0xFA0F, 0x68, 0xD0B6),
        (0x14CA1, 0x68, 0xD0B6),
        (0xFCFB, 0xBB, 0xCD2B),
        (0xFD18, 0x68, 0xFCC1),
        (0xFD2C, 0x68, 0xFCC9),
        (0xFD77, 0xB9, 0xFCCE),
        # Directory and Help actions read resource keys and default URLs.
        (0x5D64, 0x68, 0x5D29),
        (0x5D7E, 0x68, 0x5D36),
        (0x5DE9, 0x68, 0x5D40),
        (0x5E40, 0x68, 0x5E14),
        (0x5EA0, 0x68, 0x5E69),
        (0x5F00, 0x68, 0x5EC9),
        (0x5F50, 0x68, 0x5F29),
        (0x5FA0, 0x68, 0x5F79),
        (0x5FF0, 0x68, 0x5FC9),
        (0x6050, 0x68, 0x6019),
        (0x60A0, 0x68, 0x6079),
        (0x6100, 0x68, 0x60C9),
        (0x6160, 0x68, 0x6129),
        (0x61C0, 0x68, 0x6189),
        (0x6210, 0x68, 0x61E9),
        (0x6260, 0x68, 0x6239),
        (0x62B0, 0x68, 0x6289),
        (0x6310, 0x68, 0x62D9),
        (0x6370, 0x68, 0x6339),
        (0x63D0, 0x68, 0x6399),
        (0x643A, 0xB8, 0x63F9),
        (0x6465, 0x68, 0x63F9),
        (0x64A3, 0x68, 0x6486),
        (0x652A, 0x68, 0x64D2),
        (0x65DA, 0x68, 0x657C),
        (0x66BA, 0xB8, 0x6660),
        (0x676A, 0x68, 0x6708),
        (0x681A, 0x68, 0x67BC),
        (0x68DA, 0x68, 0x686C),
        (0x699A, 0x68, 0x692C),
        (0x6A4A, 0x68, 0x69EC),
        (0x6B0A, 0x68, 0x6A9C),
        (0x6B8A, 0x68, 0x6486),
        (0x6C4A, 0x68, 0x6BDC),
        (0x6D3C, 0x68, 0x6C9C),
        (0x6D8C, 0x68, 0x6CD5),
        (0x6E1A, 0x68, 0x6DBE),
        (0x6ECA, 0x68, 0x6E6C),
        (0x6F7A, 0x68, 0x6F1C),
        (0x702A, 0x68, 0x6FCC),
        (0x70DA, 0x68, 0x707C),
        (0x719A, 0x68, 0x712C),
        (0x77B8, 0x68, 0x7786),  # About Netscape passes "about:" to the URL loader.
        # Open File, Save As, and Document Source.
        (0x374C, 0x68, 0x36F4),
        (0x3A80, 0x68, 0x399F),
        (0x3A92, 0x68, 0x39C2),
        (0x3C3A, 0x68, 0x39D2),
        (0x3C4E, 0x68, 0x39DD),
        (0x3C62, 0x68, 0x39E7),
        (0x3C76, 0x68, 0x399F),
        (0x3DB9, 0x68, 0x39F0),
        (0x3ED9, 0x68, 0x3E85),
        (0x3F30, 0x68, 0x3E85),
        (0x424B, 0x68, 0x39DD),
        (0x4260, 0x68, 0x39E7),
        (0x4278, 0x68, 0x39D2),
        (0x431A, 0xBF, 0x39DD),
        (0x432F, 0x68, 0x420C),
        (0x435E, 0x68, 0x4218),
        (0x4430, 0x68, 0x3E85),
        (0x4545, 0x68, 0x44EC),
        (0x4556, 0x68, 0x44EC),
        # Page and link context menus.
        (0x9CF4, 0x68, 0x9AEA),
        (0x9D44, 0x68, 0x7786),
        (0x9DFF, 0x68, 0x9B07),
        (0x9EEE, 0x68, 0x9B0F),
        (0x9F08, 0x68, 0x9B15),
        (0x9F1F, 0x68, 0x9B1B),
        (0xA002, 0xBF, 0x7E90),
        (0xA0EC, 0x68, 0x9B2A),
        (0xA114, 0x68, 0x9B35),
        (0xA1D8, 0x68, 0x9B40),
        (0xA35E, 0x68, 0x9B2A),
        (0xA386, 0x68, 0x9B35),
        (0xA448, 0x68, 0x9B40),
        (0xA7D4, 0x68, 0x9B2A),
        # File selector and print dialog.
        (0xE205, 0x68, 0xE06B),
        (0xE294, 0x68, 0xE07E),
        (0xE2AB, 0x68, 0xD095),
        (0xE301, 0x68, 0xE08B),
        (0xE31E, 0x68, 0xE091),
        (0xE351, 0x68, 0xE09C),
        (0xE362, 0x68, 0xE0A1),
        (0xE39E, 0x68, 0xE091),
        (0xE438, 0x68, 0xE0A4),
        (0xE5C9, 0x68, 0xE0AB),
        (0xEA0F, 0xBE, 0xE8D3),
        (0xEB6C, 0x68, 0xE8D6),
        (0xEB7E, 0x68, 0xE8DC),
        (0x12F9F, 0x68, 0xEE1B),
    ):
        prefix = bytes([opcode])
        replace(app, instruction - app_base, prefix + struct.pack("<I", pointer),
                prefix + struct.pack("<I", CODE_BASE + pointer))
    # Stream names and suggested filenames stored directly in memory.
    for instruction, encoding in (
        (0x42E3, "c7 02 05 42 00 00"),
        (0x4747, "c7 00 e0 46 00 00"),
        (0xE907, "c7 45 e8 c8 e8 00 00"),
        (0xEB90, "c7 45 e0 e1 e8 00 00"),
        (0xEBB8, "c7 45 e0 e6 e8 00 00"),
    ):
        expected = bytes.fromhex(encoding)
        replace(app, instruction - app_base, expected, expected[:-1] + b"\x80")
    # The same widget name is passed to Xt by several dialog constructors.
    for instruction in (0xD413, 0xEF8C, 0xF931, 0x106CD, 0x1130D,
                        0x12EAA, 0x1429D, 0x14C3A, 0x153DE):
        replace(app, instruction - app_base, bytes.fromhex("68 9b d0 00 00"),
                bytes.fromhex("68 9b d0 00 80"))

    # An empty string shared by text fields and dialog defaults.
    for instruction, opcode in (
        (0xCD4E, 0xB8), (0xDC91, 0x68), (0xDE8E, 0xB9),
        (0xDF6A, 0xBB), (0xE5BC, 0xB8), (0xEFFF, 0xB8),
        (0xF1B7, 0x68), (0xF201, 0xB8), (0xFC18, 0x68),
        (0xFC41, 0xB8), (0xFC6E, 0xB8), (0x104E1, 0x68),
        (0x1083D, 0xB8), (0x10E38, 0xB8), (0x13EF9, 0x68), (0x1439D, 0xB8),
    ):
        prefix = bytes([opcode])
        replace(app, instruction - app_base, prefix + bytes.fromhex("2b cd 00 00"),
                prefix + bytes.fromhex("2b cd 00 80"))
    replace(app, 0xF1EC - app_base, bytes.fromhex("c7 45 fc 2b cd 00 00"),
            bytes.fromhex("c7 45 fc 2b cd 00 80"))

    # Low switch tables are data, but their branch targets stay logical.
    for instruction, sib, table in (
        (0x2989, 0x85, 0x2994), (0xBD39, 0x85, 0xBD40),
        (0xC52D, 0x95, 0xC540), (0xEB40, 0x95, 0xEB48),
    ):
        prefix = bytes([0xFF, 0x24, sib])
        replace(app, instruction - app_base, prefix + struct.pack("<I", table),
                prefix + struct.pack("<I", CODE_BASE + table))

    # XtAppAddActions receives 54 pairs of a name and a callback.
    # Only name pointers can use the readable alias.
    actions_offset = 0x38A3F8 - app_base
    if struct.unpack_from("<2I", app, actions_offset) != (0xB0C6, 0xA9E0):
        raise ValueError("unexpected Netscape Xt action table")
    # Menu and toolbar descriptors are 24-byte records with the name first.
    menus_offset = 0x38745C - app_base
    menus_end = 0x38A2DC - app_base
    if struct.unpack_from("<3I", app, menus_offset) != (0x7D04, 0, 1):
        raise ValueError("unexpected Netscape menu descriptor table")
    # Page/link, image, and delayed-image descriptors are in separate arrays.
    context_menus = []
    for address, count, name in (
        (0x38A2E4, 7, 0x7E98),
        (0x38A390, 3, 0x9A2F),
        (0x38A3DC, 1, 0x9A39),
    ):
        offset = address - app_base
        if struct.unpack_from("<I", app, offset) != (name,):
            raise ValueError(f"unexpected Netscape context menu descriptor at {address:#x}")
        context_menus.append(range(offset, offset + count * 24, 24))
    for offsets in (range(actions_offset, actions_offset + 54 * 8, 8),
                    range(menus_offset, menus_end, 24),
                    *context_menus):
        for offset in offsets:
            name, = struct.unpack_from("<I", app, offset)
            if app_base <= name < 0x10000:
                struct.pack_into("<I", app, offset, CODE_BASE + name)

    # Replace the startup root-window XGetImage entropy sample with getrandom.
    # Xwayland can reject the root read with BadMatch.
    entropy_call = 0x3762A
    replace(app, entropy_call - app_base, bytes.fromhex("e8 89 4d 00 00"),
            b"\xe8" + struct.pack("<i", symbols["seed_random"] - entropy_call - 5))

    # The HTTP header parser can leave the charset state at 2 (reload pending).
    # Once the stream installs the header charset, mark it as 1 (settled) so a
    # later META tag does not restart the document inside the HTTP callback.
    # Use the padding after the original jump and keep its destination.
    replace(app, 0x1844A5 - app_base, bytes.fromhex("eb 42 90 90 90 90 90 90"),
            bytes.fromhex("66 c7 42 7c 01 00 eb 3c"))

    syscall_hook(loader, 0x34BC, loader_address + 0x34BC,
                 bytes.fromhex("8b 5d 08"), shim_address)
    # cache_init() returns NULL when falling back to the built-in search path.
    replace(loader, 0x1361, bytes.fromhex("e8 3a 08 00 00"), bytes.fromhex("31 c0 90 90 90"))

    bootstrap = boot.read_bytes()
    if symbols["_start"] != boot_address or not 0 < len(bootstrap) <= PAGE:
        raise ValueError("bootstrap must fit in a single page")
    bss_start = symbols["shim_bss_start"]
    bss_size = symbols["shim_bss_end"] - bss_start
    if bss_start != boot_address + PAGE or not 0 < bss_size <= PAGE:
        raise ValueError("bootstrap data must fit in the next page")
    image = elf32(boot_address, bootstrap, bss_size)
    if align(len(image)) != app_offset:
        raise ValueError("runtime payload offset does not match bootstrap")
    image.extend(bytes(app_offset - len(image)))
    image.extend(app[:text_size + data_size])
    image.extend(libc[:libc_size])
    image.extend(libm[:libm_size])
    image.extend(loader[:loader_file_size])
    image.extend(bytes(align(loader_memory_size) - loader_file_size))

    output = stage / "netscape.elf"
    output.write_bytes(image)
    output.chmod(0o755)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
