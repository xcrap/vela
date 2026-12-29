// Included only in the socket-enabled runtime. The compiler owns the handle,
// closes it on every lexical exit and never exposes a descriptor to Vela.
#include <arpa/inet.h>
#include <poll.h>
#ifdef __APPLE__
#include <sys/event.h>
#endif
#include <stdbool.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <time.h>
#include <signal.h>
#include <netinet/in.h>

enum vx_net_kind { VX_UNUSED, VX_LISTENER, VX_CONNECTING, VX_STREAM, VX_UDP, VX_WATCH };
struct vx_socket {
    int fd;
    enum vx_net_kind kind;
    bool cancelled;
#ifdef __APPLE__
    bool scheduled;
#endif
    uint32_t read_batch;
    pid_t worker;
    struct sockaddr_storage peer;
    struct vx_socket *prev, *next;
};

static _Thread_local vx_socket *vx_open_sockets;
static _Thread_local unsigned vx_workers;
static _Thread_local bool vx_in_worker;

static vx_count vx_count_ok(uint64_t n) { return (vx_count){n, VX_EMPTY}; }
static vx_count vx_net_error(const char *msg) {
    return (vx_count){0, vx_copy(msg, strlen(msg))};
}
static vx_count vx_net_errno(void) {
    // A nonblocking miss is normal flow. Like a string literal, zero
    // references make this immutable status safe to retain and release.
    static const struct { uint64_t refs, len; char text[12]; } blocked = {0, 11, "would block"};
    if (errno == EWOULDBLOCK || errno == EAGAIN) return (vx_count){0, blocked.text};
    return vx_net_error(strerror(errno));
}
static vx_count vx_net_state(vx_socket *s) {
    return vx_net_error(s->cancelled ? "cancelled" : "invalid socket state");
}

uint64_t vx_net_now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

vx_socket *vx_net_new(void) {
    vx_socket *s = calloc(1, sizeof(*s));
    if (!s) vx_oom();
    s->fd = -1;
    s->next = vx_open_sockets;
    if (s->next) s->next->prev = s;
    vx_open_sockets = s;
    return s;
}

static void vx_net_stop(vx_socket *s) {
    if (s->fd >= 0) close(s->fd);
    s->fd = -1;
    s->kind = VX_UNUSED;
    s->peer.ss_family = 0;
    s->read_batch = 0;
    if (s->worker > 0) {
        int status;
        pid_t rc;
        do rc = waitpid(s->worker, &status, WNOHANG); while (rc < 0 && errno == EINTR);
        if (!rc) {
            kill(s->worker, SIGKILL);
            while (waitpid(s->worker, &status, 0) < 0 && errno == EINTR) {}
        }
        s->worker = 0;
        --vx_workers;
    }
}

void vx_net_close(vx_socket *s) { vx_net_stop(s); s->cancelled = false; }
void vx_net_cancel(vx_socket *s) { vx_net_stop(s); s->cancelled = true; }
void vx_net_free(vx_socket *s) {
    vx_net_stop(s);
    if (s->next) s->next->prev = s->prev;
    if (s->prev) s->prev->next = s->next;
    else vx_open_sockets = s->next;
    free(s);
}

// Watch readiness without altering the native driver's descriptor flags.
// A duplicate follows the underlying socket even if the original number is
// subsequently recycled. It cannot be used for stream or datagram I/O.
vx_count vx_net_watch_fd(vx_socket *slot, int fd) {
    if (!slot) return vx_net_error("missing socket slot");
    if (slot->fd >= 0 || slot->worker || slot->cancelled) return vx_net_state(slot);
    // Validate the exact descriptor that will be installed. The driver owns
    // the original and may recycle its descriptor after this call.
    int copy = fcntl(fd, F_DUPFD_CLOEXEC, 3);
    if (copy < 0) return vx_net_errno();
    int flags = fcntl(copy, F_GETFL);
    int kind;
    socklen_t len = sizeof(kind);
    if (flags < 0 || getsockopt(copy, SOL_SOCKET, SO_TYPE, &kind, &len)) {
        vx_count error = vx_net_errno();
        close(copy);
        return error;
    }
    if (!(flags & O_NONBLOCK)) {
        close(copy);
        return vx_net_error("expected a nonblocking socket");
    }
    slot->fd = copy;
    slot->kind = VX_WATCH;
    return vx_count_ok(0);
}

static bool vx_net_config(int fd) {
    int flags = fcntl(fd, F_GETFL);
    if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0 ||
        fcntl(fd, F_SETFD, FD_CLOEXEC) < 0) return false;
#ifdef __linux__
    // Linux suppresses SIGPIPE per send with MSG_NOSIGNAL.
    return true;
#else
    int one = 1;
    return setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one)) == 0;
#endif
}

static socklen_t vx_net_addr_len(const struct sockaddr_storage *addr) {
    return addr->ss_family == AF_INET ? sizeof(struct sockaddr_in) : sizeof(struct sockaddr_in6);
}

static bool vx_net_addr(struct sockaddr_storage *addr, const char *ip, uint64_t port) {
    if (port > 65535) return false;
    memset(addr, 0, sizeof(*addr));
    struct sockaddr_in *v4 = (void *)addr;
    struct sockaddr_in6 *v6 = (void *)addr;
    if (inet_pton(AF_INET, ip, &v4->sin_addr) == 1) {
        v4->sin_family = AF_INET;
        v4->sin_port = htons(port);
#ifdef __APPLE__
        v4->sin_len = sizeof(*v4);
#endif
        return true;
    }
    if (inet_pton(AF_INET6, ip, &v6->sin6_addr) == 1) {
        v6->sin6_family = AF_INET6;
        v6->sin6_port = htons(port);
#ifdef __APPLE__
        v6->sin6_len = sizeof(*v6);
#endif
        return true;
    }
    return false;
}

static vx_count vx_net_number(struct sockaddr_storage *a) {
    if (a->ss_family == AF_INET) return vx_count_ok(ntohs(((struct sockaddr_in *)a)->sin_port));
    if (a->ss_family == AF_INET6) return vx_count_ok(ntohs(((struct sockaddr_in6 *)a)->sin6_port));
    return vx_net_error("no peer address");
}

vx_count vx_net_port(vx_socket *s) {
    if (s->fd < 0 || s->kind == VX_WATCH) return vx_net_state(s);
    struct sockaddr_storage a;
    socklen_t len = sizeof(a);
    if (getsockname(s->fd, (struct sockaddr *)&a, &len)) return vx_net_errno();
    return vx_net_number(&a);
}
vx_count vx_net_peer_port(vx_socket *s) { return vx_net_number(&s->peer); }
vx_result vx_net_peer_host(vx_socket *s) {
    char ip[INET6_ADDRSTRLEN];
    struct sockaddr_storage *a = &s->peer;
    const void *address;
    if (a->ss_family == AF_INET) address = &((struct sockaddr_in *)a)->sin_addr;
    else if (a->ss_family == AF_INET6) address = &((struct sockaddr_in6 *)a)->sin6_addr;
    else return vx_error("no peer address");
    if (!inet_ntop(a->ss_family, address, ip, sizeof(ip))) return vx_error("invalid peer address");
    return vx_ok(ip, strlen(ip));
}

static vx_count vx_net_open(vx_socket *s, const char *ip, uint64_t port, enum vx_net_kind kind, bool reuse) {
    if (s->worker || s->fd >= 0 || s->cancelled) return vx_net_state(s);
    struct sockaddr_storage a;
    if (!vx_net_addr(&a, ip, port)) return vx_net_error("expected a numeric IP and port 0..65535");
    int fd = socket(a.ss_family, kind == VX_UDP ? SOCK_DGRAM : SOCK_STREAM, 0);
    if (fd < 0) return vx_net_errno();
    if (!vx_net_config(fd)) goto fail;
    if (kind == VX_CONNECTING) {
        if (!connect(fd, (struct sockaddr *)&a, vx_net_addr_len(&a))) kind = VX_STREAM;
        else if (errno != EINPROGRESS) goto fail;
        s->peer = a;
    } else {
        if (reuse) {
            int yes = 1;
            if (setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof yes)) goto fail;
        }
        if (bind(fd, (struct sockaddr *)&a, vx_net_addr_len(&a))) goto fail;
        if (kind == VX_LISTENER && listen(fd, 128)) goto fail;
    }
    s->fd = fd;
    s->kind = kind;
    return vx_count_ok(kind != VX_CONNECTING);
fail: {
    vx_count error = vx_net_errno();
    close(fd);
    return error;
}
}
vx_count vx_net_listen(vx_socket *s, const char *ip, uint64_t port) {
    return vx_net_open(s, ip, port, VX_LISTENER, false);
}
vx_count vx_net_listen_reusable(vx_socket *s, const char *ip, uint64_t port) {
    return vx_net_open(s, ip, port, VX_LISTENER, true);
}
vx_count vx_net_bind(vx_socket *s, const char *ip, uint64_t port) {
    return vx_net_open(s, ip, port, VX_UDP, false);
}
vx_count vx_net_connect(vx_socket *s, const char *ip, uint64_t port) {
    return vx_net_open(s, ip, port, VX_CONNECTING, false);
}

vx_count vx_net_accept(vx_socket *listener, vx_socket *peer) {
    if (listener->kind != VX_LISTENER) return vx_net_state(listener);
    if (peer->worker || peer->fd >= 0 || peer->cancelled) return vx_net_state(peer);
    struct sockaddr_storage a = {0};
    socklen_t len = sizeof(a);
    int fd = accept(listener->fd, (struct sockaddr *)&a, &len);
    if (fd < 0) return vx_net_errno();
    if (!vx_net_config(fd)) {
        vx_count error = vx_net_errno();
        close(fd);
        return error;
    }
    peer->fd = fd;
    peer->peer = a;
    peer->kind = VX_STREAM;
    return vx_count_ok(1);
}
#include "net_io.c"
#include "net_workers.c"
#include "net_reactor.c"
