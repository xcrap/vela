// Darwin adapters for the closed set of Linux AArch64 calls used by the
// Vela compiler and bundle loader. Only the bootstrap runtime calls these.
#define _DARWIN_C_SOURCE
#define _DEFAULT_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

// Preserve precisely the error distinctions used by kernel.s and io.s.
// In particular, only a missing leaf may trigger package lookup.
static long result(long value) {
    if (value >= 0) return value;
    switch (errno) {
        case ENOENT: return -2;
        case EINTR: return -4;
        case EFBIG: return -27;
        default: return -5;
    }
}

static int directory(long fd) {
    return fd == -100 ? AT_FDCWD : (int)fd;
}

// io.s walks one directory component at a time. Keep O_NOFOLLOW on
// every component and require exclusive creation for linker outputs.
static long open_file(long fd, const char *path, long flags, long mode) {
    int local = O_CLOEXEC | O_NOFOLLOW;
    switch (flags) {
        case 0x28c000: local |= O_RDONLY | O_DIRECTORY; break;
        case 0x088000: local |= O_RDONLY; break;
        case 0x088900: local |= O_RDONLY | O_NONBLOCK | O_NOCTTY; break;
        case 0x0880c1:
            if (mode != 0600) return -22;
            return result(openat(directory(fd), path, local | O_WRONLY | O_CREAT | O_EXCL, 0600));
        default: return -22;
    }
    return result(openat(directory(fd), path, local));
}

// x0..x5 are the arguments. abi.s passes the Linux call number in x6.
long vela_darwin_call(long a, long b, long c, long d, long e, long f, long number) {
    switch (number) {
        case 35:
            if (c != 0) return -22;
            return result(unlinkat(directory(a), (const char *)b, 0));
        case 56: return open_file(a, (const char *)b, c, d);
        case 57: return result(close((int)a));
        case 63: return result(read((int)a, (void *)b, (size_t)c));
        case 64: return result(write((int)a, (const void *)b, (size_t)c));
        case 80: {
            // The Linux caller reserves 128 bytes and reads just st_mode.
            // Darwin's struct stat has a different size and layout.
            struct stat status;
            if (fstat((int)a, &status) < 0) return result(-1);
            *(uint32_t *)(b + 16) = status.st_mode;
            return 0;
        }
        case 93: _exit((int)a);
        case 215: return result(munmap((void *)a, (size_t)b));
        case 222: {
            // arena.s maps only read/write, anonymous, private storage.
            if (a != 0 || c != 3 || d != 34 || e != -1 || f != 0) return -22;
            void *p = mmap(NULL, (size_t)b, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
            return p == MAP_FAILED ? result(-1) : (long)p;
        }
        default: return -38;
    }
}
