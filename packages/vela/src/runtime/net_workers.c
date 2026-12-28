// Bounded process workers for single-threaded native programs. Only bytes
// cross the channel. The worker has no access to the caller's live heap.
typedef void (*vx_net_handler)(vx_socket *);
enum { VX_WORKER_LIMIT = 16 };
typedef struct vx_job vx_job;
static void vx_job_child(vx_socket *s, vx_job *job);
static bool vx_worker_room(void);

uint64_t vx_net_worker_id(void) { return vx_in_worker ? (uint64_t)getpid() : 0; }

static void vx_net_reap_remaining(void) {
    for (vx_socket *s = vx_open_sockets; s; s = s->next)
        if (s->worker > 0) vx_net_stop(s);
}

static vx_count vx_net_start(vx_socket *s, vx_net_handler handler, bool transfer, vx_job *job) {
    static bool registered;
    if (s->worker || s->cancelled || (transfer ? s->kind != VX_STREAM : s->fd >= 0))
        return vx_net_state(s);
    if (vx_in_worker) return vx_net_error("nested worker");
    if (!vx_worker_room()) return vx_net_error("worker limit");
    if (!registered) {
        if (atexit(vx_net_reap_remaining)) return vx_net_error("worker cleanup unavailable");
        registered = true;
    }
    int pair[2] = {-1, -1};
    if (!transfer) {
        if (socketpair(AF_UNIX, SOCK_STREAM, 0, pair) < 0) return vx_net_errno();
        if (!vx_net_config(pair[0]) || !vx_net_config(pair[1])) goto fail;
    }
    // Never let buffered parent output reach the child a second time.
    fflush(NULL);
    pid_t pid = fork();
    if (pid < 0) goto fail;
    if (pid == 0) {
        vx_in_worker = true;
        // A sibling's copy of a channel would keep EOF from its owner.
        for (vx_socket *other = vx_open_sockets; other; other = other->next) {
            other->worker = 0;
            if (other != s && other->fd >= 0) close(other->fd);
        }
        vx_open_sockets = s;
        s->prev = s->next = NULL;
        if (!transfer) {
            close(pair[0]);
            s->fd = pair[1];
            s->kind = VX_STREAM;
        }
        if (job) vx_job_child(s, job);
        else handler(s);
        vx_net_close(s);
        fflush(NULL);
        _exit(0);
    }
    if (transfer) vx_net_close(s);
    else {
        close(pair[1]);
        s->fd = pair[0];
        s->kind = VX_STREAM;
    }
    s->worker = pid;
    ++vx_workers;
    return vx_count_ok(1);
fail: {
    vx_count error = vx_net_errno();
    if (pair[0] >= 0) close(pair[0]);
    if (pair[1] >= 0) close(pair[1]);
    return error;
}
}

vx_count vx_net_spawn(vx_socket *s, vx_net_handler handler) {
    return vx_net_start(s, handler, false, NULL);
}
vx_count vx_net_dispatch(vx_socket *s, vx_net_handler handler) {
    return vx_net_start(s, handler, true, NULL);
}

vx_count vx_net_join(vx_socket *s, uint64_t deadline) {
    if (s->worker <= 0) return vx_net_state(s);
    for (;;) {
        int status;
        pid_t rc = waitpid(s->worker, &status, WNOHANG);
        if (rc > 0) {
            s->worker = 0;
            --vx_workers;
            // Keep the channel open so its final bytes can still be read.
            if (WIFEXITED(status)) return vx_count_ok(WEXITSTATUS(status));
            return vx_net_error("worker terminated by signal");
        }
        if (rc < 0 && errno != EINTR) return vx_net_errno();
        if (vx_net_now() >= deadline) return vx_net_error("timeout");
        usleep(1000);
    }
}
