// Idle workers are owned by one reactor and one provider. A busy channel
// lives on its task instead, so abort and timeout use normal task cleanup.
typedef struct {
    vx_reactor *owner;
    vx_job_fn run;
    vx_socket *socket;
} vx_idle;

static _Thread_local vx_idle vx_idle_workers[VX_WORKER_LIMIT];

static void vx_pool_drop(vx_idle *slot) {
    vx_net_free(slot->socket);
    *slot = (vx_idle){0};
}

static void vx_pool_trim(vx_reactor *q, unsigned keep) {
    for (size_t i = 0; i < VX_WORKER_LIMIT; ++i) {
        vx_idle *slot = &vx_idle_workers[i];
        if (slot->owner != q) continue;
        if (keep) --keep;
        else vx_pool_drop(slot);
    }
}

// Idle capacity never prevents another reactor, spawn or dispatch from
// claiming one of the parent's 16 slots. Active workers are never evicted.
static bool vx_worker_room(void) {
    if (vx_workers < VX_WORKER_LIMIT) return true;
    for (size_t i = 0; i < VX_WORKER_LIMIT; ++i) {
        if (vx_idle_workers[i].owner) {
            vx_pool_drop(&vx_idle_workers[i]);
            return true;
        }
    }
    return false;
}

static void vx_pool_put(vx_reactor *q, vx_task *t) {
    for (size_t i = 0; i < VX_WORKER_LIMIT; ++i) {
        vx_idle *slot = &vx_idle_workers[i];
        if (slot->owner) continue;
        *slot = (vx_idle){q, t->job->run, t->socket};
        t->socket = NULL;
        --q->running;
        return;
    }
    // Normal task cleanup still owns the worker if no slot was free.
}

// Send the next request using the reply buffer as temporary storage.
// Partial sends resume on POLLOUT. Only the child may perform blocking I/O.
static void vx_pool_write(vx_task *t) {
    vx_job *job = t->job;
    size_t size = VX_JOB_HEADER + vx_len(job->input);
    while (job->used < size) {
        ssize_t sent = vx_job_write(t->socket, t->data + job->used, size - job->used);
        if (sent < 0 && errno == EINTR) continue;
        if (sent < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) return;
        if (sent <= 0) {
            t->interest = VX_FAILED;
            return;
        }
        job->used += sent;
    }
    job->used = 0;
    t->interest = VX_READABLE;
}

static bool vx_pool_take(vx_reactor *q, vx_task *t) {
    for (size_t i = 0; i < VX_WORKER_LIMIT; ++i) {
        vx_idle *slot = &vx_idle_workers[i];
        if (slot->owner != q || slot->run != t->job->run) continue;
        // EOF, extra data or a channel error disqualifies an idle worker.
        char check;
        ssize_t got;
        do got = recv(slot->socket->fd, &check, 1, MSG_PEEK); while (got < 0 && errno == EINTR);
        if (got >= 0 || (errno != EAGAIN && errno != EWOULDBLOCK)) {
            vx_pool_drop(slot);
            continue;
        }
        vx_net_free(t->socket);
        t->socket = slot->socket;
        *slot = (vx_idle){0};
        uint64_t n = vx_len(t->job->input);
        memcpy(t->data, &n, VX_JOB_HEADER);
        memcpy(t->data + VX_JOB_HEADER, t->job->input, n);
        t->interest = VX_WRITABLE;
        vx_pool_write(t);
        return true;
    }
    // The remaining idle workers belong to other providers. Make space
    // under this reactor's limit before starting a fresh process.
    vx_pool_trim(q, q->limit - q->running - 1);
    return false;
}

static bool vx_pool_read(int fd, void *bytes, size_t n) {
    uint8_t *p = bytes;
    while (n) {
        ssize_t got = recv(fd, p, n, 0);
        if (got < 0 && errno == EINTR) continue;
        if (got <= 0) return false;
        p += got;
        n -= got;
    }
    return true;
}

static void vx_pool_serve(vx_socket *s, vx_job_fn run, bool typed) {
    // The parent's endpoint remains nonblocking. Nothing else in the
    // worker borrows this private channel.
    int flags = fcntl(s->fd, F_GETFL);
    if (flags < 0 || fcntl(s->fd, F_SETFL, flags & ~O_NONBLOCK) < 0) return;
    uint64_t n;
    while (vx_pool_read(s->fd, &n, sizeof(n)) && n <= VX_JOB_BYTES) {
        char *input = vx_alloc(n);
        bool sent = vx_pool_read(s->fd, input, n) && vx_job_run(s, run, typed, input);
        vx_release(input);
        if (!sent) return;
    }
}
