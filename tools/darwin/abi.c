// Darwin adapters for the closed set of Linux AArch64 calls used by the
// Vela compiler, bundle loader and shared application runtime.
#define _DARWIN_C_SOURCE
#define _DEFAULT_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

// Preserve the error distinctions used by the loader and file services.
// In particular, only a missing leaf may trigger package lookup.
long vela_darwin_result(long value) {
    if (value >= 0) return value;
    switch (errno) {
        case ENOENT: return -2;
        case EINTR: return -4;
        case EBADF: return -9;
        case ECHILD: return -10;
        case EAGAIN: return -11;
        case EACCES: return -13;
        case ENOTDIR: return -20;
        case EISDIR: return -21;
        case EINVAL: return -22;
        case EMFILE: return -24;
        case EFBIG: return -27;
        case ENOSPC: return -28;
        case EROFS: return -30;
        case EPIPE: return -32;
        case ENAMETOOLONG: return -36;
        case ELOOP: return -40;
        case EMSGSIZE: return -90;
        case ECONNRESET: return -104;
        case ENOBUFS: return -105;
        case ENOTCONN: return -107;
        case ETIMEDOUT: return -110;
        case ECONNREFUSED: return -111;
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
#ifdef VELA_HOSTED
        // readFile accepts streams and follows links. The compiler's own
        // input loader always opens every component with O_NOFOLLOW.
        case 0x080000: local = O_RDONLY | O_CLOEXEC; break;
        case 0x088101: local |= O_WRONLY | O_NOCTTY; break;
        case 0x08c000:
#endif
        case 0x28c000: local |= O_RDONLY | O_DIRECTORY; break;
        case 0x088000: local |= O_RDONLY; break;
        case 0x088900: local |= O_RDONLY | O_NONBLOCK | O_NOCTTY; break;
        case 0x0880c1:
            if (mode != 0600) return -22;
            return vela_darwin_result(openat(directory(fd), path, local | O_WRONLY | O_CREAT | O_EXCL, 0600));
        default: return -22;
    }
    return vela_darwin_result(openat(directory(fd), path, local));
}

#ifdef VELA_HOSTED
long vela_darwin_service(long, long, long, long, long, long, long);
#endif

// x0..x5 are the arguments. abi.s passes the Linux call number in x6.
long vela_darwin_call(long a, long b, long c, long d, long e, long f, long number) {
    switch (number) {
        case 35:
            if (c != 0) return -22;
            return vela_darwin_result(unlinkat(directory(a), (const char *)b, 0));
        case 56: return open_file(a, (const char *)b, c, d);
        case 57: return vela_darwin_result(close((int)a));
        case 63: return vela_darwin_result(read((int)a, (void *)b, (size_t)c));
        case 64: return vela_darwin_result(write((int)a, (const void *)b, (size_t)c));
        case 79:
        case 80: {
            // Match the three fields read by files.s and services.vel.
            struct stat status;
            void *out = (void *)b;
            if (number == 79) {
                if (d != 256) return -22;
                if (fstatat(directory(a), (const char *)b, &status, AT_SYMLINK_NOFOLLOW) < 0)
                    return vela_darwin_result(-1);
                out = (void *)c;
            } else if (fstat((int)a, &status) < 0) return vela_darwin_result(-1);
            uint64_t fields[3] = { (uint64_t)status.st_dev, status.st_ino, status.st_mode };
            memcpy(out, fields, sizeof fields);
            return 0;
        }
        case 93: _exit((int)a);
        case 215: return vela_darwin_result(munmap((void *)a, (size_t)b));
        case 222: {
            // arena.s maps only read/write, anonymous, private storage.
            if (a != 0 || c != 3 || d != 34 || e != -1 || f != 0) return -22;
            void *p = mmap(NULL, (size_t)b, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
            return p == MAP_FAILED ? vela_darwin_result(-1) : (long)p;
        }
#ifdef VELA_HOSTED
        default: return vela_darwin_service(a, b, c, d, e, f, number);
#else
        default: return -38;
#endif
    }
}
