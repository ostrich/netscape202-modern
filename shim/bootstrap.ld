ENTRY(_start)

SECTIONS
{
    . = BOOT_ADDRESS;
    .text : { *(.text .text.*) *(.rodata .rodata.*) }
    . = ALIGN(4096);
    .bss (NOLOAD) : {
        shim_bss_start = .;
        *(.bss .bss.*) *(COMMON)
        shim_bss_end = .;
    }
}
