static int vx_net_finish_connect(vx_socket *s) {
    if (s->kind != VX_CONNECTING) return 0;
    int error = 0;
    socklen_t len = sizeof(error);
    if (getsockopt(s->fd, SOL_SOCKET, SO_ERROR, &error, &len)) error = errno;
    if (error) vx_net_close(s);
    else s->kind = VX_STREAM;
    return error;
}

// All native I/O methods are nonblocking. Only an explicit readiness wait
// may sleep. Durations use one absolute deadline even after an interruption.
vx_count vx_net_wait(vx_socket *s, uint64_t writing, uint64_t deadline) {
    if (s->fd < 0) return vx_net_state(s);
    if (s->kind == VX_CONNECTING && !writing) return vx_net_error("wait for writable to connect");
    struct pollfd p = {s->fd, writing ? POLLOUT : POLLIN, 0};
    for (;;) {
        uint64_t now = vx_net_now();
        uint64_t ms = deadline > now ? deadline - now : 0;
        int n = poll(&p, 1, ms > INT_MAX ? INT_MAX : (int)ms);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) return vx_net_errno();
        if (!n && ms > INT_MAX) continue;
        if (!n) return vx_net_error("timeout");
        if (p.revents & POLLNVAL) return vx_net_error("invalid socket");
        int error = vx_net_finish_connect(s);
        if (error) return vx_net_error(strerror(error));
        // POLLHUP and POLLERR also wake the caller. A subsequent read can
        // still drain outstanding bytes before observing EOF.
        return vx_count_ok(1);
    }
}

// A bulk receiver can trade readiness latency for fewer wakeups. A small
// final frame still becomes readable on EOF. This never changes the range
// passed to read or the nonblocking state of the descriptor.
vx_count vx_net_read_batch(vx_socket *s, uint64_t bytes) {
    if ((s->kind != VX_CONNECTING && s->kind != VX_STREAM) ||
        (s->peer.ss_family != AF_INET && s->peer.ss_family != AF_INET6))
        return vx_net_state(s);
    if (!bytes || bytes > 65536) return vx_net_error("expected 1..65536 bytes");
    int low = (int)bytes;
    // Leave room for several batches so the sender can keep making progress.
    int buffer = low < 16384 ? 65536 : 4 * low;
    if (setsockopt(s->fd, SOL_SOCKET, SO_RCVBUF, &buffer, sizeof(buffer)) ||
        setsockopt(s->fd, SOL_SOCKET, SO_RCVLOWAT, &low, sizeof(low)))
        return vx_net_errno();
    return vx_count_ok(bytes);
}

static bool vx_net_range(size_t n, uint64_t start, uint64_t count) {
    return start <= n && count <= n - start && count <= SSIZE_MAX;
}
vx_count vx_net_read(vx_socket *s, uint8_t *dst, size_t n, uint64_t start, uint64_t count) {
    if (!vx_net_range(n, start, count)) return vx_net_error("invalid byte range");
    if (!count && s->kind != VX_UDP) return vx_net_error("stream read needs space");
    ssize_t got;
    if (s->kind == VX_UDP) {
        struct sockaddr_storage addr = {0};
        struct iovec vec = {dst + start, count};
        struct msghdr msg = {0};
        msg.msg_name = &addr;
        msg.msg_namelen = sizeof(addr);
        msg.msg_iov = &vec;
        msg.msg_iovlen = 1;
        got = recvmsg(s->fd, &msg, 0);
        if (got < 0) return vx_net_errno();
        s->peer = addr;
        if (msg.msg_flags & MSG_TRUNC) return vx_net_error("datagram truncated");
    } else {
        if (s->kind != VX_STREAM) return vx_net_state(s);
        got = read(s->fd, dst + start, count);
        if (got < 0) return vx_net_errno();
    }
    return vx_count_ok(got);
}

vx_count vx_net_write(vx_socket *s, const uint8_t *src, size_t n, uint64_t start, uint64_t count) {
    if (s->kind != VX_STREAM) return vx_net_state(s);
    if (!vx_net_range(n, start, count)) return vx_net_error("invalid byte range");
#ifdef __linux__
    ssize_t sent = send(s->fd, src + start, count, MSG_NOSIGNAL);
#else
    ssize_t sent = send(s->fd, src + start, count, 0);
#endif
    return sent < 0 ? vx_net_errno() : vx_count_ok(sent);
}
vx_count vx_net_send_to(vx_socket *s, const uint8_t *src, size_t n, uint64_t start,
                        uint64_t count, const char *host, uint64_t port) {
    if (s->kind != VX_UDP) return vx_net_state(s);
    if (!vx_net_range(n, start, count)) return vx_net_error("invalid byte range");
    struct sockaddr_storage a;
    if (!vx_net_addr(&a, host, port)) return vx_net_error("invalid destination");
    ssize_t sent = sendto(s->fd, src + start, count, 0, (struct sockaddr *)&a, vx_net_addr_len(&a));
    return sent < 0 ? vx_net_errno() : vx_count_ok(sent);
}
