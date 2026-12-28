// Named blocking providers run in an isolated child. The parent owns a
// retained request until cleanup. The child sends only a framed text result.
enum { VX_JOB_BYTES = 65536, VX_JOB_HEADER = sizeof(uint64_t) };
typedef vx_result (*vx_job_fn)(const char *);
typedef void (*vx_complete_fn)(vx_reactor *, uint64_t, const char *, const char *);

struct vx_job {
    vx_job_fn run;
    vx_complete_fn complete;
    const char *input, *startup_error;
    size_t used;
};

uint64_t vx_net_running(const vx_reactor *q) { return q->running; }

vx_count vx_net_limit(vx_reactor *q, uint64_t count) {
    if (!count || count > VX_WORKER_LIMIT) return vx_net_error("expected 1..16 jobs");
    if (count < q->running) return vx_net_error("jobs already running");
    q->limit = count;
    return vx_count_ok(count);
}

vx_count vx_net_submit(vx_reactor *q, uint64_t key, const char *payload, uint64_t deadline,
                       vx_job_fn run, vx_complete_fn complete) {
    if (vx_in_worker) return vx_net_error("nested worker");
    size_t n = vx_len(payload);
    if (n > VX_JOB_BYTES) return vx_net_error("job input exceeds 65536 bytes");
    size_t packet = VX_JOB_BYTES + VX_JOB_HEADER;
    if (n + packet > VX_REACTOR_BYTES - q->bytes) return vx_net_error("task buffer limit");
    vx_count result = vx_add_task(q, NULL, key, VX_QUEUED, deadline, packet, NULL);
    if (vx_len(result.error)) return result;
    vx_job *job = calloc(1, sizeof(*job));
    if (!job) vx_oom();
    vx_retain(payload);
    job->input = payload;
    job->run = run;
    job->complete = complete;
    q->head->prev->job = job;
    q->bytes += n;
    ++q->queued;
    return result;
}

static void vx_job_stop(vx_reactor *q, vx_task *t) {
    if (t->socket->worker > 0) {
        --q->running;
        vx_net_close(t->socket);
    }
}

static void vx_job_free(vx_reactor *q, vx_task *t) {
    vx_job_stop(q, t);
    if (t->interest == VX_QUEUED) --q->queued;
    q->bytes -= vx_len(t->job->input);
    vx_release(t->job->input);
    if (t->job->startup_error) vx_release(t->job->startup_error);
    free(t->job);
}

static void vx_start_jobs(vx_reactor *q) {
    vx_task *t = q->head;
    for (size_t i = 0; i < q->count && q->running < q->limit; ++i, t = t->next) {
        if (t->interest != VX_QUEUED || t->deadline <= vx_net_now()) continue;
        if (vx_workers >= VX_WORKER_LIMIT) break;
        --q->queued;
        vx_count result = vx_net_start(t->socket, NULL, false, t->job);
        if (vx_len(result.error)) {
            t->job->startup_error = result.error;
            t->interest = VX_FAILED;
        } else {
            ++q->running;
            t->interest = VX_READABLE;
        }
    }
}

// Both endpoints are private to the forked process pair. The low bit of
// the size header distinguishes a failure from a successful empty string.
static bool vx_job_send(vx_socket *s, const void *bytes, size_t n) {
    const uint8_t *p = bytes;
    while (n) {
#ifdef __linux__
        ssize_t sent = send(s->fd, p, n, MSG_NOSIGNAL);
#else
        ssize_t sent = send(s->fd, p, n, 0);
#endif
        if (sent < 0 && errno == EINTR) continue;
        if (sent < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
            struct pollfd fd = {s->fd, POLLOUT, 0};
            int ready = poll(&fd, 1, -1);
            if (ready > 0 || (ready < 0 && errno == EINTR)) continue;
        }
        if (sent <= 0) return false;
        p += sent;
        n -= sent;
    }
    return true;
}

static void vx_job_child(vx_socket *s, vx_job *job) {
    vx_result result = job->run(job->input);
    fflush(NULL);
    bool failed = vx_len(result.error) != 0;
    const char *text = failed ? result.error : result.value;
    size_t n = vx_len(text);
    if (n > VX_JOB_BYTES) {
        failed = true;
        text = "job output exceeds 65536 bytes";
        n = strlen(text);
    }
    uint64_t header = (n << 1) | failed;
    if (vx_job_send(s, &header, sizeof(header))) vx_job_send(s, text, n);
    vx_release(result.value);
    vx_release(result.error);
}

static uint64_t vx_job_header(vx_task *t) {
    uint64_t header;
    memcpy(&header, t->data, sizeof(header));
    return header;
}

static bool vx_job_ready(vx_task *t) {
    vx_job *j = t->job;
    while (j->used < t->capacity) {
        ssize_t n = recv(t->socket->fd, t->data + j->used, t->capacity - j->used, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) return false;
        if (n <= 0) break;
        j->used += n;
        if (j->used >= VX_JOB_HEADER && (vx_job_header(t) >> 1) <= j->used - VX_JOB_HEADER)
            break;
    }
    return true;
}

static vx_result vx_job_reply(vx_task *t, uint64_t event) {
    if (event == VX_EXPIRED) return vx_error("timeout");
    if (t->job->startup_error) return vx_error(t->job->startup_error);
    if (event != VX_EXITED || t->job->used < VX_JOB_HEADER)
        return vx_error("worker ended without a reply");
    uint64_t header = vx_job_header(t);
    size_t n = t->job->used - VX_JOB_HEADER;
    if ((header >> 1) != n) return vx_error("incomplete worker reply");
    vx_result result = vx_ok((const char *)t->data + VX_JOB_HEADER, n);
    if ((header & 1) && !vx_len(result.error))
        return (vx_result){ VX_EMPTY, result.value };
    return result;
}

static void vx_job_complete(vx_reactor *q, vx_task *t, uint64_t event) {
    vx_result reply = vx_job_reply(t, event);
    vx_job_stop(q, t);
    t->job->complete(q, t->key, reply.value, reply.error);
    vx_release(reply.value);
    vx_release(reply.error);
}

// A parked socket keeps its own deadline. This copies only the response
// bytes. No pointer to a job result or callback-local string is retained.
vx_count vx_net_resume(vx_reactor *q, uint64_t key, const char *payload) {
    vx_task *t = vx_find_task(q, key);
    if (!t) return vx_net_error("unknown task");
    if (t->interest != VX_PARKED || q->active == t) return vx_net_error("task is not parked");
    if (t->deadline <= vx_net_now()) return vx_net_error("timeout");
    size_t n = vx_len(payload);
    if (n > t->capacity) return vx_net_error("reply exceeds task capacity");
    memcpy(t->data, payload, n);
    t->state[7] = n;
    t->interest = VX_RESUMED;
    return vx_count_ok(key);
}
