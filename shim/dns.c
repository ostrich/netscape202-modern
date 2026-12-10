/* libc4 resolver ABI, built freestanding for the segmented i386 launcher. */

#include "linux32.h"

enum {
    AF_INET = 2,
    HOST_NOT_FOUND = 1,
    TRY_AGAIN = 2,
    HOST_NAME_SIZE = 256,
    LOOKUP_LINE_SIZE = 512,
    STDOUT = 1,
    EINTR = 4,
    O_CLOEXEC = 02000000,
    F_SETFD = 2,
};

enum {
    SYS_exit = 1, SYS_fork = 2, SYS_read = 3, SYS_close = 6,
    SYS_waitpid = 7, SYS_execve = 11, SYS_fcntl = 55, SYS_dup2 = 63,
    SYS_pipe2 = 331, SYS_close_range = 436,
};

struct hostent {
    const char *name;
    char **aliases;
    int address_type;
    int address_length;
    unsigned char **addresses;
};

/* Published libc4 jump slots and data symbols, bound by the bootstrap link. */
extern int libc4_h_errno;
extern char **libc4_environ;
extern int libc4_inet_aton(const char *text, unsigned int *address);
extern const char *libc4_inet_ntoa(unsigned int address);

static struct hostent entry;
static char entry_name[HOST_NAME_SIZE];
static char *entry_aliases[1];
static unsigned char *entry_addresses[2];
static unsigned int entry_address;

static int lookup(const char *database, const char *key, char line[LOOKUP_LINE_SIZE])
{
    static const char getent[] = "/usr/bin/getent";
    const char *argv[] = {getent, database, "--", key, 0};
    char discard[256];
    int pipefd[2], pid, status, read_count, wait_result;
    unsigned int used = 0;

    if (syscall3(SYS_pipe2, (unsigned int)pipefd, O_CLOEXEC, 0) < 0)
        return TRY_AGAIN;

    pid = syscall3(SYS_fork, 0, 0, 0);
    if (pid == 0) {
        syscall3(SYS_close, pipefd[0], 0, 0);
        if (pipefd[1] == STDOUT)
            status = syscall3(SYS_fcntl, STDOUT, F_SETFD, 0);
        else
            status = syscall3(SYS_dup2, pipefd[1], STDOUT, 0);
        if (status >= 0) {
            /* Do not keep browser sockets alive in the resolver child. */
            syscall3(SYS_close_range, 3, ~0U, 0);
            syscall3(SYS_execve, (unsigned int)getent, (unsigned int)argv,
                     (unsigned int)libc4_environ);
        }
        syscall3(SYS_exit, 127, 0, 0);
        __builtin_unreachable();
    }

    syscall3(SYS_close, pipefd[1], 0, 0);
    if (pid < 0) {
        syscall3(SYS_close, pipefd[0], 0, 0);
        return TRY_AGAIN;
    }

    /* Keep enough text for the first line and drain any additional records. */
    do {
        unsigned int remaining = LOOKUP_LINE_SIZE - 1 - used;
        char *buffer = remaining ? line + used : discard;
        read_count = syscall3(SYS_read, pipefd[0], (unsigned int)buffer,
                              remaining ? remaining : sizeof(discard));
        if (read_count > 0 && remaining)
            used += read_count;
    } while (read_count > 0 || read_count == -EINTR);
    line[used] = '\0';
    syscall3(SYS_close, pipefd[0], 0, 0);
    do {
        wait_result = syscall3(SYS_waitpid, pid, (unsigned int)&status, 0);
    } while (wait_result == -EINTR);

    if (read_count < 0 || wait_result != pid || (status != 0 && status != (2 << 8)))
        return TRY_AGAIN;
    return status == 0 && used ? 0 : HOST_NOT_FOUND;
}

static int field_char(char c)
{
    return c && c != ' ' && c != '\t' && c != '\n';
}

static struct hostent *finish_lookup(const char *name, unsigned int address)
{
    unsigned int length = 0;
    while (length < HOST_NAME_SIZE - 1 && field_char(name[length])) {
        entry_name[length] = name[length];
        ++length;
    }
    if (!length || field_char(name[length])) {
        libc4_h_errno = HOST_NOT_FOUND;
        return 0;
    }

    entry_name[length] = '\0';
    entry_address = address;
    entry_addresses[0] = (unsigned char *)&entry_address;
    entry = (struct hostent){entry_name, entry_aliases, AF_INET, 4, entry_addresses};
    libc4_h_errno = 0;
    return &entry;
}

struct hostent *dns_gethostbyname(const char *name)
{
    char line[LOOKUP_LINE_SIZE];
    char *end = line;
    unsigned int address;

    libc4_h_errno = HOST_NOT_FOUND;
    if (!name || !*name)
        return 0;
    if (!libc4_inet_aton(name, &address)) {
        libc4_h_errno = lookup("ahostsv4", name, line);
        if (libc4_h_errno)
            return 0;

        while (field_char(*end))
            ++end;
        *end = '\0';
        if (!libc4_inet_aton(line, &address)) {
            libc4_h_errno = HOST_NOT_FOUND;
            return 0;
        }
    }
    return finish_lookup(name, address);
}

struct hostent *dns_gethostbyaddr(const void *bytes, int length, int family)
{
    const unsigned char *input = bytes;
    unsigned int address;
    unsigned char *output = (unsigned char *)&address;
    char line[LOOKUP_LINE_SIZE];
    const char *name = line;

    libc4_h_errno = HOST_NOT_FOUND;
    if (!input || length != 4 || family != AF_INET)
        return 0;
    for (int i = 0; i < 4; ++i)
        output[i] = input[i];

    libc4_h_errno = lookup("hosts", libc4_inet_ntoa(address), line);
    if (libc4_h_errno)
        return 0;
    while (field_char(*name))
        ++name;
    while (*name == ' ' || *name == '\t')
        ++name;
    return finish_lookup(name, address);
}
