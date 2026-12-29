// Linux descriptor adapters for http.linuxsys. Validate lengths and full
// words before narrowing, and never let the kernel overwrite a peer buffer
// with a partial address or an unexpected family.
static int vx_os_address_size(size_t n) {
    return n == sizeof(struct sockaddr_in) || n == sizeof(struct sockaddr_in6);
}

static int vx_os_family(const struct sockaddr_storage *addr, size_t n) {
    return (n == sizeof(struct sockaddr_in) && addr->ss_family == AF_INET) ||
           (n == sizeof(struct sockaddr_in6) && addr->ss_family == AF_INET6);
}

static int vx_os_address(struct sockaddr_storage *addr, const uint8_t *p, size_t n) {
    if (!vx_os_address_size(n) || !vx_os_span(p, n, n)) return 0;
    memcpy(addr, p, n);
    return vx_os_family(addr, n);
}

static uint64_t vx_os_name(uint64_t fd, uint8_t *p, size_t n, int peer) {
    if (fd > INT_MAX || !vx_os_address_size(n) || !vx_os_span(p, n, n)) return -EINVAL;
    struct sockaddr_storage addr;
    socklen_t len = n;
    int result = peer ? getpeername(fd, (struct sockaddr *)&addr, &len)
                      : getsockname(fd, (struct sockaddr *)&addr, &len);
    if (result) return -errno;
    if (len > n || !vx_os_family(&addr, len)) return -EAFNOSUPPORT;
    memcpy(p, &addr, len);
    return 0;
}
uint64_t vx_host_osLocal(uint64_t fd, uint8_t *p, size_t n) { return vx_os_name(fd, p, n, 0); }
uint64_t vx_host_osPeer(uint64_t fd, uint8_t *p, size_t n) { return vx_os_name(fd, p, n, 1); }

uint64_t vx_host_osSocket(uint64_t family, uint64_t kind, uint64_t protocol) {
    if (family != AF_INET && family != AF_INET6) return -EINVAL;
    uint64_t type = kind & ~(uint64_t)(SOCK_CLOEXEC | SOCK_NONBLOCK);
    if (type == SOCK_STREAM) {
        if (protocol && protocol != IPPROTO_TCP) return -EINVAL;
    } else if (type == SOCK_DGRAM) {
        if (protocol && protocol != IPPROTO_UDP) return -EINVAL;
    } else return -EINVAL;
    return vx_os_result(socket(family, kind, protocol));
}

static uint64_t vx_os_pair(uint8_t *p, size_t n, int type) {
    int pair[2];
    if (!vx_os_span(p, n, sizeof pair)) return -EINVAL;
    if (socketpair(AF_UNIX, type | SOCK_NONBLOCK | SOCK_CLOEXEC, 0, pair)) return -errno;
    memcpy(p, pair, sizeof pair);
    return 0;
}
uint64_t vx_host_osSocketPair(uint8_t *p, size_t n) { return vx_os_pair(p, n, SOCK_STREAM); }
uint64_t vx_host_osDatagramPair(uint8_t *p, size_t n) { return vx_os_pair(p, n, SOCK_DGRAM); }

uint64_t vx_host_osShutdown(uint64_t fd, uint64_t how) {
    if (fd > INT_MAX || how > SHUT_RDWR) return -EINVAL;
    return vx_os_result(shutdown(fd, how));
}

uint64_t vx_host_osRecvFrom(uint64_t fd, uint8_t *p, size_t n, uint8_t *peer, size_t size) {
    if (fd > INT_MAX || !vx_os_span(p, n, 0) || !vx_os_address_size(size) ||
        !vx_os_span(peer, size, size)) return -EINVAL;
    struct sockaddr_storage addr;
    socklen_t len = size;
    ssize_t result = recvfrom(fd, p, n, 0, (struct sockaddr *)&addr, &len);
    if (result < 0) return -errno;
    if (len != size || !vx_os_family(&addr, len)) return -EAFNOSUPPORT;
    memcpy(peer, &addr, len);
    return result;
}

uint64_t vx_host_osSendTo(uint64_t fd, const uint8_t *p, size_t n, size_t count,
                          const uint8_t *peer, size_t size) {
    struct sockaddr_storage addr;
    if (fd > INT_MAX || !vx_os_span(p, n, count) || !vx_os_address(&addr, peer, size))
        return -EINVAL;
    return vx_os_result(sendto(fd, p, count, MSG_NOSIGNAL, (struct sockaddr *)&addr, size));
}

uint64_t vx_host_osBind(uint64_t fd, const uint8_t *p, size_t n) {
    struct sockaddr_storage addr;
    if (fd > INT_MAX || !vx_os_address(&addr, p, n)) return -EINVAL;
    return vx_os_result(bind(fd, (struct sockaddr *)&addr, n));
}

uint64_t vx_host_osConnect(uint64_t fd, const uint8_t *p, size_t n) {
    struct sockaddr_storage addr;
    if (fd > INT_MAX || !vx_os_address(&addr, p, n)) return -EINVAL;
    return vx_os_result(connect(fd, (struct sockaddr *)&addr, n));
}

uint64_t vx_host_osListen(uint64_t fd, uint64_t backlog) {
    if (fd > INT_MAX || backlog > INT_MAX) return -EINVAL;
    return vx_os_result(listen(fd, backlog));
}

uint64_t vx_host_osAccept(uint64_t fd, uint64_t flags) {
    if (fd > INT_MAX || flags & ~(uint64_t)(SOCK_CLOEXEC | SOCK_NONBLOCK)) return -EINVAL;
    return vx_os_result(accept4(fd, NULL, NULL, flags));
}

uint64_t vx_host_osSetOption(uint64_t fd, uint64_t level, uint64_t option,
                              const uint8_t *p, size_t n) {
    // Limit this call to plain integer options with no embedded pointers.
    if (fd > INT_MAX || n != sizeof(int) || !vx_os_span(p, n, sizeof(int))) return -EINVAL;
    if ((level == IPPROTO_TCP && option == TCP_NODELAY) ||
        (level == IPPROTO_IPV6 && option == IPV6_V6ONLY) ||
        (level == SOL_SOCKET && option == SO_REUSEADDR))
        return vx_os_result(setsockopt(fd, level, option, p, n));
    return -EINVAL;
}

uint64_t vx_host_osError(uint64_t fd, uint8_t *p, size_t n) {
    int error;
    socklen_t size = sizeof error;
    if (fd > INT_MAX || !vx_os_span(p, n, 8)) return -EINVAL;
    memcpy(p + 4, &size, 4);
    if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &size)) return -errno;
    memcpy(p, &error, 4);
    memcpy(p + 4, &size, 4);
    return 0;
}
