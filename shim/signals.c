#include "linux32.h"

enum {
    SIGNAL_COUNT = 64,
    SYS_sigaction = 67,
    SYS_rt_sigprocmask = 175,
    SIG_BLOCK = 0,
    SIG_SETMASK = 2,
};

struct old_sigaction {
    unsigned int handler;
    unsigned int mask;
    unsigned int flags;
    unsigned int restorer;
};

extern void signal_bridge(void);
unsigned int signal_handlers[SIGNAL_COUNT];

int signal_compat(int signum, const struct old_sigaction *action,
                  struct old_sigaction *old)
{
    unsigned int index = (unsigned int)signum - 1;
    unsigned int bridge = (unsigned int)signal_bridge;
    unsigned int handler = 0;
    unsigned int previous_mask[2];
    struct old_sigaction replacement;
    int result;

    if (index >= SIGNAL_COUNT)
        return syscall3(SYS_sigaction, signum, (unsigned int)action, (unsigned int)old);

    if (action) {
        unsigned int mask[2] = {0, 0};
        mask[index / 32] = 1U << (index % 32);
        result = syscall4(SYS_rt_sigprocmask, SIG_BLOCK, (unsigned int)mask,
                          (unsigned int)previous_mask, sizeof(mask));
        if (result < 0)
            return result;

        replacement = *action;
        handler = replacement.handler;
        if (handler > 1)
            replacement.handler = bridge;
    }

    result = syscall3(SYS_sigaction, signum, action ? (unsigned int)&replacement : 0,
                      (unsigned int)old);
    if (result == 0) {
        if (old && old->handler == bridge)
            old->handler = signal_handlers[index];
        if (action)
            signal_handlers[index] = handler;
    }
    if (action)
        syscall4(SYS_rt_sigprocmask, SIG_SETMASK, (unsigned int)previous_mask,
                 0, sizeof(previous_mask));
    return result;
}
