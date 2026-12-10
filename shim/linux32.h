/* Raw i386 Linux syscalls used by the freestanding compatibility code. */

static inline int syscall3(int number, unsigned int first, unsigned int second,
                           unsigned int third)
{
    int result;

    __asm__ volatile ("int $0x80" : "=a"(result)
                      : "0"(number), "b"(first), "c"(second), "d"(third)
                      : "memory", "cc");
    return result;
}

static inline int syscall4(int number, unsigned int first, unsigned int second,
                           unsigned int third, unsigned int fourth)
{
    int result;

    __asm__ volatile ("int $0x80" : "=a"(result)
                      : "0"(number), "b"(first), "c"(second), "d"(third), "S"(fourth)
                      : "memory", "cc");
    return result;
}
