// Hosted Linux interface for http.linuxsys. The ARM64 version is in
// hostsys_linux.s and freestanding.s. Preserve the same argument checks
// before narrowing to kernel types, and return errors as wrapping -errno.
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <sys/prctl.h>
#include <sys/random.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <time.h>

static uint64_t vx_os_result(ssize_t result) {
    return result < 0 ? (uint64_t)-errno : (uint64_t)result;
}

static int vx_os_span(const void *p, size_t n, size_t needed) {
    return n >= needed && n <= UINTPTR_MAX - (uintptr_t)p && (!n || p);
}

static int vx_os_slice(uint64_t fd, const void *p, size_t n, size_t start, size_t count) {
    return fd <= INT_MAX && vx_os_span(p, n, start) && count <= n - start;
}

uint64_t vx_host_osArg(uint64_t index, uint8_t *p, size_t n) {
    // Hosted programs use vx_arg. Only freestanding osArg reads the initial stack.
    (void)index; (void)p; (void)n;
    return 0;
}

_Noreturn void vx_host_osExit(uint64_t code) { _exit(code & 255); }

uint64_t vx_host_osRead(uint64_t fd, uint8_t *p, size_t n, size_t start, size_t count) {
    if (!vx_os_slice(fd, p, n, start, count)) return -EINVAL;
    return vx_os_result(read(fd, start ? p + start : p, count));
}

uint64_t vx_host_osWrite(uint64_t fd, const uint8_t *p, size_t n, size_t start, size_t count) {
    if (!vx_os_slice(fd, p, n, start, count)) return -EINVAL;
    if (start) p += start;
    if (fd == 1 || fd == 2) return vx_os_result(write(fd, p, count));
    return vx_os_result(send(fd, p, count, MSG_NOSIGNAL));
}

void vx_host_osClose(uint64_t fd) {
    if (fd <= INT_MAX) close(fd);
}

uint64_t vx_host_osRandom(uint8_t *p, size_t n, uint64_t flags) {
    if (!vx_os_span(p, n, 0) || flags > GRND_NONBLOCK) return -EINVAL;
    return vx_os_result(getrandom(p, n, flags));
}

static uint64_t vx_os_clock(clockid_t type, uint8_t *p, size_t n) {
    struct timespec t;
    if (!vx_os_span(p, n, sizeof t)) return -EINVAL;
    if (clock_gettime(type, &t)) return -errno;
    memcpy(p, &t, sizeof t);
    return 0;
}
uint64_t vx_host_osTime(uint8_t *p, size_t n) { return vx_os_clock(CLOCK_MONOTONIC, p, n); }
uint64_t vx_host_osRealtime(uint8_t *p, size_t n) { return vx_os_clock(CLOCK_REALTIME, p, n); }

uint64_t vx_host_osPollMany(uint8_t *fds, size_t n, uint64_t count, const uint8_t *timeout, size_t len) {
    struct timespec t;
    if (count > 4096 || !vx_os_span(fds, n, count * sizeof(struct pollfd)) ||
        !vx_os_span(timeout, len, sizeof t)) return -EINVAL;
    memcpy(&t, timeout, sizeof t);
    return vx_os_result(ppoll((struct pollfd *)fds, count, &t, NULL));
}

uint64_t vx_host_osPoll(uint8_t *fds, size_t n, const uint8_t *timeout, size_t len) {
    return vx_host_osPollMany(fds, n, 1, timeout, len);
}

// No process groups. Restrict prctl to a single parent-death signal.
uint64_t vx_host_osFork(void) { return vx_os_result(fork()); }
uint64_t vx_host_osParent(void) { return getppid(); }
uint64_t vx_host_osPid(void) { return getpid(); }

uint64_t vx_host_osWait(uint64_t pid, uint8_t *p, size_t n) {
    int status;
    if (!pid || (pid > INT_MAX && pid != UINT64_MAX) || !vx_os_span(p, n, sizeof status))
        return -EINVAL;
    pid_t result = waitpid((pid_t)pid, &status, 0);
    if (result < 0) return -errno;
    memcpy(p, &status, sizeof status);
    return result;
}

uint64_t vx_host_osKill(uint64_t pid, uint64_t sig) {
    if (!pid || pid > INT_MAX || sig > 64) return -EINVAL;
    return vx_os_result(kill(pid, sig));
}

uint64_t vx_host_osParentSignal(uint64_t option, uint64_t sig, uint64_t a, uint64_t b, uint64_t c) {
    if (option != PR_SET_PDEATHSIG || sig > 64 || a || b || c) return -EINVAL;
    return vx_os_result(prctl(PR_SET_PDEATHSIG, sig, 0UL, 0UL, 0UL));
}

static volatile sig_atomic_t vx_os_pending;
static void vx_os_stop(int sig) {
    (void)sig;
    vx_os_pending = 1;
}

uint64_t vx_host_osDraining(void) { return vx_os_pending; }

uint64_t vx_host_osDrain(uint64_t enable) {
    static struct sigaction previous_int, previous_term;
    static int installed;
    if (enable > 1) return -EINVAL;
    if (enable == (uint64_t)installed) return 0;
    if (enable) {
        struct sigaction action = {.sa_handler = vx_os_stop};
        sigemptyset(&action.sa_mask);
        vx_os_pending = 0;
        if (sigaction(SIGINT, &action, &previous_int)) return -errno;
        if (sigaction(SIGTERM, &action, &previous_term)) {
            int error = errno;
            sigaction(SIGINT, &previous_int, NULL);
            return -error;
        }
    } else {
        if (sigaction(SIGTERM, &previous_term, NULL) || sigaction(SIGINT, &previous_int, NULL))
            return -errno;
        vx_os_pending = 0;
    }
    installed = enable;
    return 0;
}

// Match the Linux ARM64 path and descriptor protections. Verify type on
// the open descriptor before truncation, including when a path changes.
static int vx_os_path(const char *s) {
    if (!s || !vx_len(s)) return EINVAL;
    size_t n = vx_len(s);
    if (n >= PATH_MAX) return ENAMETOOLONG;
    return s[n] || memchr(s, 0, n) ? EINVAL : 0;
}

uint64_t vx_host_osOpen(const char *path, uint64_t mode) {
    int error = vx_os_path(path);
    if (error) return -error;
    if (mode == 4) return vx_os_result(open(path, O_RDONLY | O_CLOEXEC));
    if (mode > 3 && mode != 5) return -EINVAL;
    int flags = O_NONBLOCK | O_CLOEXEC;
    if (mode == 5) mode = 0;
    else flags |= O_NOFOLLOW;
    if (mode) flags |= O_WRONLY | O_CREAT;
    if (mode == 2) flags |= O_APPEND;
    if (mode == 3) flags |= O_EXCL;
    int fd = open(path, flags, 0600);
    if (fd < 0) return -errno;
    struct stat st;
    if (fstat(fd, &st)) error = errno;
    else if (!S_ISREG(st.st_mode)) error = EINVAL;
    else if (mode == 1 && ftruncate(fd, 0)) error = errno;
    if (!error) return fd;
    close(fd);
    return -error;
}

uint64_t vx_host_osFileRead(uint64_t fd, uint64_t offset, uint8_t *p, size_t n, size_t count) {
    if (fd > INT_MAX || offset > INT64_MAX || !vx_os_span(p, n, count)) return -EINVAL;
    return vx_os_result(pread(fd, p, count, offset));
}

uint64_t vx_host_osFileWrite(uint64_t fd, const uint8_t *p, size_t n, size_t start, size_t count) {
    if (!vx_os_slice(fd, p, n, start, count)) return -EINVAL;
    return vx_os_result(write(fd, start ? p + start : p, count));
}

uint64_t vx_host_osFileInfo(uint64_t fd, uint8_t *p, size_t n) {
    struct stat st;
    if (fd > INT_MAX || !vx_os_span(p, n, 64)) return -EINVAL;
    if (fstat(fd, &st)) return -errno;
    uint64_t fields[8] = {st.st_size, st.st_mtim.tv_sec, st.st_mode, st.st_dev,
                          st.st_ino, st.st_mtim.tv_nsec, st.st_ctim.tv_sec, st.st_ctim.tv_nsec};
    memcpy(p, fields, sizeof fields);
    return 0;
}

uint64_t vx_host_osRename(const char *from, const char *to) {
    int error = vx_os_path(from);
    if (!error) error = vx_os_path(to);
    return error ? (uint64_t)-error : vx_os_result(rename(from, to));
}

uint64_t vx_host_osUnlink(const char *path) {
    int error = vx_os_path(path);
    return error ? (uint64_t)-error : vx_os_result(unlink(path));
}

// A populated byte cell owns exactly one reference, even on self-assignment.
static uint64_t vx_os_words[262144];
static const char *vx_os_blobs[65536];

uint64_t vx_host_osCellGet(uint64_t index) {
    return index < 262144 ? vx_os_words[index] : 0;
}
void vx_host_osCellSet(uint64_t index, uint64_t value) {
    if (index < 262144) vx_os_words[index] = value;
}
const char *vx_host_osCellBlob(uint64_t index) {
    if (index >= 65536 || !vx_os_blobs[index]) return VX_EMPTY;
    vx_retain(vx_os_blobs[index]);
    return vx_os_blobs[index];
}
void vx_host_osCellStore(uint64_t index, const char *value) {
    if (index >= 65536) return;
    vx_retain(value);
    const char *old = vx_os_blobs[index];
    vx_os_blobs[index] = value;
    if (old) vx_release(old);
}
