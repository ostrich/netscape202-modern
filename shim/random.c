#include "linux32.h"

extern void netscape_random_update(const void *bytes, unsigned int size);

void seed_random(void)
{
    enum { SYS_getrandom = 355, EINTR = 4 };
    unsigned char seed[32];
    int count;

    do {
        count = syscall3(SYS_getrandom, (unsigned int)seed, sizeof(seed), 0);
    } while (count == -EINTR);
    if (count > 0)
        netscape_random_update(seed, count);
}
