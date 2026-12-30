// Adapt the remaining internal operations from services.s to libSystem.
// The descriptor API itself lives in packages/vela/src/hostsys_darwin.s.
#define _DARWIN_C_SOURCE
#define _DEFAULT_SOURCE
#include <dirent.h>
#include <errno.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdint.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

long vela_darwin_result(long);

// directoryNames drains an entire stream before recursing. Keep the stream
// between calls so a buffered readdir never skips names at a batch boundary.
static long names(int fd, unsigned char *out, size_t capacity) {
    static DIR *stream;
    static int active;
    if (stream && active != fd) return -22;
    if (!stream) {
        int copy = dup(fd);
        if (copy == -1) return vela_darwin_result(-1);
        stream = fdopendir(copy);
        if (!stream) {
            long error = vela_darwin_result(-1);
            close(copy);
            return error;
        }
        active = fd;
    }
    size_t used = 0;
    long status = 0;
    for (;;) {
        // Darwin names fit in d_name, including a terminating zero.
        if (capacity - used < 19 + sizeof(((struct dirent *)0)->d_name) + 7) {
            if (used) return (long)used;
            status = -22;
            break;
        }
        errno = 0;
        struct dirent *entry = readdir(stream);
        if (!entry) {
            if (errno) status = vela_darwin_result(-1);
            else if (used) return (long)used;
            break;
        }
        size_t length = strlen(entry->d_name) + 1;
        size_t width = (19 + length + 7) & ~(size_t)7;
        unsigned char *record = out + used;
        memset(record, 0, width);
        record[16] = (unsigned char)width;
        record[17] = (unsigned char)(width >> 8);
        memcpy(record + 19, entry->d_name, length);
        used += width;
    }
    closedir(stream);
    stream = NULL;
    return status;
}

// MSG_TRUNC is an output flag on Darwin. The Vela reader checks for a
// length above its capacity. Return one extra byte to signal truncation.
static long datagram(int fd, void *data, size_t count, unsigned char *peer) {
    struct sockaddr_storage storage;
    struct iovec part = {data, count};
    struct msghdr msg = {0};
    msg.msg_name = &storage;
    msg.msg_namelen = sizeof storage;
    msg.msg_iov = &part;
    msg.msg_iovlen = 1;
    ssize_t n = recvmsg(fd, &msg, 0);
    if (n < 0) return vela_darwin_result(-1);
    memset(peer, 0, 28);
    if (storage.ss_family == AF_INET) {
        memcpy(peer, &storage, 16);
        peer[0] = 2;
    } else if (storage.ss_family == AF_INET6) {
        memcpy(peer, &storage, 28);
        peer[0] = 10;
    } else return -97;
    peer[1] = 0;
    return msg.msg_flags & MSG_TRUNC ? (long)count + 1 : n;
}

long vela_darwin_service(long a, long b, long c, long d, long e, long f, long number) {
    switch (number) {
        case 61: return names((int)a, (unsigned char *)b, (size_t)c);
        case 95: {
            if (a != 1 || b <= 0 || d != 0x1000005) return -22;
            siginfo_t info = {0};
            if (waitid(P_PID, (id_t)b, &info, WEXITED | WNOHANG | WNOWAIT) < 0)
                return vela_darwin_result(-1);
            *(int32_t *)(c + 16) = info.si_pid;
            return 0;
        }
        case 129:
            if (a <= 0 || b != 9) return -22;
            return vela_darwin_result(kill((pid_t)a, SIGKILL));
        case 206:
            if (d != 0x4000 || e || f) return -22;
            return vela_darwin_result(send((int)a, (const void *)b, (size_t)c, MSG_NOSIGNAL));
        case 207:
            if (d == 66 && !e && !f)
                return vela_darwin_result(recv((int)a, (void *)b, (size_t)c, MSG_PEEK | MSG_DONTWAIT));
            if (d != 32 || !e || !f || *(uint32_t *)f != 28) return -22;
            return datagram((int)a, (void *)b, (size_t)c, (unsigned char *)e);
        case 208:
            if (b != 1 || (c != 8 && c != 18) || e != sizeof(int)) return -22;
            return vela_darwin_result(setsockopt((int)a, SOL_SOCKET, c == 8 ? SO_RCVBUF : SO_RCVLOWAT,
                                                 (void *)d, sizeof(int)));
        case 260:
            if (a <= 0 || (c != 0 && c != 1) || d) return -22;
            return vela_darwin_result(waitpid((pid_t)a, (int *)b, c ? WNOHANG : 0));
        default: return -38;
    }
}
