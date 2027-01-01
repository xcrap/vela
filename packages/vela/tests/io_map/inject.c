// Interposed into a probe by io_map.py to reach paths that a healthy disk
// never takes. INJECT lists the faults as words.
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

static int on(const char *word) {
    const char *list = getenv("INJECT");
    return list && strstr(list, word);
}
static int turn;

static int my_open(const char *path, int flags, ...) {
    va_list args;
    va_start(args, flags);
    int mode = flags & O_CREAT ? va_arg(args, int) : 0;
    va_end(args);
    if (on("eintr") && turn++ % 3 != 2) { errno = EINTR; return -1; }
    return open(path, flags, mode);
}
static ssize_t my_pread(int fd, void *data, size_t size, off_t at) {
    if (on("eintr") && turn++ % 3 != 2) { errno = EINTR; return -1; }
    if (on("eio")) { errno = EIO; return -1; }
    if (on("short") && size > 777) size = 777;
    if (on("shrink")) truncate(getenv("CUT"), atol(getenv("CUT_TO")));
    return pread(fd, data, size, at);
}
static void *my_mmap(void *at, size_t size, int prot, int flags, int fd, off_t offset) {
    if (fd >= 0 && flags & MAP_FIXED) {  // The kernel's own mapping, not one by libSystem.
        if (on("nomap")) { errno = ENODEV; return MAP_FAILED; }
        if (on("shared")) flags = (flags & ~MAP_PRIVATE) | MAP_SHARED;
        // Another process cuts the file just before the mapping exists.
        if (on("cut")) truncate(getenv("CUT"), atol(getenv("CUT_TO")));
    }
    // Spread large extents over the address space in no particular order.
    if (fd < 0 && on("scatter") && size >= 1 << 20)
        at = (void *)(0x300000000ul + (turn++ * 7919ul % 1021) * 0x10000000ul);
    return mmap(at, size, prot, flags, fd, offset);
}
static int my_close(int fd) {
    struct stat info;
    int big = !fstat(fd, &info) && S_ISREG(info.st_mode) && info.st_size >= 1 << 20;
    int result = close(fd);
    if (big && on("stray")) *(volatile int *)mmap(0, 16384, PROT_NONE, MAP_ANON | MAP_PRIVATE, -1, 0);
    return result;
}
static void earlier(int sig) { (void)sig; write(2, "earlier handler\n", 16); _exit(5); }
__attribute__((constructor)) static void start(void) { if (on("earlier")) signal(SIGBUS, earlier); }

#define INTERPOSE(mine, theirs) \
    __attribute__((used, section("__DATA,__interpose"))) static const void *pair_##theirs[2] = {(void *)mine, (void *)theirs}
INTERPOSE(my_open, open);
INTERPOSE(my_pread, pread);
INTERPOSE(my_mmap, mmap);
INTERPOSE(my_close, close);
