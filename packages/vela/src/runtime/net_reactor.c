#include <stdatomic.h>

// A task has a stable address while its handler schedules or cancels peers.
// Only the descriptor and worker are transferred. Buffers belong to the task.
enum {
    VX_DONE, VX_READABLE, VX_WRITABLE, VX_EXPIRED, VX_FAILED, VX_EXITED, VX_TIMER,
    VX_PARKED, VX_RESUMED, VX_QUEUED, VX_REPLIED,
    VX_TASK_LIMIT = 256,
    VX_TASK_BYTES = 1 << 20,
    VX_REACTOR_BYTES = 16 << 20,
};
typedef struct vx_reactor vx_reactor;
typedef uint64_t (*vx_event_fn)(vx_reactor *, vx_socket *, uint8_t *, uint64_t,
                                uint64_t *, uint64_t, uint64_t, uint64_t);

typedef struct vx_task {
    struct vx_task *prev, *next;
    vx_socket *socket;
    vx_event_fn handler;
    vx_job *job;
    uint64_t key, interest, deadline, capacity;
    bool readable;
    uint64_t state[8];
    uint8_t data[];
} vx_task;

struct vx_reactor {
    vx_task *head, *active;
    uint64_t identity;
    size_t count, bytes;
    unsigned limit, running, queued;
    bool pooled;
#ifdef __APPLE__
    int read_queue;
    uint64_t read_started;
    unsigned read_waits, poll_turns;
#endif
};

static void vx_job_free(vx_reactor *q, vx_task *t);
static void vx_pool_trim(vx_reactor *q, unsigned keep);

// Registrations use reactor-local keys. Drivers may remember this scalar
// across callbacks without keeping an address that an allocator can reuse.
static uint64_t vx_new_reactor_id(void) {
    static _Atomic uint64_t last;
    uint64_t current = atomic_load_explicit(&last, memory_order_relaxed);
    do {
        if (current == UINT64_MAX) abort();
    } while (!atomic_compare_exchange_weak_explicit(
        &last, &current, current + 1, memory_order_relaxed, memory_order_relaxed));
    return current + 1;
}

uint64_t vx_net_reactor_id(const vx_reactor *q) { return q->identity; }

vx_reactor *vx_net_reactor(void) {
    vx_reactor *q = calloc(1, sizeof(*q));
    if (!q) vx_oom();
    q->identity = vx_new_reactor_id();
    q->limit = 4;
#ifdef __APPLE__
    q->read_queue = -1;
#endif
    return q;
}

uint64_t vx_net_pending(const vx_reactor *q) { return q->count; }

static vx_task *vx_find_task(vx_reactor *q, uint64_t key) {
    vx_task *t = q->head;
    for (size_t i = 0; i < q->count; ++i, t = t->next)
        if (t->key == key) return t;
    return NULL;
}

#ifdef __APPLE__
static void vx_close_read_queue(vx_reactor *q) {
    if (q->read_queue >= 0) close(q->read_queue);
    q->read_queue = -1;
}
#endif

static void vx_drop_task(vx_reactor *q, vx_task *t) {
    if (q->head == t) q->head = t->next == t ? NULL : t->next;
    t->prev->next = t->next;
    t->next->prev = t->prev;
    --q->count;
#ifdef __APPLE__
    if (!q->count) {
        vx_close_read_queue(q);
        q->poll_turns = 0;
    }
#endif
    q->bytes -= t->capacity;
    if (t->job) vx_job_free(q, t);
    if (t->socket) vx_net_free(t->socket);
    free(t);
}

void vx_net_reactor_free(vx_reactor *q) {
    while (q->head) vx_drop_task(q, q->head);
    if (q->pooled) vx_pool_trim(q, 0);
    free(q);
}

vx_count vx_net_abort(vx_reactor *q, uint64_t key) {
    vx_task *t = vx_find_task(q, key);
    if (!t) return vx_net_error("unknown task");
    if (q->active == t)
        return vx_net_error(t->job ? "job already completing" : "return net.done() to stop this task");
    vx_drop_task(q, t);
    return vx_count_ok(key);
}

static bool vx_valid_interest(const vx_socket *s, uint64_t interest) {
    if (interest == VX_EXITED) return s->worker > 0;
    if (s->fd < 0) return false;
    if (interest == VX_PARKED) return true;
    if (interest == VX_READABLE) return s->kind != VX_CONNECTING;
    return interest == VX_WRITABLE && s->kind != VX_LISTENER;
}

static vx_count vx_add_task(vx_reactor *q, vx_socket *s, uint64_t key, uint64_t interest,
                            uint64_t deadline, uint64_t capacity, vx_event_fn handler) {
    if (q->count >= VX_TASK_LIMIT) return vx_net_error("task limit");
    if (capacity > VX_TASK_BYTES || capacity > VX_REACTOR_BYTES - q->bytes)
        return vx_net_error("task buffer limit");
    if (vx_find_task(q, key)) return vx_net_error("duplicate task");
#ifdef __APPLE__
    // Keep short reads visible during fair polling turns. If the socket
    // refuses the change, leave the original registration and owner intact.
    if (s && s->read_batch > 1 && !s->scheduled) {
        int one = 1;
        if (setsockopt(s->fd, SOL_SOCKET, SO_RCVLOWAT, &one, sizeof(one)))
            return vx_net_errno();
    }
#endif
    vx_task *t = calloc(1, sizeof(*t) + capacity);
    if (!t) vx_oom();
    t->key = key;
    t->interest = interest;
    t->deadline = deadline;
    t->capacity = capacity;
    t->handler = handler;
    t->socket = vx_net_new();
#ifdef __APPLE__
    t->socket->scheduled = true;
#endif
    // Only consume the source after validating the whole registration.
    // Leave both independent registry links intact for cleanup after fork.
    if (s) {
        t->socket->fd = s->fd;
        t->socket->kind = s->kind;
        t->socket->read_batch = s->read_batch;
        s->read_batch = 0;
        t->socket->worker = s->worker;
        t->socket->peer = s->peer;
        s->fd = -1;
        s->kind = VX_UNUSED;
        s->worker = 0;
        s->peer.ss_family = 0;
    }
    if (!q->head) {
        t->next = t->prev = q->head = t;
    } else {
        t->prev = q->head->prev;
        t->next = q->head;
        t->prev->next = t->next->prev = t;
    }
    ++q->count;
    q->bytes += capacity;
    return vx_count_ok(key);
}

vx_count vx_net_schedule(vx_reactor *q, vx_socket *s, uint64_t key, uint64_t writing,
                         uint64_t deadline, uint64_t capacity, vx_event_fn handler) {
    uint64_t interest = s->fd < 0 && s->worker > 0 ? VX_EXITED :
                        writing ? VX_WRITABLE : VX_READABLE;
    if (!vx_valid_interest(s, interest)) return vx_net_state(s);
    return vx_add_task(q, s, key, interest, deadline, capacity, handler);
}

vx_count vx_net_at(vx_reactor *q, uint64_t key, uint64_t deadline, vx_event_fn handler) {
    return vx_add_task(q, NULL, key, VX_TIMER, deadline, 0, handler);
}

#include "net_jobs.c"

// Each step runs at most one callback. A callback may cancel any other task
// or append new ones. Remember only one read hint per owned stream, never
// a descriptor, list index or task pointer beyond the callback.
static vx_count vx_run_task(vx_reactor *q, vx_task *t, uint64_t event) {
#ifdef __APPLE__
    // Expiration can preempt an armed filter. Discard it before the
    // handler can transfer this socket to a different reactor.
    if (event == VX_EXPIRED) vx_close_read_queue(q);
    if (q->poll_turns) --q->poll_turns;
#endif
    t->readable = false;
    uint64_t key = t->key;
    q->active = t;
    uint64_t next = VX_DONE;
    if (t->job) vx_job_complete(q, t, event);
    else next = t->handler(q, t->socket, t->data, t->capacity, t->state, 8, key, event);
    q->active = NULL;
    q->head = t->next;
    if ((event >= VX_EXPIRED && event <= VX_TIMER) || next == VX_DONE) {
        vx_drop_task(q, t);
    } else if (!vx_valid_interest(t->socket, next)) {
        vx_drop_task(q, t);
        return vx_net_error("invalid task action");
    } else {
        t->interest = next;
    }
    return vx_count_ok(key);
}

// A dispatched process has no channel. Leave its status available for join.
// No SIGCHLD handler or process-global signal mask is required.
static uint64_t vx_worker_event(vx_socket *s) {
    siginfo_t info = {0};
    if (waitid(P_PID, s->worker, &info, WEXITED | WNOHANG | WNOWAIT))
        return errno == EINTR ? 0 : VX_FAILED;
    return info.si_pid ? VX_EXITED : 0;
}

#include "net_readers.c"

vx_count vx_net_step(vx_reactor *q, uint64_t deadline) {
    if (q->active) return vx_net_error("reactor already running");
    if (!q->count) return vx_net_error("empty reactor");
    struct pollfd fds[VX_TASK_LIMIT];
    for (;;) {
        if (q->queued) vx_start_jobs(q);
        uint64_t now = vx_net_now(), wake = deadline;
        vx_task *t = q->head;
        if (t->readable && t->interest == VX_READABLE) {
            // The head owns this stream exclusively. Recheck deadlines and
            // consume its readiness once, even if the callback reads nothing.
            return vx_run_task(q, t, now >= t->deadline ? VX_EXPIRED : VX_READABLE);
        }
        for (size_t i = 0; i < q->count; ++i, t = t->next) {
            if (t->deadline < wake) wake = t->deadline;
            if (t->interest == VX_FAILED || t->interest == VX_RESUMED) wake = now;
            int fd = t->socket->fd;
            if (t->interest == VX_PARKED || t->interest == VX_RESUMED) fd = -1;
            if (t->interest == VX_EXITED) {
                // waitid is not pollable. Bound the exit-check interval while
                // still waking immediately for I/O and shorter deadlines.
                fd = -1;
                if (wake > now + 1) wake = now + 1;
            }
            short events = t->interest == VX_WRITABLE ? POLLOUT : POLLIN;
            fds[i] = (struct pollfd){fd, events, 0};
        }
        int ready = vx_wait_readers(q, fds, now, wake);
        if (ready < 0 && errno == EINTR) continue;
        if (ready < 0) return vx_net_errno();
        // Keep timers and ready descriptors in the same round-robin order,
        // even if a callback continually schedules more immediate timers.
        now = vx_net_now();
        t = q->head;
        for (size_t i = 0; i < q->count; ++i, t = t->next) {
            if (now >= t->deadline)
                return vx_run_task(q, t, t->interest == VX_TIMER ? VX_TIMER : VX_EXPIRED);
            if (t->interest == VX_EXITED) {
                uint64_t event = vx_worker_event(t->socket);
                if (event) return vx_run_task(q, t, event);
                continue;
            }
            if (t->interest == VX_FAILED || t->interest == VX_RESUMED)
                return vx_run_task(q, t, t->interest);
            if (!fds[i].revents) continue;
            if ((fds[i].revents & POLLNVAL) || vx_net_finish_connect(t->socket))
                return vx_run_task(q, t, VX_FAILED);
            // Fragmented job replies are internal progress, never a partial
            // callback. Other ready tasks remain eligible during this step.
            if (t->job) {
                if (t->interest == VX_WRITABLE) {
                    vx_pool_write(t);
                    if (t->interest == VX_FAILED) return vx_run_task(q, t, VX_FAILED);
                    continue;
                }
                if (!vx_job_ready(t)) continue;
                if (q->pooled) return vx_run_task(q, t, VX_REPLIED);
                // Let a successful provider finish and reap normally, even
                // when the response arrives just before the process exits.
                uint64_t event = vx_worker_event(t->socket);
                if (event) return vx_run_task(q, t, event);
                t->interest = VX_EXITED;
                continue;
            }
            // Cache only the immediately following run of ready streams.
            // Every task owns its hint, so aborting a task discards its hint.
            vx_task *next = t->next;
            for (size_t j = i + 1; j < q->count; ++j, next = next->next) {
                if (!(fds[j].revents & POLLIN) || (fds[j].revents & POLLNVAL)
                    || next->interest != VX_READABLE || next->job
                    || next->socket->kind != VX_STREAM) break;
                next->readable = true;
            }
            // HUP and ERR can still leave bytes to drain.
            return vx_run_task(q, t, t->interest);
        }
        if (now >= deadline) return vx_net_error("timeout");
    }
}
