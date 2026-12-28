#ifdef __APPLE__
// Only batches of TCP readers use a dedicated read filter. Re-register
// every descriptor with its current position after each callback. An
// index from a previous wait must never select a newly scheduled task.
static int vx_reader_events(vx_reactor *q, struct pollfd *fds, uint64_t now, uint64_t wake) {
    struct kevent events[VX_TASK_LIMIT];
    vx_task *t = q->head;
    for (size_t i = 0; i < q->count; ++i, t = t->next) {
        vx_socket *s = t->socket;
        if (t->interest != VX_READABLE || t->job || s->kind != VX_STREAM ||
            !s->read_batch) return 0;
        uint32_t low = s->read_batch > 65536 ? 65536 : s->read_batch;
        EV_SET(&events[i], s->fd, EVFILT_READ, EV_ADD | EV_ONESHOT,
               NOTE_LOWAT, low, (void *)(uintptr_t)i);
    }
    if (q->read_queue < 0) {
        q->read_queue = kqueue();
        if (q->read_queue < 0) return 0;
        q->read_started = now;
        q->read_waits = 0;
    }
    ++q->read_waits;
    // Relax the threshold after 1 ms so a slow sender cannot stall
    // the whole reactor on a partial batch. An immediate step never sleeps.
    struct timespec limit = {0, wake > now ? 1000000L : 0};
    int n = kevent(q->read_queue, events, q->count, events, q->count, &limit);
    if (n <= 0) return n < 0 && errno == EINTR ? -1 : 0;
    for (int j = 0; j < n; ++j) {
        size_t i = (uintptr_t)events[j].udata;
        if ((events[j].flags & EV_ERROR) || i >= q->count ||
            events[j].ident != (uintptr_t)fds[i].fd) return 0;
        // EOF and socket errors can still have outstanding bytes to drain.
        fds[i].revents = POLLIN;
    }
    return n;
}
#endif

static int vx_wait_readers(vx_reactor *q, struct pollfd *fds, uint64_t now, uint64_t wake) {
#ifdef __APPLE__
    // A busy reader can keep kevent returning before its timeout,
    // indefinitely hiding a short batch on another open connection.
    // Once per millisecond or after a short burst, poll for a complete
    // rotation, including readers separated by idle registrations.
    if (q->read_queue >= 0 && (now != q->read_started || q->read_waits >= 16))
        q->poll_turns = (unsigned)q->count;
    int n = q->poll_turns ? 0 : vx_reader_events(q, fds, now, wake);
    if (n > 0) return n;
    if (q->read_queue >= 0) {
        // Discard registrations on interruption, partial setup, expiry
        // or a switch to polling. Never extend the original deadline.
        vx_close_read_queue(q);
        if (n < 0) { errno = EINTR; return -1; }
        now = vx_net_now();
    }
#endif
    uint64_t ms = wake > now ? wake - now : 0;
    return poll(fds, q->count, ms > INT_MAX ? INT_MAX : (int)ms);
}
