// Compare the JSON kernels with the portable Vela bodies. differential.py
// builds this host with two objects made from the same Vela program: k_ has
// the native kernels attached, v_ has none. Every case runs in both, with
// text and buffers against PROT_NONE pages, and a third implementation in
// this file, written from RFC 8259 alone, checks the results that matter.
//
// Modes: fuzz SEED FIRST COUNT [NAME], sweep [NAME], call, eval, dump.
#include <dlfcn.h>
#include <errno.h>
#include <inttypes.h>
#include <setjmp.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/time.h>
#include <sys/uio.h>
#include <sys/wait.h>
#include <unistd.h>

typedef uint64_t u64;
typedef uint32_t u32;
typedef uint8_t u8;
typedef uint16_t u16;
typedef struct { const char *name, *layout; int results, hooked; } Entry;
#include "table.h" // ENTRIES, generated from the table in differential.py

// u64 call(const void *fn, const u64 args[8], u64 result[2])
// Returns one bit for every callee-saved register that changed.
u64 k_call(const void *, const u64 *, u64 *);
u64 v_call(const void *, const u64 *, u64 *);
extern const void *const k_table[], *const v_table[];
static const Entry entries[] = { ENTRIES };
enum { COUNT = sizeof entries / sizeof *entries, TEXT = 1 << 17, WORDS = 1 << 13, ARGS = 8 };

// ---- Random numbers. One stream per document, so a seed replays it.
static u64 state;
static u64 mix(u64 z) {
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9;
    z = (z ^ (z >> 27)) * 0x94d049bb133111eb;
    return z ^ (z >> 31);
}
static u64 rnd(void) { return mix(state += 0x9e3779b97f4a7c15); }
static u64 below(u64 n) { return n ? (u64)(((unsigned __int128)rnd() * n) >> 64) : 0; }
static int chance(unsigned percent) { return below(100) < percent; }
// Values that break unchecked arithmetic on an object of n elements.
static u64 hostile(u64 n) {
    switch (below(14)) {
    case 0: return 0;
    case 1: return 1;
    case 2: return n - 1;
    case 3: return n;
    case 4: return n + 1;
    case 5: return 1ull << 32;
    case 6: return 1ull << 63;
    case 7: return ~0ull;
    case 8: return (1ull << 32) + below(n + 2);
    case 9: return 0 - below(n + 20);
    case 10: return (1ull << 63) + below(n + 2);
    case 11: return n + below(40);
    case 12: return (0 - below(40)) >> below(8);
    default: return rnd() >> below(64);
    }
}
static u64 word(void) {
    switch (below(6)) {
    case 0: return 0;
    case 1: return ~0ull;
    case 2: return 1ull << below(64);
    case 3: return below(300);
    default: return rnd();
    }
}

// ---- Guarded memory. Both neighbours of a region are inaccessible, for far
// enough that a 32-bit offset into it cannot reach anything else.
typedef struct { u8 *base, *end; } Region;
static Region region(size_t size) {
    size_t page = (size_t)sysconf(_SC_PAGESIZE), guard = (size_t)1 << 34;
    size = (size + page - 1) / page * page;
    u8 *p = mmap(NULL, size + 2 * guard, PROT_NONE, MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, -1, 0);
    if (p == MAP_FAILED || mprotect(p + guard, size, PROT_READ | PROT_WRITE)) {
        perror("mmap");
        exit(3);
    }
    return (Region){p + guard, p + guard + size};
}
// AT_ADDRESS takes the last 16 bits of the address from the top of salt, for
// code that would read a pointer as text.
enum { AT_END, AT_START, INSIDE, AT_ADDRESS };
// One Vela value: a length word followed by its payload. Up to 256 bytes on
// either side hold text that would extend most tokens, so an overread that
// stays in the page still changes the answer, and a stray write shows.
typedef struct { u8 *p; size_t bytes, before, after, head; const u8 *tail; } Placed;
static u8 tails[8][256];
static void make_tails(void) {
    static const char *const unit[8] = {"0", "9", " ", "a", "\"", "\\", "", ",]}"};
    for (int i = 0; i < 8; i++) for (int j = 0; j < 256; j++) tails[i][j] = (u8)(i == 6 ? 0 : unit[i][(size_t)j % strlen(unit[i])]);
}
// With head 0 nothing but the payload belongs to the value, as in a view.
static Placed place_behind(size_t head, Region r, size_t bytes, u64 length, int mode, u64 salt) {
    Placed v = {.bytes = bytes, .head = head, .tail = tails[salt % 8]};
    v.p = mode == AT_END ? r.end - bytes : mode == AT_START ? r.base + head : r.base + 4096 + salt / 8 % 64;
    if (mode == AT_ADDRESS) v.p = r.base + 4096 + (u16)((salt >> 48) - (u64)r.base - 4096);
    v.after = (size_t)(r.end - v.p) - bytes;
    v.before = (size_t)(v.p - r.base) - head;
    if (v.after > 256) v.after = 256;
    if (v.before > 256) v.before = 256;
    memcpy(v.p + bytes, v.tail, v.after);
    memcpy(v.p - head - v.before, v.tail, v.before);
    memcpy(v.p - head, &length, head);
    return v;
}
static Placed place(Region r, size_t bytes, u64 length, int mode, u64 salt) { return place_behind(8, r, bytes, length, mode, salt); }
static int spilled(const Placed *v) {
    return memcmp(v->p + v->bytes, v->tail, v->after) || memcmp(v->p - v->head - v->before, v->tail, v->before);
}

// ---- Calls. A fault, trap, failure or endless loop becomes an outcome.
// STOPPED is fail(), TRAPPED is a bounds check or another runtime trap.
enum { RETURNED, FAULT, STOPPED, TRAPPED, HUNG };
static sigjmp_buf escape;
static volatile sig_atomic_t armed;
static volatile u64 ticks;
static u64 lastTick;
typedef struct { siginfo_t info; u64 pc, lr, sp; } Fault;
static Fault faults[2]; // the last two, for the body and the kernel
static unsigned faultCount;
static void on_fault(int sig, siginfo_t *info, void *context) {
    if (!armed) { signal(sig, SIG_DFL); raise(sig); return; }
    const ucontext_t *at = context;
    faults[faultCount++ % 2] = (Fault){*info, at->uc_mcontext->__ss.__pc, at->uc_mcontext->__ss.__lr, at->uc_mcontext->__ss.__sp};
    siglongjmp(escape, FAULT);
}
// A call is stuck if it spans two ticks of 0.4 s of CPU time. PROBE_TICK sets
// a real-time interval in microseconds instead, for finding code that a signal
// can disturb. Then a call is stuck after 20 s.
static int tickEvery;
static unsigned long tickSame, tickCount;
static pid_t parent; // PROBE_PARENT: end when this process has ended
static void on_tick(int sig) {
    (void)sig;
    if (parent && getppid() != parent) kill(getpid(), SIGKILL);
    tickCount++;
    tickSame = ticks == lastTick ? tickSame + 1 : 0;
    if (armed && tickSame >= (tickEvery ? 20000000ul / (unsigned long)tickEvery : 1)) siglongjmp(escape, HUNG);
    lastTick = ticks;
}
// The Vela runtime reports a failure with write and leaves through _exit.
// Both resolve here, for its two copies only.
void _exit(int status) {
    if (armed) siglongjmp(escape, status == 70 ? TRAPPED : STOPPED);
    signal(SIGABRT, SIG_DFL);
    fprintf(stderr, "unexpected exit %d\n", status);
    kill(getpid(), SIGKILL);
    for (;;) {}
}
ssize_t write(int fd, const void *data, size_t n) {
    struct iovec part = {(void *)data, n};
    if (armed) return (ssize_t)n;
    return writev(fd, &part, 1);
}
static void handlers(void) {
    struct sigaction fault = {.sa_sigaction = on_fault, .sa_flags = SA_SIGINFO | SA_NODEFER};
    int list[] = {SIGSEGV, SIGBUS, SIGILL, SIGTRAP};
    for (int i = 0; i < 4; i++) sigaction(list[i], &fault, NULL);
    struct sigaction tick = {.sa_handler = on_tick, .sa_flags = SA_NODEFER | SA_RESTART};
    sigaction(SIGVTALRM, &tick, NULL);
    sigaction(SIGALRM, &tick, NULL);
    const char *set = getenv("PROBE_TICK");
    tickEvery = set ? atoi(set) : 0;
    if (tickEvery < 1 || tickEvery > 400000) tickEvery = 0;
    int microseconds = tickEvery ? tickEvery : 400000;
    struct itimerval every = {{0, microseconds}, {0, microseconds}};
    setitimer(tickEvery ? ITIMER_REAL : ITIMER_VIRTUAL, &every, NULL);
}
typedef struct { int outcome; u64 result[2], clobbered; const Fault *fault; } Answer;
typedef u64 (*Caller)(const void *, const u64 *, u64 *);
// Fill the stack that the next call will use. A read of a word it never wrote
// then gives the same answer every time, and not what an earlier call left.
static u64 stackFill;
static __attribute__((noinline)) void fill_stack(void) {
    volatile u64 below_[4096];
    for (int i = 0; i < 4096; i++) below_[i] = stackFill;
}
// A kernel may get a stack of its own with 64 KB. Whatever it reads far below
// its frame then lies in the guard and not in the stack of this program.
static Region ownStack;
static int onOwnStack;
u64 call_on(const void *fn, const u64 *args, u64 *result, Caller call, void *top);
__asm__(".text\n"
        ".p2align 2\n"
        ".globl _call_on\n"
        "_call_on:\n"
        "    stp x29, x30, [sp, #-16]!\n"
        "    mov x29, sp\n"
        "    mov sp, x4\n"
        "    blr x3\n"
        "    mov sp, x29\n"
        "    ldp x29, x30, [sp], #16\n"
        "    ret\n");
static Answer run(Caller call, const void *fn, const u64 *args, int results, int shim) {
    Answer a = {0};
    const int apart = onOwnStack && call == k_call;
    fill_stack();
    if (apart) for (u64 *w = (u64 *)(void *)ownStack.base; w < (u64 *)(void *)ownStack.end; w++) *w = stackFill;
    ticks++;
    int how = sigsetjmp(escape, 0);
    if (!how) {
        armed = 1;
        a.clobbered = apart ? call_on(fn, args, a.result, call, ownStack.end) : call(fn, args, a.result);
    }
    armed = 0;
    // The program wrappers report a rejected document by failing.
    a.outcome = how == STOPPED && shim ? RETURNED : how;
    if (how) a.result[0] = a.result[1] = a.clobbered = 0;
    if (how == FAULT) a.fault = &faults[(faultCount - 1) % 2];
    if (results < 2) a.result[1] = 0;
    return a;
}

// ---- An independent reader. It follows the grammar of RFC 8259 with the
// limits of this module and shares no code or approach with the kernels.
static int is_space(int c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r'; }
static int is_digit(int c) { return c >= '0' && c <= '9'; }
static const u64 FNV = 14695981039346656037ull, PRIME = 1099511628211ull;
static int hex4(const u8 *s, size_t n, size_t i, unsigned *out) {
    unsigned v = 0;
    for (size_t j = i; j < i + 4; j++) {
        static const char set[] = "0123456789abcdefABCDEF";
        if (j >= n || !s[j]) return 0;
        const char *at = strchr(set, s[j]);
        if (!at) return 0;
        unsigned d = (unsigned)(at - set);
        v = v << 4 | (d > 15 ? d - 6 : d);
    }
    *out = v;
    return 1;
}
typedef struct { u64 end, size, hash, escapes; } Str;
// Return end 0 for an invalid string. s[i] must be the opening quote.
static Str read_string(const u8 *s, size_t n, size_t i, u64 h, u64 factor) {
    Str r = {0}, bad = {0};
    if (i >= n || s[i] != '"') return bad;
    for (i++; i < n;) {
        unsigned c = s[i++];
        u8 out[4];
        int k = 0;
        if (c == '"') { r.end = i; r.hash = h; return r; }
        if (c < ' ') return bad;
        if (c != '\\') out[k++] = (u8)c;
        else {
            if (i >= n) return bad;
            r.escapes++;
            unsigned e = s[i++], cp, low;
            switch (e) {
            case '"': case '\\': case '/': out[k++] = (u8)e; break;
            case 'b': out[k++] = '\b'; break;
            case 'f': out[k++] = '\f'; break;
            case 'n': out[k++] = '\n'; break;
            case 'r': out[k++] = '\r'; break;
            case 't': out[k++] = '\t'; break;
            case 'u':
                if (!hex4(s, n, i, &cp) || !cp) return bad;
                i += 4;
                if ((cp & 0xfc00) == 0xdc00) return bad;
                if ((cp & 0xfc00) == 0xd800) {
                    if (n - i < 6 || s[i] != '\\' || s[i + 1] != 'u' || !hex4(s, n, i + 2, &low)) return bad;
                    if ((low & 0xfc00) != 0xdc00) return bad;
                    i += 6;
                    cp = 0x10000 + ((cp & 0x3ff) << 10 | (low & 0x3ff));
                }
                if (cp < 0x80) out[k++] = (u8)cp;
                else if (cp < 0x800) { out[k++] = (u8)(0xc0 | cp >> 6); out[k++] = (u8)(0x80 | (cp & 63)); }
                else if (cp < 0x10000) {
                    out[k++] = (u8)(0xe0 | cp >> 12);
                    out[k++] = (u8)(0x80 | (cp >> 6 & 63));
                    out[k++] = (u8)(0x80 | (cp & 63));
                } else {
                    out[k++] = (u8)(0xf0 | cp >> 18);
                    out[k++] = (u8)(0x80 | (cp >> 12 & 63));
                    out[k++] = (u8)(0x80 | (cp >> 6 & 63));
                    out[k++] = (u8)(0x80 | (cp & 63));
                }
                break;
            default: return bad;
            }
        }
        for (int j = 0; j < k; j++) h = (h ^ out[j]) * factor;
        r.size += (u64)k;
    }
    return bad;
}
// Return the end of a number, or 0.
static size_t read_number(const u8 *s, size_t n, size_t i) {
#define AT(j) ((j) < n ? s[j] : 0)
    if (AT(i) == '-') i++;
    if (!is_digit(AT(i))) return 0;
    if (s[i] == '0') i++;
    else while (is_digit(AT(i))) i++;
    if (AT(i) == '.') {
        i++;
        if (!is_digit(AT(i))) return 0;
        while (is_digit(AT(i))) i++;
    }
    if (AT(i) == 'e' || AT(i) == 'E') {
        i++;
        if (AT(i) == '+' || AT(i) == '-') i++;
        if (!is_digit(AT(i))) return 0;
        while (is_digit(AT(i))) i++;
    }
#undef AT
    return i;
}
static u64 number_bits(const u8 *s, size_t from, size_t to) {
    char small[128], *buf = to - from < sizeof small ? small : malloc(to - from + 1);
    memcpy(buf, s + from, to - from);
    buf[to - from] = 0;
    double d = strtod(buf, NULL);
    u64 bits;
    memcpy(&bits, &d, 8);
    if (buf != small) free(buf);
    return bits;
}
enum { OBJS, ARRS, KEYS, STRS, NUMS, TRUES, FALSES, NULLS, KEY_BYTES, STR_BYTES, KEY_HASH, STR_HASH, NUM_BITS, TOTALS };
typedef struct {
    const u8 *s;
    size_t n, i, used;
    u64 *tape, total[TOTALS];
    int depth, infinite;
} Reader;
static void gap(Reader *r) { while (r->i < r->n && is_space(r->s[r->i])) r->i++; }
static size_t event(Reader *r, u64 tag, u64 size) {
    r->tape[r->used] = size << 8 | tag;
    r->tape[r->used + 1] = r->i;
    r->used += 2;
    return r->used - 2;
}
static int value(Reader *r) {
    if (r->i >= r->n) return 0;
    int c = r->s[r->i];
    static const struct { const char *word; int total; } words[] = {{"true", TRUES}, {"false", FALSES}, {"null", NULLS}};
    for (int w = 0; w < 3; w++) {
        size_t k = strlen(words[w].word);
        if (r->n - r->i >= k && !memcmp(r->s + r->i, words[w].word, k)) {
            event(r, (u64)c, 0);
            r->i += k;
            r->total[words[w].total]++;
            return 1;
        }
    }
    if (c == '"') {
        Str t = read_string(r->s, r->n, r->i, FNV, PRIME);
        if (!t.end) return 0;
        event(r, '"', t.size);
        r->i = t.end;
        r->total[STRS]++;
        r->total[STR_BYTES] += t.size;
        r->total[STR_HASH] += t.hash;
        return 1;
    }
    if (c == '-' || is_digit(c)) {
        size_t end = read_number(r->s, r->n, r->i);
        if (!end) return 0;
        u64 bits = number_bits(r->s, r->i, end);
        if ((bits >> 52 & 2047) == 2047) r->infinite = 1;
        event(r, '0', end - r->i);
        r->i = end;
        r->total[NUMS]++;
        r->total[NUM_BITS] += bits;
        return 1;
    }
    if ((c != '[' && c != '{') || r->depth == 128) return 0;
    size_t at = event(r, (u64)c, 0);
    u64 members = 0;
    r->total[c == '[' ? ARRS : OBJS]++;
    r->depth++;
    r->i++;
    gap(r);
    if (r->i < r->n && r->s[r->i] == c + 2) r->i++;
    else for (;;) {
        if (c == '{') {
            Str k = read_string(r->s, r->n, r->i, FNV, PRIME);
            if (!k.end) return 0;
            event(r, 'k', k.size);
            r->i = k.end;
            r->total[KEYS]++;
            r->total[KEY_BYTES] += k.size;
            r->total[KEY_HASH] += k.hash;
            gap(r);
            if (r->i >= r->n || r->s[r->i++] != ':') return 0;
            gap(r);
        }
        if (!value(r)) return 0;
        members++;
        gap(r);
        if (r->i >= r->n) return 0;
        int sep = r->s[r->i++];
        if (sep == c + 2) break;
        if (sep != ',') return 0;
        gap(r);
    }
    r->tape[at] |= members << 8;
    r->depth--;
    return 1;
}
// 0 invalid, 1 valid but with a number outside binary64, 2 valid.
static u64 tapeSpace[2 * TEXT + 8];
static int document(const u8 *s, size_t n, Reader *r) {
    *r = (Reader){.s = s, .n = n, .tape = tapeSpace};
    gap(r);
    if (!value(r)) return 0;
    gap(r);
    if (r->i != n) return 0;
    return r->infinite ? 1 : 2;
}

// ---- Documents.
static u8 doc[TEXT + 64];
static size_t docLen;
static size_t room;
static void put(int c) { if (docLen < room) doc[docLen++] = (u8)c; }
static void puts_(const char *s) { while (*s) put(*s++); }
static void fmt(const char *f, ...) {
    char b[800];
    va_list ap;
    va_start(ap, f);
    vsnprintf(b, sizeof b, f, ap);
    va_end(ap);
    puts_(b);
}
static int spacing; // percentage of gaps, and their usual width
static size_t width;
static void space(void) {
    if (!chance((unsigned)spacing)) return;
    size_t n = chance(80) ? width : below(70);
    int kind = (int)below(4);
    for (size_t i = 0; i < n; i++) put(kind == 0 ? " \t\n\r"[below(4)] : kind == 1 && !i ? '\n' : ' ');
}
static void scalar(unsigned cp) {
    if (cp < 0x80) put((int)cp);
    else if (cp < 0x800) { put(0xc0 | cp >> 6); put(0x80 | (cp & 63)); }
    else if (cp < 0x10000) { put(0xe0 | cp >> 12); put(0x80 | (cp >> 6 & 63)); put(0x80 | (cp & 63)); }
    else { put(0xf0 | cp >> 18); put(0x80 | (cp >> 12 & 63)); put(0x80 | (cp >> 6 & 63)); put(0x80 | (cp & 63)); }
}
static size_t run_length(void) {
    switch (below(12)) {
    case 0: return 0;
    case 1: return below(200);
    case 2: return 60 + below(10);
    case 3: return 14 + below(5);
    case 4: return 30 + below(5);
    case 5: return chance(10) ? below(3000) : 8;
    default: return below(14);
    }
}
static void string(void) {
    size_t n = run_length();
    unsigned escapes = (unsigned)(chance(50) ? 0 : chance(70) ? below(12) : below(101));
    unsigned wide = (unsigned)(chance(70) ? 0 : below(101));
    put('"');
    for (size_t i = 0; i < n; i++) {
        if (chance(escapes)) {
            unsigned a = (unsigned)below(0x400), b = (unsigned)below(0x400);
            static const unsigned edge[] = {1, 0x1f, 0x22, 0x5c, 0x7f, 0x80, 0x7ff, 0x800, 0xd7ff, 0xe000, 0xfffe, 0xffff};
            switch (below(5)) {
            case 0: fmt(chance(50) ? "\\u%04x" : "\\u%04X", edge[below(12)]); break;
            case 1: fmt(chance(50) ? "\\ud%03x\\uD%03X" : "\\uD%03X\\ud%03x", 0x800 | a, 0xc00 | b); break;
            case 2: fmt("\\u%04x", 1 + (unsigned)below(0xd7ff)); break;
            default: put('\\'); put("\"\\/bfnrt"[below(8)]); break;
            }
        } else if (chance(wide)) {
            static const unsigned cps[] = {0x80, 0xe9, 0x7ff, 0x800, 0x4eac, 0xffff, 0x10000, 0x1f30a, 0x10ffff, 0x5c5c, 0x2222};
            scalar(cps[below(11)]);
        } else {
            int c = (int)(chance(90) ? 'a' + below(26) : 32 + below(95));
            if (c == '"' || c == '\\') c = ' ';
            put(chance(1) ? 127 : c);
        }
    }
    put('"');
}
// Decimals within one unit of a rounding boundary. For n / 10^p with an odd
// 5^p, solve M * 5^p + r = n * 2^s where r is next to half of 5^p.
static void near_tie(void) {
    unsigned p = 1 + (unsigned)below(18);
    u64 d = 1;
    for (unsigned i = 0; i < p; i++) d *= 5;
    u64 r = (d + 1) / 2 - below(2), inverse = d;
    for (int i = 0; i < 6; i++) inverse *= 2 - d * inverse;
    for (int tries = 0; tries < 20; tries++) {
        unsigned s = 1 + (unsigned)below(42);
        u64 mask = (1ull << s) - 1, low = (0 - r * inverse) & mask;
        u64 m = (1ull << 52) | ((rnd() & ((1ull << 52) - 1) & ~mask) | (low & ((1ull << 52) - 1)));
        unsigned __int128 v = (unsigned __int128)m * d + r;
        if (v & mask) continue;
        v >>= s;
        if (v >> 64 || (u64)v < (1ull << 53)) continue;
        char b[32];
        int k = snprintf(b, sizeof b, "%020" PRIu64, (u64)v + (chance(20) ? below(3) - 1 : 0));
        int lead = 0;
        while (lead < k - (int)p - 1 && b[lead] == '0') lead++;
        for (int i = lead; i < k; i++) { if (i == k - (int)p) put('.'); put(b[i]); }
        return;
    }
    puts_("0.1");
}
static void number(void) {
    if (chance(30)) put('-');
    u64 bits;
    double x;
    char b[64];
    switch (below(14)) {
    case 0: put('0'); break;
    case 1: fmt("%" PRIu64, below(10)); break;
    case 2: fmt("%" PRIu64, rnd() >> below(64)); break;
    case 3: fmt("%" PRIu64 ".%" PRIu64, below(1000), rnd() >> below(64)); break;
    case 4: near_tie(); break;
    case 5: // Exact ties among integers, and their neighbours.
        bits = ((1ull << 53) + 1 + 2 * below(1ull << 52)) << below(10);
        fmt("%" PRIu64, bits + below(3) - 1);
        if (chance(30)) puts_(".0");
        break;
    case 6: // Exact ties with a short binary fraction.
        bits = (1ull << 53) + 1 + 2 * below(1ull << 52);
        { unsigned j = 1 + (unsigned)below(6); snprintf(b, sizeof b, "%.*f", (int)j, (double)(bits >> j)); char *dot = strchr(b, '.'); *dot = 0;
          u64 f = bits & ((1ull << j) - 1), five = 1; for (unsigned q = 0; q < j; q++) five *= 5;
          fmt("%s.%0*" PRIu64, b, (int)j, f * five); }
        break;
    case 7: case 8: // Every digit count, with a point anywhere.
        { int n = 1 + (int)below(chance(90) ? 22 : 60), dot = chance(70) ? (int)below((u64)n + 1) : -1;
          for (int i = 0; i < n; i++) {
              if (i == dot && i) put('.');
              put(i || n == 1 || dot == 1 ? '0' + (int)below(10) : '1' + (int)below(9));
          } }
        break;
    case 9: // Random binary64 values in their shortest and longer spellings.
        do { bits = rnd() & ~(1ull << 63); memcpy(&x, &bits, 8); } while ((bits >> 52) == 2047);
        fmt(chance(50) ? "%.17g" : "%.16e", x);
        break;
    case 10: fmt("%" PRIu64 "%c%s%" PRIu64, below(100), chance(50) ? 'e' : 'E', chance(33) ? "" : chance(50) ? "+" : "-", below(chance(50) ? 30 : 400)); break;
    case 11: fmt("%.*f", (int)below(18), (double)(int64_t)below(2000000) / 1e4); break;
    case 12: { size_t z = below(25); puts_("0."); while (z--) put('0'); fmt("%" PRIu64, rnd() >> below(64)); } break;
    default: fmt("%" PRIu64, 100000000 + below(900000000)); break;
    }
}
static void literal(void) { puts_(below(3) ? chance(50) ? "true" : "false" : "null"); }
static void tree(int depth) {
    u64 k = below(depth > 6 ? 5 : 9);
    if (k < 2) { string(); return; }
    if (k < 4) { number(); return; }
    if (k == 4) { literal(); return; }
    int object = chance(50);
    u64 n = chance(15) ? 0 : 1 + below(6);
    put(object ? '{' : '[');
    space();
    for (u64 i = 0; i < n; i++) {
        if (i) { put(','); space(); }
        if (object) { string(); space(); put(':'); space(); }
        tree(depth + 1);
        space();
    }
    put(object ? '}' : ']');
}
static void flat(void) {
    put('{');
    u64 n = chance(90) ? 1 + below(9) : 80 + below(12);
    for (u64 i = 0; i < n; i++) {
        if (i) put(',');
        space();
        if (chance(85)) { put('"'); for (u64 j = below(20); j--;) put('a' + (int)below(26)); put('"'); } else string();
        space(); put(':'); space();
        switch (below(12)) {
        case 0: puts_("[]"); break;
        case 1: puts_("{}"); break;
        case 2: number(); break;
        case 3: put('0'); break;
        default: fmt("%" PRIu64, rnd() >> below(64) >> 5); break;
        }
        space();
    }
    put('}');
}
static void matrix(void) {
    put('[');
    u64 n = 1 + below(chance(90) ? 9 : 140);
    for (u64 i = 0; i < n; i++) {
        if (i) put(',');
        if (chance(4)) space();
        put('[');
        for (u64 j = 0, m = chance(70) ? 2 : 1 + below(6); j < m; j++) {
            if (j) put(',');
            if (chance(2)) space();
            if (chance(50)) { fmt("%s%u.%0*" PRIu64, chance(50) ? "-" : "", (unsigned)below(180), 13, rnd() % 10000000000000ull); if (chance(50)) fmt("%u", (unsigned)below(1000)); }
            else number();
        }
        put(']');
    }
    put(']');
}
static void records(void) {
    static const char *const names[] = {"n", "p", "x", "id", "counter", "a longer field", "a field name over sixteen", "\\u006e", "q"};
    int order[6], columns = 1 + (int)below(6), wrapped = chance(85);
    // Kernels learn the length of a prefix and of a string.
    int wide = chance(30) ? 12 + (int)below(10) : 0, fixed = chance(30) ? (int)below(45) : 0;
    for (int i = 0; i < columns; i++) order[i] = (int)below(chance(97) ? 7 : 9);
    if (wrapped) { put('{'); space(); if (chance(10)) { puts_("\"data\":"); tree(5); put(','); } puts_("\"data\""); space(); put(':'); space(); }
    put('[');
    for (u64 i = 0, n = below(chance(80) ? 8 : 60); i < n; i++) {
        if (i) { put(','); if (chance(3)) space(); }
        // Sometimes change the layout for the rest of the table.
        if (chance(4)) order[below((u64)columns)] = (int)below(9);
        put('{');
        for (int j = 0; j < columns; j++) {
            if (j) put(',');
            if (chance(2)) space();
            if (wide && chance(97)) fmt("\"%.*s%d\":", wide, "abcdefghijklmnopqrstuvwxyz", j);
            else fmt("\"%s\":", names[chance(99) ? order[j] : (int)below(9)]);
            if (width == 1) put(' ');
            if (fixed && chance(85)) {
                put('"');
                for (int k = fixed + (chance(5) ? (int)below(3) : 0); k > 0; k--) put(chance(99) ? 'a' + (u8)below(26) : '\\');
                put('"');
            } else if (chance(60)) fmt("%" PRIu64, rnd() >> below(64));
            else if (chance(40)) string();
            else tree(chance(90) ? 9 : 5);
        }
        put('}');
    }
    put(']');
    if (wrapped) { if (chance(10)) { puts_(",\"z\":"); tree(5); } put('}'); }
}
static void nested(void) {
    u64 n = chance(60) ? 125 + below(7) : below(200);
    u8 close[200];
    for (u64 i = 0; i < n; i++) {
        int object = chance(30);
        put(object ? '{' : '[');
        if (chance(3)) space();
        if (!object && chance(5)) puts_("1,");
        if (object) puts_("\"k\":");
        close[i] = object ? '}' : ']';
    }
    switch (below(5)) {
    case 0: puts_("[]"); break;
    case 1: puts_("{}"); break;
    case 2: puts_("[1]"); break;
    case 3: puts_("{\"a\":[]}"); break;
    default: put('1'); break;
    }
    while (n--) { put(close[n]); if (chance(3)) space(); }
}
static void soup(void) {
    static const char *const bits[] = {"{", "}", "[", "]", ",", ":", "\"", "\\", "\\u", "0", "1", "9", ".", "e", "E", "+", "-", " ", "\n",
        "\t", "true", "false", "null", "\"a\"", "\"\"", "1.5", "\\\"", "\\\\", "\\n", "d800", "dc00", "0000", "\x01", "\x1f", "\x7f", "\xc3\xa9", "\v", "\f", "/", "nul", "{}", "[]"};
    for (u64 n = below(60); n--;) puts_(bits[below(sizeof bits / sizeof *bits)]);
}
// Keep mutated text valid UTF-8 without NUL, which the type guarantees.
// The size of the character at s, or 0 unless it is whole and valid.
static size_t character(const u8 *s, size_t left) {
    u8 c = s[0];
    size_t k = c < 0x80 ? 1 : c >= 0xc2 && c < 0xe0 ? 2 : (c & 0xf0) == 0xe0 ? 3 : c >= 0xf0 && c < 0xf5 ? 4 : 0;
    int ok = k && c && left >= k;
    for (size_t j = 1; ok && j < k; j++) ok = (s[j] & 0xc0) == 0x80;
    if (ok && k == 3) ok = !(c == 0xe0 && s[1] < 0xa0) && !(c == 0xed && s[1] > 0x9f);
    if (ok && k == 4) ok = !(c == 0xf0 && s[1] < 0x90) && !(c == 0xf4 && s[1] > 0x8f);
    return ok ? k : 0;
}
static int is_text(const u8 *s, size_t n) {
    for (size_t i = 0, k; i < n; i += k) if (!(k = character(s + i, n - i))) return 0;
    return 1;
}
static void sanitize(void) {
    for (size_t i = 0, k; i < docLen; i += k) if (!(k = character(doc + i, docLen - i))) { doc[i] = doc[i] ? 'x' : ' '; k = 1; }
}
static void mutate(void) {
    if (!docLen) return;
    size_t i = below(docLen), j = below(docLen), n = 1 + below(chance(70) ? 3 : 40);
    static const char hot[] = "\"\\{}[],:0123456789.eE+- \t\n\rtfnu/\x01\x1f\x7f";
    if (n > docLen - i) n = docLen - i;
    switch (below(9)) {
    case 0: memmove(doc + i, doc + i + n, docLen - i - n); docLen -= n; break;
    case 1: // Duplicate a range.
        if (docLen + n > room) return;
        memmove(doc + i + n, doc + i, docLen - i);
        docLen += n;
        break;
    case 2: { u8 t = doc[i]; doc[i] = doc[j]; doc[j] = t; } break;
    case 3: doc[i] ^= (u8)(1 << below(8)); break;
    case 4: docLen = i; break;
    case 5: case 6: doc[i] = (u8)hot[below(sizeof hot - 1)]; break;
    case 7: // Insert one byte.
        if (docLen + 1 > room) return;
        memmove(doc + i + 1, doc + i, docLen - i);
        doc[i] = (u8)hot[below(sizeof hot - 1)];
        docLen++;
        break;
    default: // Drop the front.
        if (chance(50)) { memmove(doc, doc + i, docLen - i); docLen -= i; }
        break;
    }
}
static int binary;
// Put the document into a larger one. A kernel that leaves the end of a text
// to the portable body would otherwise never see a short document.
static void wrap(void) {
    static u8 inner[TEXT + 8192];
    size_t n = docLen;
    if (n + 1000 > TEXT) return;
    memcpy(inner, doc, n);
    docLen = 0;
    room = TEXT - 8;
    int object = chance(50);
    put(object ? '{' : '[');
    for (u64 k = below(chance(50) ? 4 : 70); k--;) put(' ');
    if (object) { put('"'); for (u64 k = below(70); k--;) put('k'); put('"'); put(':'); }
    for (size_t i = 0; i < n; i++) put(inner[i]);
    size_t stop = docLen + 100 + below(300);
    while (docLen < stop) {
        static const char *const items[] = {"1", "-2.5", "\"text\"", "[]", "{\"k\":null}", "\"a\\n\"", "true", "123456789.25"};
        put(',');
        if (object) { put('"'); put('q'); put('"'); put(':'); }
        for (const char *t = items[below(8)]; *t; t++) put((u8)*t);
    }
    put(object ? '}' : ']');
}
static void make_document(u64 seed, u64 index) {
    state = mix(seed ^ mix(index + 1));
    docLen = 0;
    room = chance(3) ? 65000 : chance(20) ? 8000 : 1200;
    spacing = chance(50) ? 0 : (int)below(101);
    width = chance(50) ? below(3) : below(40);
    binary = 0;
    if (chance(30)) for (u64 n = below(65); n--;) put(chance(90) ? ' ' : '\n');
    if (chance(6)) {
        // One byte again and again.
        u8 b = (u8)"[]{}\",:\\0 -a\x01"[below(13)];
        for (u64 n = below(chance(50) ? 5000 : 700); n--;) put(b);
    } else switch (below(12)) {
    case 0: case 1: flat(); break;
    case 2: case 3: matrix(); break;
    case 4: case 5: records(); break;
    case 6: nested(); break;
    case 7: soup(); break;
    case 8: chance(50) ? string() : number(); break;
    default: tree(0); break;
    }
    if (chance(30)) space();
    if (chance(55)) for (u64 n = 1 + below(3); n--;) mutate();
    if (chance(2)) { binary = 1; for (u64 n = below(20); n--;) if (docLen) doc[below(docLen)] = (u8)rnd(); }
    else sanitize();
    if (chance(35)) wrap();
}

// ---- Cases. Buffers carry their initial contents, so a case replays.
typedef struct {
    int entry;
    const u8 *text;
    size_t n;
    u64 value[ARGS];       // scalars, and the length or capacity of a buffer
    u64 count[ARGS];       // the used part of a vector
    u8 key[4096];
    size_t keyLen;
    int mode, bent;        // bent: some argument breaks its contract
    u64 salt;
} Case;
static u64 contents[ARGS][WORDS];
static Region text_[2], key_[2], buffer_[2][ARGS], header_[2][ARGS];
static Placed placed[2], keyAt[2], bufferAt[2][ARGS], headerAt[2][ARGS];
static char tok[COUNT][ARGS][4];
static int toks[COUNT], isStream[COUNT];
static void tokens(const char *layout, char (*out)[4], int *n) {
    *n = 0;
    while (*layout) {
        int k = 0;
        while (*layout == ' ') layout++;
        while (*layout && *layout != ' ') { if (k < 3) out[*n][k++] = *layout; layout++; }
        out[(*n)++][k] = 0;
    }
}
static int is_buffer(char c) { return c && strchr("ROSXVYZ", c); }
static int is_bytes(char c) { return c == 'Y' || c == 'Z'; }
static int is_vector(char c) { return c == 'V' || c == 'Y'; }
static void show(const u8 *p, size_t n) {
    putchar('"');
    for (size_t i = 0; i < n; i++) {
        if (i == 1500) { printf("...(%zu bytes)", n); break; }
        if (p[i] < 32 || p[i] >= 127) printf("\\x%02x", p[i]);
        else if (p[i] == '"' || p[i] == '\\') printf("\\%c", p[i]);
        else putchar(p[i]);
    }
    putchar('"');
}
static u64 total, perEntry[COUNT], stopsPer[COUNT], notes, bentCalls;
static const char *const outcomes[] = {"returned", "FAULT", "stopped", "trapped", "HUNG"};
static char reason[600];
static Answer last[2];
#define BECAUSE(...) (snprintf(reason, sizeof reason, __VA_ARGS__), 1)

static size_t textHead = 8; // 0 while the text is the data of a view
// Bytes of a view in front of its text that nothing maps. Large offsets need
// no large text if only its end is read.
static u64 unmapped;
static void put_text(const Case *c) {
    for (int f = 0; f < 2; f++) {
        // The reference keeps its bounds checks, so it always sits at the end.
        placed[f] = place_behind(textHead, text_[f], c->n, c->n, f ? AT_END : c->mode, f ? 0 : c->salt);
        memcpy(placed[f].p, c->text, c->n);
    }
}
// The text itself, or without a head a view of it. That is the address of two
// words, the address of the data and the array that owns it, behind the
// length. The view has the top bit set.
static u64 text_argument(const Case *c, int f) {
    u64 data[2] = {(u64)placed[f].p - unmapped, (u64)placed[f].p};
    if (textHead) return data[0];
    headerAt[f][0] = place(header_[f][0], 16, c->n + unmapped, f || c->salt >> 40 & 1 ? AT_END : AT_START, c->salt >> 33);
    memcpy(headerAt[f][0].p, data, 16);
    return (u64)headerAt[f][0].p | 1ull << 63;
}
static void put_arguments(const Case *c, int f, u64 *args) {
    for (int i = 0; i < toks[c->entry]; i++) {
        char kind = tok[c->entry][i][0];
        if (kind == 'T' || kind == 'B' || kind == 'L') args[i] = text_argument(c, f);
        else if (kind == 'K' || kind == 'W') {
            keyAt[f] = place(key_[f], c->keyLen, c->keyLen, f ? AT_END : c->mode, c->salt);
            memcpy(keyAt[f].p, c->key, c->keyLen);
            args[i] = (u64)keyAt[f].p;
        } else if (is_buffer(kind)) {
            // Put each buffer against the page before or after it.
            size_t bytes = c->value[i] * (is_bytes(kind) ? 1 : 8);
            int mode = f || (c->salt >> (20 + i) & 1) ? AT_END : AT_START;
            bufferAt[f][i] = place(buffer_[f][i], bytes, c->value[i], mode, c->salt >> 30);
            memcpy(bufferAt[f][i].p, contents[i], bytes);
            args[i] = (u64)bufferAt[f][i].p;
            if (is_vector(kind)) {
                headerAt[f][i] = place(header_[f][i], 24, 3, mode, c->salt >> 33);
                u64 head[3] = {c->count[i], c->value[i], args[i]};
                memcpy(headerAt[f][i].p, head, 24);
                args[i] = (u64)headerAt[f][i].p;
            }
        } else args[i] = c->value[i];
    }
}
// Look for writes outside the arguments of a kernel.
static int stray(const Case *c) {
    u64 n;
    if (spilled(&placed[0]) || memcmp(placed[0].p, c->text, c->n)) return BECAUSE("kernel wrote to its text or next to it");
    if (!textHead) {
        u64 data[2] = {(u64)placed[0].p - unmapped, (u64)placed[0].p};
        if (memcmp(headerAt[0][0].p, data, 16) || spilled(&headerAt[0][0])) return BECAUSE("kernel wrote to a view or next to it");
    }
    memcpy(&n, (textHead ? placed[0].p : headerAt[0][0].p) - 8, 8);
    if (n != c->n + unmapped) return BECAUSE("kernel changed the length of its text");
    for (int i = 0; i < toks[c->entry]; i++) {
        const char *t = tok[c->entry][i];
        if (!is_buffer(t[0])) continue;
        if (spilled(&bufferAt[0][i])) return BECAUSE("kernel wrote next to argument %d", i);
        if (is_vector(t[0]) && spilled(&headerAt[0][i])) return BECAUSE("kernel wrote next to the header of argument %d", i);
        memcpy(&n, bufferAt[0][i].p - 8, 8);
        // portableEncode turns its buffer into the returned text.
        if (n != c->value[i] && strcmp(t, "Zx")) return BECAUSE("kernel changed the length of argument %d", i);
    }
    return 0;
}
// Name the argument closest to a fault.
static const char *nearest(const Case *c, const u8 *at) {
    static char text[120];
    unsigned long best = ~0ul;
    for (int i = 0; i < toks[c->entry]; i++) {
        char k = tok[c->entry][i][0];
        const Placed *v = is_buffer(k) ? &bufferAt[0][i] : k == 'T' || k == 'B' || k == 'L' ? &placed[0] : k == 'K' || k == 'W' ? &keyAt[0] : NULL;
        if (!v) continue;
        long from = (long)(at - v->p), past = (long)(at - v->p) - (long)v->bytes;
        unsigned long distance = from < 0 ? 0ul - (unsigned long)from : (unsigned long)past;
        if (distance >= best) continue;
        best = distance;
        snprintf(text, sizeof text, "%ld bytes %s argument %d of %zu bytes", from < 0 ? -from : past, from < 0 ? "before" : "past the end of", i, v->bytes);
    }
    return best > 1ul << 33 ? "far from every argument" : text;
}
// Everything that separates a bad access from a signal sent by a process, and
// from a fault outside the function under test.
static const char *fault(const Case *c, const Fault *f) {
    static char text[400];
    Dl_info in = {0}, from = {0};
    dladdr((void *)f->pc, &in);
    dladdr((void *)f->lr, &from);
    snprintf(text, sizeof text, "signal %d, code %d, address %p, sent by %d, pc %#" PRIx64 " %s+%ld, lr %#" PRIx64 " %s+%ld, sp %#" PRIx64 ", %s",
             f->info.si_signo, f->info.si_code, f->info.si_addr, (int)f->info.si_pid,
             f->pc, in.dli_sname ? in.dli_sname : "?", in.dli_saddr ? (long)(f->pc - (u64)in.dli_saddr) : 0l,
             f->lr, from.dli_sname ? from.dli_sname : "?", from.dli_saddr ? (long)(f->lr - (u64)from.dli_saddr) : 0l, f->sp, nearest(c, f->info.si_addr));
    return text;
}
static int same_outcome(const Case *c, const Answer *a, const Answer *b) {
    if (b->outcome == FAULT) return !BECAUSE("portable body: FAULT, %s", fault(c, b->fault));
    if (b->outcome == HUNG) return !BECAUSE("portable body: %s", outcomes[b->outcome]);
    if (a->outcome == b->outcome) return 1;
    // Of two bad strings in one call, either form of hashSpansBytes may find
    // the other one first. One that is no text fails, and a backslash at the
    // end of one traps. Both refuse the call, so this is no fault. The caller
    // has to validate the escapes.
    if (!strcmp(entries[c->entry].name, "hashSpansBytes") && a->outcome + b->outcome == STOPPED + TRAPPED) { notes++; return 1; }
    if (a->outcome == FAULT) return !BECAUSE("kernel died of %s, portable body %s", fault(c, a->fault), outcomes[b->outcome]);
    return !BECAUSE("kernel %s (%" PRIu64 " %" PRIu64 "), portable body %s (%" PRIu64 " %" PRIu64 ")", outcomes[a->outcome],
                    a->result[0], a->result[1], outcomes[b->outcome], b->result[0], b->result[1]);
}

// ---- json.stream. Run both forms side by side through columns of any size.
// After every call the results, all state words and the used part of every
// column must be equal, so either form can resume where the other stopped.
// count[1] tokens are skipped first: the reader above works out the state
// behind them from its documentation. With count[2] set, calls start with
// partly used columns and therefore stop at other tokens, or ask for a single
// token. count[3] seeds the cuts of a text that arrives in windows: each one
// starts with what the last one left and holds at least one byte more.
enum { LOG = 2 * TEXT };
static u64 logged[3][LOG];
static size_t logLen[3];
static u64 finalState[32];
static void keep(int column, u64 word) { if (logLen[column] < LOG) logged[column][logLen[column]++] = word; }
// more: the text goes on behind c->n, where a number may continue too.
static void state_at(const Case *c, u64 count, int advance, int more, u64 *st) {
    const u8 *s = c->text;
    size_t n = c->n, i = st[0], depth = 0;
    u8 kind[128];
    int at = 0; // 0 value, 1 in a new array, 2 in a new object, 3 key, 4 after a value
    for (; count; count--) {
        size_t j = i;
        while (j < n && is_space(s[j])) j++;
        if (j >= n) break;
        u8 ch = s[j];
        if (depth && ((at == 4 && ch == (kind[depth - 1] ? '}' : ']')) || (at == 1 && ch == ']') || (at == 2 && ch == '}'))) {
            depth--;
            at = 4;
            i = j + 1;
        } else if (at == 4) {
            if (!depth || ch != ',') break;
            at = kind[depth - 1] ? 3 : 0;
            i = j + 1;
        } else if (ch == '"') {
            Str t = read_string(s, n, j, 0, 0);
            if (!t.end) break;
            size_t after = t.end;
            if (at >= 2) {
                while (after < n && is_space(s[after])) after++;
                if (after >= n || s[after] != ':') break;
                after++;
            }
            keep(at < 2, j + 1);
            keep(at < 2, (t.end - j - 2) << 1 | (t.escapes != 0));
            at = at < 2 ? 4 : 0;
            i = after;
        } else if (at >= 2) break;
        else if (ch == '[' || ch == '{') {
            if (depth == 128) break;
            kind[depth++] = ch == '{';
            st[ch == '{' ? 5 : 6]++;
            at = 1 + (ch == '{');
            i = j + 1;
        } else if (ch == '-' || is_digit(ch)) {
            size_t end = read_number(s, n, j);
            u64 bits = end ? number_bits(s, j, end) : 0;
            if (!end || (bits >> 52 & 2047) == 2047 || (more && end == n)) break;
            keep(2, bits);
            at = 4;
            i = end;
        } else {
            static const char *const words[] = {"true", "false", "null"};
            int w = 0;
            while (w < 3 && (n - j < strlen(words[w]) || memcmp(s + j, words[w], strlen(words[w])))) w++;
            if (w == 3) break;
            st[7 + w]++;
            at = 4;
            i = j + strlen(words[w]);
        }
    }
    while (advance && i < n && is_space(s[i])) i++;
    st[0] = i;
    st[1] = (u64)at;
    st[2] = depth;
    for (size_t k = 0; k < depth; k++) st[3 + k / 64] |= (u64)kind[depth - 1 - k] << (k % 64);
}
static size_t window_end(const Case *c, size_t from, u64 coin) {
    // With the top bit set, the one cut lies at this offset.
    if (c->count[3] >> 63) return from <= (c->count[3] & 0xffffff) && (c->count[3] & 0xffffff) < c->n && !from ? c->count[3] & 0xffffff : c->n;
    size_t left = c->n - from, most = coin % 4 ? 300 : coin % 8 ? 24 : 5000;
    if (left <= 1) return c->n;
    size_t end = from + 1 + (coin >> 8) % (left < most ? left : most);
    return end;
}
// A pause in a valid text lies exactly before the first token that the window
// cuts, and everything before that token has been delivered.
static int pause_wrong(const Case *whole, size_t end, size_t start, const u64 *st) {
    static u64 kept[3][LOG];
    size_t used[3];
    memcpy(used, logLen, sizeof used);
    for (int k = 0; k < 3; k++) { memcpy(kept[k], logged[k], 8 * used[k]); logLen[k] = 0; }
    u64 want[16] = {contents[1][0]};
    Case part = *whole;
    part.n = end;
    state_at(&part, ~0ull, 1, end < whole->n, want);
    int bad = 0;
    for (int k = 0; k < 3 && !bad; k++) if (used[k] != logLen[k] || memcmp(kept[k], logged[k], 8 * used[k]))
        bad = BECAUSE("window to byte %zu: column %d holds %zu words, the grammar says %zu or other words", end, k, used[k], logLen[k]);
    if (!bad && start + st[0] != want[0]) bad = BECAUSE("window to byte %zu: both forms stopped at byte %" PRIu64 ", the grammar says %" PRIu64, end, start + st[0], want[0]);
    for (int i = 1; i < 10 && !bad; i++) if (st[i] != want[i]) bad = BECAUSE("window to byte %zu: state[%d] is %#" PRIx64 ", the grammar says %#" PRIx64, end, i, st[i], want[i]);
    for (int k = 0; k < 3; k++) { memcpy(logged[k], kept[k], 8 * used[k]); logLen[k] = used[k]; }
    return bad;
}
static int stream_windows, stream_stuck;
static int stream_steps(const Case *whole) {
    u64 args[2][ARGS] = {{0}}, from[3] = {0}, coin = whole->salt | 1;
    u64 *st[2], *column[2][3];
    size_t words = whole->value[1], start = 0;
    Case part = *whole;
    const Case *c = &part;
    for (int f = 0; f < 2; f++) {
        put_arguments(c, f, args[f]);
        st[f] = (u64 *)args[f][1];
        for (int k = 0; k < 3; k++) column[f][k] = (u64 *)args[f][2 + k];
    }
    for (int k = 0; k < 3; k++) logLen[k] = 0;
    int clean = words >= 16, windows = 0, stuck = 0, valid = 0;
    for (size_t i = 1; i < words && i < 15; i++) clean &= !contents[1][i];
    clean &= contents[1][0] <= c->n;
    if (clean && c->count[1]) {
        state_at(c, c->count[1], mix(coin) & 1, 0, st[1]);
        // No reader gets past bytes that are no text. Start before them.
        if (st[1][0] > contents[1][0] && !is_text(c->text + contents[1][0], st[1][0] - contents[1][0])) {
            memcpy(st[1], contents[1], 128);
            for (int k = 0; k < 3; k++) logLen[k] = 0;
        }
        memcpy(st[0], st[1], 128);
    }
    if (clean && c->count[3]) {
        windows = stream_windows = 1;
        Reader r;
        valid = whole->n < 3000 && document(whole->text + st[1][0], whole->n - st[1][0], &r) == 2 && contents[1][0] <= whole->n;
        start = st[1][0];
        part.text = whole->text + start;
        part.n = window_end(whole, start, mix(c->count[3])) - start;
        put_text(&part);
        for (int f = 0; f < 2; f++) {
            args[f][0] = text_argument(c, f);
            st[f][0] = 0;
            st[f][14] = start + part.n < whole->n;
        }
    }
    for (size_t step = 0;; step++) {
        coin = mix(coin);
        // Every other call finds empty columns, so there is always progress.
        for (int k = 0; k < 3 && words >= 13; k++) {
            if (c->count[2] && step % 2 && c->value[2 + k] < 1ull << 32) st[0][10 + k] = st[1][10 + k] = (coin >> 32 * (k & 1)) % (c->value[2 + k] + 1);
            from[k] = st[1][10 + k];
        }
        int single = clean && c->count[2] && step % 2 && coin >> 60 < 4;
        if (single) st[0][13] = st[1][13] = 1;
        if (step) { total++; perEntry[c->entry]++; }
        last[1] = run(v_call, v_table[c->entry], args[1], 1, 0);
        last[0] = run(k_call, k_table[c->entry], args[0], 1, 0);
        if (!same_outcome(c, &last[0], &last[1])) return 1;
        if (last[0].clobbered) return BECAUSE("kernel changed callee-saved registers, mask %#" PRIx64, last[0].clobbered);
        if (last[0].outcome != RETURNED) return stray(c);
        u64 result = last[1].result[0];
        if ((c->n < 4096 || step % 64 == 0 || result != 2) && stray(c)) return 1;
        if (last[0].result[0] != result) return BECAUSE("call %zu: kernel returned %" PRIu64 " at byte %" PRIu64 ", portable body %" PRIu64 " at byte %" PRIu64,
            step, last[0].result[0], words ? st[0][0] : 0, result, words ? st[1][0] : 0);
        // A new array (1) and any other value (0) differ only before ']'.
        if (words >= 16 && st[0][1] + st[1][1] == 1 && st[0][0] == st[1][0] && st[1][0] - unmapped < c->n && c->text[st[1][0] - unmapped] != ']') {
            st[0][1] = st[1][1];
            notes++;
        }
        for (size_t i = 0; i < words; i++) if (st[0][i] != st[1][i])
            return BECAUSE("call %zu returned %" PRIu64 " with state[%zu] = %#" PRIx64 ", portable %#" PRIx64, step, result, i, st[0][i], st[1][i]);
        int moved = 0;
        for (int k = 0; k < 3; k++) {
            u64 size = c->value[2 + k], used = words >= 13 && st[1][10 + k] <= size ? st[1][10 + k] : 0;
            for (u64 j = 0; j < size; j++) if (column[0][k][j] != column[1][k][j]) {
                if (j < used) return BECAUSE("call %zu: column %d word %" PRIu64 ": kernel %#" PRIx64 ", portable %#" PRIx64, step, k, j, column[0][k][j], column[1][k][j]);
                notes++;
                column[0][k][j] = column[1][k][j];
            }
            for (u64 j = from[k]; j < used; j++) keep(k, column[1][k][j] + (k < 2 && (j - from[k]) % 2 == 0 ? start : 0));
            moved |= used > from[k];
        }
        if (words <= 32) memcpy(finalState, st[1], 8 * words);
        if (stuck) {
            stream_stuck = 1;
            return result ? BECAUSE("call %zu: the same window again returned %" PRIu64, step, result) : 0;
        }
        if (result < 2 || result > 3 || words < 16 || step > 16 * whole->n + 100) return 0;
        for (int f = 0; f < 2; f++) st[f][10] = st[f][11] = st[f][12] = 0;
        if (result == 2) {
            if (!moved && step % 2 == 0) return 0;
        } else if (!single || st[1][15]) {
            if (!windows) return 0;
            u64 rest = st[1][0];
            if (!st[1][14] || rest > c->n) return BECAUSE("call %zu asked for more text at byte %" PRIu64 " of %zu", step, rest, c->n);
            if (valid && pause_wrong(whole, start + c->n, start, st[1])) return 1;
            size_t old = c->n - rest;
            start += rest;
            stuck = !whole->bent && (coin >> 20) % 200 == 0;
            part.text = whole->text + start;
            part.n = stuck ? old : window_end(whole, start + old, coin >> 3) - start;
            put_text(&part);
            for (int f = 0; f < 2; f++) {
                args[f][0] = text_argument(c, f);
                st[f][0] = 0;
                st[f][14] = start + part.n < whole->n;
            }
        }
    }
}
static int stream_differs(const Case *c) {
    stream_windows = stream_stuck = 0;
    int bad = stream_steps(c);
    if (stream_windows) put_text(c);
    return bad;
}
// Compare a finished stream with the columns that the reader above implies.
static int stream_wrong(const Case *c) {
    Reader r;
    u64 begin = contents[1][0] - unmapped;
    if (c->value[1] < (tok[c->entry][1][1] == 'b' ? 17 : 16) || c->value[2] < 2 || c->value[3] < 2 || c->value[4] < 1)
        return last[0].outcome == RETURNED && last[0].result[0] ? BECAUSE("both forms worked with arrays that are too short") : 0;
    // How much the last window left counts only if more text follows.
    for (int i = 1; i < 15; i++) if (contents[1][i]) return 0;
    if (contents[1][15] && c->count[3]) return 0;
    if (begin > c->n || stream_stuck) return 0;
    if (!strcmp(entries[c->entry].name, "streamBytes") && c->value[1] > 16 && contents[1][16]) {
        // A count of checked bytes that is not true. More than there are must
        // be refused. Otherwise only both forms can be compared.
        if (contents[1][16] > c->n - begin && last[0].outcome == RETURNED && last[0].result[0])
            return BECAUSE("both forms accepted %" PRIu64 " checked bytes of %" PRIu64, contents[1][16], c->n - begin);
        return 0;
    }
    int ok = document(c->text + begin, c->n - begin, &r) == 2 && is_text(c->text + begin, c->n - begin);
    if (last[0].outcome != RETURNED) return 0;
    if (last[0].result[0] != (u64)ok) return BECAUSE("both forms ended with %" PRIu64 ", the grammar says %d", last[0].result[0], ok);
    if (!ok) return finalState[0] - unmapped > c->n ? BECAUSE("error offset %" PRIu64 " lies past the text", finalState[0]) : 0;
    size_t at[3] = {0};
    for (size_t i = 0; i < r.used; i += 2) {
        u64 tag = r.tape[i] & 255, pos = begin + r.tape[i + 1], want[2] = {unmapped + pos + 1, 0};
        int k = tag == 'k' ? 0 : tag == '"' ? 1 : tag == '0' ? 2 : 3;
        if (k == 3) continue;
        if (k == 2) want[0] = number_bits(c->text, pos, pos + (r.tape[i] >> 8));
        else { Str t = read_string(c->text, c->n, pos, 0, 0); want[1] = (t.end - pos - 2) << 1 | (t.escapes != 0); }
        for (int j = 0; j < (k == 2 ? 1 : 2); j++, at[k]++)
            if (at[k] >= logLen[k] || logged[k][at[k]] != want[j]) return BECAUSE("column %d word %zu is %#" PRIx64 ", the grammar says %#" PRIx64, k, at[k], logged[k][at[k]], want[j]);
    }
    for (int k = 0; k < 3; k++) if (at[k] != logLen[k]) return BECAUSE("column %d has %zu words, the grammar says %zu", k, logLen[k], at[k]);
    static const int slots[] = {OBJS, ARRS, TRUES, FALSES, NULLS};
    for (int k = 0; k < 5; k++) if (finalState[5 + k] != r.total[slots[k]]) return BECAUSE("state[%d] is %" PRIu64 ", the grammar says %" PRIu64, 5 + k, finalState[5 + k], r.total[slots[k]]);
    return 0;
}

// JSON encoding as documented for quote: \u00xx for every control byte.
static size_t encode(const u8 *s, size_t n, u8 *out) {
    size_t k = 0;
    for (size_t i = 0; i < n; i++) {
        if (s[i] < 32) k += (size_t)sprintf((char *)out + k, "\\u%04x", s[i]);
        else { if (s[i] == '"' || s[i] == '\\') out[k++] = '\\'; out[k++] = s[i]; }
    }
    return k;
}
// Remove the whitespace between the tokens of a valid value.
static size_t compact(const u8 *s, size_t i, size_t end, u8 *out) {
    size_t k = 0;
    for (int inside = 0; i < end; i++) {
        if (!inside && is_space(s[i])) continue;
        out[k++] = s[i];
        if (inside && s[i] == '\\') out[k++] = s[++i];
        else if (s[i] == '"') inside = !inside;
    }
    return k;
}
enum { GROWN = 7 * TEXT };
static u8 appended[2][GROWN];
static size_t appendedLen[2];
static int take_vector(const Case *c, int f) {
    u64 head[3], size;
    memcpy(head, headerAt[f][0].p, 24);
    memcpy(&size, (u8 *)head[2] - 8, 8);
    if (head[0] > head[1] || head[1] > size || head[0] > GROWN || head[0] < c->count[0])
        return BECAUSE("%s vector has count %" PRIu64 ", capacity %" PRIu64 " and room for %" PRIu64, f ? "portable" : "kernel", head[0], head[1], size);
    appendedLen[f] = head[0];
    memcpy(appended[f], (u8 *)head[2], head[0]);
    return 0;
}
// A kernel may stop early if the vector is full. From wherever it stopped,
// the portable body must be able to finish with the same bytes.
static int append_differs(const Case *c) {
    const char *name = entries[c->entry].name;
    if (take_vector(c, 0) || take_vector(c, 1)) return 1;
    int partial = !strncmp(name, "portableAppend", 14);
    // appendString has no result.
    if (!partial && strcmp(name, "appendString") && last[0].result[0] != last[1].result[0]) return BECAUSE("kernel returned %" PRIu64 ", portable body %" PRIu64, last[0].result[0], last[1].result[0]);
    if (partial && last[0].result[0] != last[1].result[0]) {
        static u8 whole[GROWN];
        size_t wholeLen = appendedLen[1];
        memcpy(whole, appended[1], wholeLen);
        if (appendedLen[0] > 8 * WORDS - 64) return 0;
        Case rest = *c;
        rest.value[0] = rest.count[0] = appendedLen[0];
        rest.value[2] = last[0].result[0];
        u64 args[ARGS] = {0}, kept[WORDS];
        memcpy(kept, contents[0], sizeof kept);
        memcpy(contents[0], appended[0], appendedLen[0]);
        put_arguments(&rest, 1, args);
        memcpy(contents[0], kept, sizeof kept);
        Answer a = run(v_call, v_table[c->entry], args, 1, 0);
        if (a.outcome != RETURNED) return BECAUSE("kernel stopped at %#" PRIx64 ", from where the portable body %s", last[0].result[0], outcomes[a.outcome]);
        if (a.result[0] != last[1].result[0]) return BECAUSE("resumed at %#" PRIx64 " the portable body ends at %" PRIu64 " instead of %" PRIu64, last[0].result[0], a.result[0], last[1].result[0]);
        u64 stop = last[0].result[0];
        if (take_vector(&rest, 1)) return 1;
        memcpy(appended[0], appended[1], appendedLen[1]);
        appendedLen[0] = appendedLen[1];
        memcpy(appended[1], whole, wholeLen);
        appendedLen[1] = wholeLen;
        if (appendedLen[0] != appendedLen[1] || memcmp(appended[0], appended[1], wholeLen)) return BECAUSE("kernel stopped at %#" PRIx64 ", and resuming there gives %zu bytes instead of %zu", stop, appendedLen[0], wholeLen);
        return 0;
    }
    if (appendedLen[0] != appendedLen[1] || memcmp(appended[0], appended[1], appendedLen[0])) {
        size_t j = 0;
        while (j < appendedLen[0] && j < appendedLen[1] && appended[0][j] == appended[1][j]) j++;
        return BECAUSE("kernel appended %zu bytes, portable body %zu, first difference at %zu", appendedLen[0] - (size_t)c->count[0], appendedLen[1] - (size_t)c->count[0], j);
    }
    return 0;
}
static int append_wrong(const Case *c) {
    static u8 want[GROWN];
    static u64 discard[2 * TEXT + 8];
    const char *name = entries[c->entry].name;
    const u8 *s = c->text;
    u64 from = c->value[2], to = c->value[3];
    size_t k = c->count[0];
    memcpy(want, contents[0], k);
    if (!strcmp(name, "appendString")) {
        want[k++] = '"';
        k += encode(s, c->n, want + k);
        want[k++] = '"';
    } else if (!strcmp(name, "portableAppendRun")) {
        if (from <= c->n) k += encode(s + from, c->n - from, want + k);
    } else if (!strcmp(name, "portableAppendRange")) {
        if (from < to) { memcpy(want + k, s + from, to - from); k += to - from; }
    } else {
        // A whole value, which must be valid.
        size_t i = from;
        int any = !strcmp(name, "appendValue");
        while (any && i < c->n && is_space(s[i])) i++;
        Reader r = {.s = s, .n = c->n, .i = i, .tape = discard};
        int ok = i < c->n && value(&r);
        if (any && last[0].result[0] != (ok ? r.i : 0)) return BECAUSE("both forms returned %" PRIu64 ", the grammar says %zu", last[0].result[0], ok ? r.i : (size_t)0);
        if (!any && (!ok || r.i != to)) return 0;
        if (ok) k += compact(s, i, r.i, want + k);
    }
    if (appendedLen[1] != k || memcmp(appended[1], want, k)) return BECAUSE("both forms appended %zu bytes, the grammar says %zu or other bytes", appendedLen[1] - (size_t)c->count[0], k - (size_t)c->count[0]);
    return 0;
}

// Run both forms. Return 1 if they differ and describe it in reason.
static int differs(const Case *c) {
    const Entry *e = &entries[c->entry];
    total++;
    perEntry[c->entry]++;
    bentCalls += (u64)c->bent;
    if (isStream[c->entry]) {
        int bad = stream_differs(c);
        stopsPer[c->entry] += last[1].outcome != RETURNED;
        return bad;
    }
    u64 args[2][ARGS] = {{0}};
    int results = e->results == 3 ? 1 : e->results, shim = e->name[0] == 'x';
    for (int f = 0; f < 2; f++) put_arguments(c, f, args[f]);
    last[1] = run(v_call, v_table[c->entry], args[1], results, shim);
    last[0] = run(k_call, k_table[c->entry], args[0], results, shim);
    const Answer a = last[0], b = last[1];
    stopsPer[c->entry] += b.outcome != RETURNED;
    if (!same_outcome(c, &last[0], &last[1])) return 1;
    if (a.outcome == TRAPPED && shim && strcmp(e->name, "x_named")) return BECAUSE("both forms trapped");
    if (a.clobbered) return BECAUSE("kernel changed callee-saved registers, mask %#" PRIx64, a.clobbered);
    if (stray(c)) return 1;
    if (a.outcome != RETURNED) return 0;
    if (tok[c->entry][0][0] == 'Y') return append_differs(c);
    if (e->results == 3 && a.result[0] && b.result[0]) {
        const u8 *p = (const u8 *)a.result[0], *q = (const u8 *)b.result[0];
        u64 n, m;
        memcpy(&n, p - 8, 8);
        memcpy(&m, q - 8, 8);
        if (n != m || memcmp(p, q, n)) return BECAUSE("text of %" PRIu64 " bytes, expected %" PRIu64 ": %.60s / %.60s", n, m, p, q);
    } else if (e->results && (a.result[0] != b.result[0] || a.result[1] != b.result[1]))
        return BECAUSE("kernel returned %" PRIu64 " %" PRIu64 " (%#" PRIx64 "), portable body %" PRIu64 " %" PRIu64 " (%#" PRIx64 ")",
                       a.result[0], a.result[1], a.result[0], b.result[0], b.result[1], b.result[0]);
    for (int i = 0; i < toks[c->entry]; i++) {
        const char *t = tok[c->entry][i];
        if (!is_buffer(t[0]) || !strcmp(t, "Zx")) continue;
        // Documented scratch: portableFlat after a miss, portableNumberRows
        // past its last complete row, portableRepeat after a miss and
        // portableUnescape past its result. Everything else must match.
        size_t size = is_bytes(t[0]) ? 1 : 8, room_ = c->value[i], used = room_;
        if (t[1] == 'f') used = b.result[1] ? used : 0;
        if (t[1] == 'r') used = b.result[1] ? b.result[0] + 1 : 0;
        if (t[1] == 'p') used = b.result[0] ? used : 0;
        if (t[1] == 's') used = 0;
        if (t[1] == 'u') used = b.result[0] < used ? b.result[0] : used;
        const u8 *p = bufferAt[0][i].p, *q = bufferAt[1][i].p;
        // The first 160 words of a layout are scratch, the names follow.
        if (t[1] == 'l') { if (used < 160) continue; p += 1280; q += 1280; room_ = used -= 160; }
        if (memcmp(p, q, size * used)) {
            size_t j = 0;
            while (!memcmp(p + j * size, q + j * size, size)) j++;
            u64 x = 0, y = 0;
            memcpy(&x, p + j * size, size);
            memcpy(&y, q + j * size, size);
            return BECAUSE("argument %d, element %zu of %" PRIu64 ": kernel %#" PRIx64 ", portable body %#" PRIx64, i, j, c->value[i], x, y);
        }
        if (used < room_ && memcmp(p, q, size * room_)) notes++;
    }
    return 0;
}

// Checks against the reader above, independent of both Vela forms.
// Rows of records as portableMixedRows documents them: an unsigned integer in
// each required column, in the others the offset of the value or 0. The last
// of several equal keys counts. A missing or other required value sets
// cursor[1] and leaves its column open.
static int named_wrong(const Case *c) {
    static u64 discard[2 * TEXT + 8];
    struct { u64 hash, size; } names[64];
    size_t many = 0, n = c->n, i = c->value[2];
    const u8 *s = c->text;
    for (size_t from = 0, k = 0; c->keyLen && k <= c->keyLen; k++) if (k == c->keyLen || c->key[k] == '\n') {
        u64 h = FNV;
        for (size_t j = from; j < k; j++) h = (h ^ c->key[j]) * PRIME;
        for (size_t j = 0; j < many; j++) if (names[j].hash == h && names[j].size == k - from) return 0;
        if (many == 64) return 0;
        names[many].hash = h;
        names[many++].size = k - from;
        from = k + 1;
    }
    const u64 count = c->value[3], room = c->value[6], *out = (const u64 *)bufferAt[0][6].p, *end = (const u64 *)bufferAt[0][7].p;
    u64 at = contents[7][0], bad = contents[7][1], done = 0;
    if (c->value[4] != 201 || c->value[5] != many || !many || count > many || c->value[7] != 3) return 0;
    for (size_t j = 0; j < many; j++) if (contents[5][j]) return 0;
    for (u64 record = 0; record < contents[7][2] && i < n && s[i] == '{'; record++) {
        if (at > room || many > room - at) break;
        u64 row[64] = {0}, open[64];
        for (size_t j = 0; j < many; j++) open[j] = j < count;
        Reader r = {.s = s, .n = n, .i = i + 1, .tape = discard, .depth = 3};
        int ok = 0;
        gap(&r);
        if (r.i < n && s[r.i] == '}') { r.i++; ok = 1; }
        else for (;;) {
            Str key = read_string(s, n, r.i, FNV, PRIME);
            if (!key.end) break;
            r.i = key.end;
            gap(&r);
            if (r.i >= n || s[r.i++] != ':') break;
            gap(&r);
            size_t from = r.i;
            r.used = 0;
            if (!value(&r)) break;
            if (r.infinite) return 0;
            for (size_t j = 0; j < many; j++) if (names[j].hash == key.hash && names[j].size == key.size) {
                open[j] = j < count;
                row[j] = from;
                u64 v = 0;
                size_t k = from;
                for (; j < count && k < r.i && is_digit(s[k]); k++) if (__builtin_mul_overflow(v, 10, &v) || __builtin_add_overflow(v, (u64)(s[k] - '0'), &v)) break;
                if (j < count && k == r.i) { row[j] = v; open[j] = 0; }
            }
            gap(&r);
            if (r.i >= n) break;
            int sep = s[r.i++];
            if (sep == '}') { ok = 1; break; }
            if (sep != ',') break;
            gap(&r);
        }
        if (!ok) break;
        for (size_t j = 0; j < many; j++) {
            if (open[j]) bad = 1;
            else if (out[at + j] != row[j]) return BECAUSE("record %" PRIu64 ", column %zu is %" PRIu64 ", the grammar says %" PRIu64, record, j, out[at + j], row[j]);
        }
        at += many;
        done = r.i;
        gap(&r);
        if (r.i >= n || s[r.i] != ',') break;
        r.i++;
        gap(&r);
        i = r.i;
    }
    if (last[0].result[0] != done) return BECAUSE("records end at %" PRIu64 ", the grammar says %" PRIu64, last[0].result[0], done);
    if (end[0] != at || end[1] != bad) return BECAUSE("cursor %" PRIu64 " %" PRIu64 ", the grammar says %" PRIu64 " %" PRIu64, end[0], end[1], at, bad);
    return 0;
}
static int wrong(const Case *c) {
    const char *name = entries[c->entry].name;
    const u8 *s = c->text;
    size_t n = c->n;
    u64 p = c->value[1];
    const Answer *a = &last[0];
    if (a->outcome != RETURNED) return 0;
    if (isStream[c->entry]) return stream_wrong(c);
    if (tok[c->entry][0][0] == 'Y') return append_wrong(c);
    if (!strcmp(name, "x_named")) return named_wrong(c);
    if (!strcmp(name, "x_utf8")) {
        // A zero byte is valid here, and a range outside of the data is not.
        u64 good = p <= c->value[2] && c->value[2] <= n;
        for (u64 i = p, k; good && i < c->value[2]; i += k) {
            k = s[i] ? character(s + i, c->value[2] - i) : 1;
            if (!k) good = 0;
        }
        return good == a->result[0] ? 0 : BECAUSE("both forms say %" PRIu64 ", the definition %" PRIu64, a->result[0], good);
    }
    if (!strcmp(name, "portableScan")) {
        // One value of any kind with value[2] containers around it.
        static u64 discard[2 * TEXT + 8];
        Reader r = {.s = s, .n = n, .i = p, .tape = discard, .depth = c->value[2]};
        u64 end = c->value[2] <= 128 && p < n && value(&r) ? r.i : 0;
        return end == a->result[0] ? 0 : BECAUSE("both forms end at %" PRIu64 ", the grammar says %" PRIu64, a->result[0], end);
    }
    u64 want[2] = {a->result[0], a->result[1]};
    const u64 *out = (const u64 *)bufferAt[0][1].p;
    if (!strcmp(name, "stringEnd") || !strcmp(name, "portableQuoted")) {
        Str r = read_string(s, n, p, 0, 0);
        want[0] = r.end;
        if (name[0] == 'p') want[1] = r.end ? r.size : 0;
    } else if (!strcmp(name, "numberEnd")) {
        want[0] = read_number(s, n, p);
    } else if (!strcmp(name, "skip")) {
        want[0] = p;
        while (want[0] < n && is_space(s[want[0]])) want[0]++;
    } else if (!strcmp(name, "portableQuoteSize")) {
        want[0] = 2;
        for (size_t i = 0; i < n; i++) want[0] += s[i] < 32 ? 6 : s[i] == '"' || s[i] == '\\' ? 2 : 1;
    } else if ((!strcmp(name, "portableBinary") || !strcmp(name, "portableNumber")) && (a->result[1] || name[8] == 'N')) {
        // The short reader may decline any input but never accept a wrong one.
        want[1] = p < n && s[p] == '-' ? 0 : read_number(s, n, p);
        want[0] = want[1] ? number_bits(s, p, want[1]) : 0;
    } else if (!strcmp(name, "portableEvents")) {
        Reader r;
        want[0] = document(s, n, &r) && r.used <= c->value[1] ? r.used / 2 : 0;
        for (size_t i = 0; want[0] && i < r.used; i++) if (out[i] != r.tape[i])
            return BECAUSE("event word %zu is %#" PRIx64 ", the grammar says %#" PRIx64, i, out[i], r.tape[i]);
    } else if (!strcmp(name, "x_parse")) {
        Reader r;
        want[0] = document(s, n, &r) != 0;
    } else if (!strcmp(name, "x_walk")) {
        Reader r;
        want[0] = document(s, n, &r) == 2;
        for (int i = 0; want[0] && i < TOTALS; i++) if (out[i] != contents[1][i] + r.total[i])
            return BECAUSE("total %d is %#" PRIx64 ", the grammar says %#" PRIx64, i, out[i] - contents[1][i], r.total[i]);
    } else if (!strncmp(name, "hashSpans", 9)) {
        u64 hash = 0, size = 0;
        for (u64 i = 0; i + 1 < c->value[2]; i += 2) {
            u64 at = contents[1][i], shape = contents[1][i + 1];
            if (!(shape & 1)) {
                // Without escapes any bytes are hashed as they are.
                if (at > n || shape >> 1 > n - at) return 0;
                u64 h = c->value[3];
                for (u64 j = 0; j < shape >> 1; j++) h = (h ^ s[at + j]) * c->value[4];
                hash += h;
                size += shape >> 1;
                continue;
            }
            Str r = at && at <= n ? read_string(s, n, at - 1, c->value[3], c->value[4]) : (Str){0};
            // Only whole strings have a meaning outside of Vela.
            if (!r.end || r.end - at - 1 != shape >> 1 || (r.escapes && !(shape & 1))) return 0;
            hash += r.hash;
            size += r.size;
        }
        out = (const u64 *)bufferAt[0][5].p;
        if (out[0] != contents[5][0] + hash || out[1] != contents[5][1] + size) return BECAUSE("span totals differ from the grammar");
    } else if (!strcmp(name, "portableHashRun") || !strcmp(name, "portableHashSimple")) {
        int simple = name[12] == 'S';
        u64 h = c->value[2], i = p, count = 0;
        for (; i < n; i++) {
            u8 b = s[i];
            if (b == '\\' && simple && i + 1 < n && s[i + 1] && strchr("\"\\/bfnrt", s[i + 1])) {
                b = s[++i];
                b = b == 'b' ? 8 : b == 'f' ? 12 : b == 'n' ? 10 : b == 'r' ? 13 : b == 't' ? 9 : b;
                count++;
            } else if (b < 32 || b == '"' || b == '\\') break;
            h = (h ^ b) * c->value[3];
        }
        want[0] = h;
        want[1] = i;
        u64 *removed = (u64 *)bufferAt[0][4].p;
        if (simple && c->value[4] && removed[0] != contents[4][0] + count) return BECAUSE("counted %" PRIu64 " escapes, the grammar says %" PRIu64, removed[0] - contents[4][0], count);
    } else if (!strcmp(name, "hashEscaped")) {
        Str r = p && p <= n ? read_string(s, n, p - 1, c->value[3], c->value[4]) : (Str){0};
        if (!r.end || r.end - 1 != c->value[2]) return 0;
        want[0] = r.hash;
        want[1] = r.size;
    } else if (!strcmp(name, "portableUnescape") || !strcmp(name, "hashDecode")) {
        // The decoded bytes of a whole string, compared through their hash.
        Str r = p && p <= n ? read_string(s, n, p - 1, FNV, PRIME) : (Str){0};
        if (!r.end || r.end - 1 != c->value[2]) return 0;
        want[0] = c->value[4] + r.size;
        u64 h = FNV;
        for (u64 i = c->value[4]; i < want[0]; i++) h = (h ^ bufferAt[0][3].p[i]) * PRIME;
        if (h != r.hash) return BECAUSE("decoded bytes differ from the grammar");
    }
    if (want[0] == a->result[0] && want[1] == a->result[1]) return 0;
    return BECAUSE("both forms returned %" PRIu64 " %" PRIu64 ", the grammar says %" PRIu64 " %" PRIu64, a->result[0], a->result[1], want[0], want[1]);
}
static int openText; // the text breaks the contract of a string
static u64 openResults[COUNT];
static int fails(const Case *c, int fresh) {
    const u64 fills[] = {0, ~0ull, 0x5c5c5c5c5c5c5c5c, c->salt % 251, c->salt};
    stackFill = fills[c->salt / 8 % 5];
    // L takes a view, or one time in four an array, which is laid out as text.
    // Only a view can have a front that nothing maps.
    if (tok[c->entry][0][0] == 'L' && (unmapped || c->salt >> 43 & 3)) textHead = 0;
    if (fresh || !textHead) put_text(c);
    int bad = differs(c) || wrong(c);
    if (bad && openText && last[0].outcome != FAULT && last[0].outcome != HUNG && last[1].outcome != FAULT && last[1].outcome != HUNG && !last[0].clobbered && (isStream[c->entry] ? !strstr(reason, "wrote") && !strstr(reason, "changed") : !stray(c))) {
        if (!openResults[c->entry]++ && getenv("PROBE_OPEN")) { printf("open %s: %s\n  text=", entries[c->entry].name, reason); show(c->text, c->n < 400 ? c->n : 400); printf("\n"); }
        bad = 0;
    }
    if (!textHead) { textHead = 8; put_text(c); }
    return bad;
}

// Shorten a failing case. Positions shift with removed text.
static void shrink(Case *c) {
    static u8 copy[TEXT + 64];
    memcpy(copy, c->text, c->n);
    c->text = copy;
    for (size_t step = c->n; step; step /= 2) {
        for (size_t i = 0; i + step <= c->n;) {
            Case t = *c;
            static u8 trial[TEXT + 64];
            memcpy(trial, copy, i);
            memcpy(trial + i, copy + i + step, c->n - i - step);
            t.text = trial;
            t.n -= step;
            for (int a = 0; a < toks[c->entry]; a++) {
                char k = tok[c->entry][a][0];
                if ((k == 'P' || k == 'Q' || k == 'E') && t.value[a] <= TEXT && t.value[a] >= i + step) t.value[a] -= step;
            }
            if (fails(&t, 1) && last[0].outcome != HUNG) { memcpy(copy, trial, t.n); t.text = copy; *c = t; } else i += step;
        }
    }
}
static u64 failures, entryFailures[COUNT];
static int seeking;
static void report(Case *c, u64 seed, u64 index) {
    failures++;
    if (seeking) {
        printf("first %s after %" PRIu64 " calls, %" PRIu64 " of this function: %s\n", entries[c->entry].name, total, perEntry[c->entry], reason);
        fflush(stdout);
        exit(1);
    }
    int hung = last[0].outcome == HUNG || last[1].outcome == HUNG;
    if (hung) entryFailures[c->entry] += 100;
    if (entryFailures[c->entry]++ >= (hung ? 102 : 3)) return;
    Case s = *c;
    char first[sizeof reason];
    memcpy(first, reason, sizeof first);
    u64 before = notes;
    if (!hung) {
        shrink(&s);
        if (!fails(&s, 1)) { s = *c; memcpy(reason, first, sizeof first); }
    }
    notes = before;
    printf("FAIL %s seed=%" PRIu64 " doc=%" PRIu64 " mode=%d salt=%" PRIu64 "%s\n  %s\n  text=", entries[s.entry].name, seed, index, s.mode, s.salt,
           s.bent ? " hostile" : "", reason);
    show(s.text, s.n);
    printf("\n  layout %s =", entries[s.entry].layout);
    for (int i = 0; i < toks[s.entry]; i++) printf(" %" PRIu64, s.value[i]);
    if (s.keyLen) { printf(" key="); show(s.key, s.keyLen); }
    if (isStream[s.entry]) printf(" after %" PRIu64 " tokens, turns %" PRIu64 ", windows %" PRIu64, s.count[1], s.count[2], s.count[3]);
    for (int i = 0; i < toks[s.entry]; i++) {
        char k = tok[s.entry][i][0];
        if (k != 'S' && k != 'V' && k != 'X' && strcmp(tok[s.entry][i], "Oc")) continue;
        printf("\n  argument %d:", i);
        for (u64 j = 0; j < s.value[i] && j < 64; j++) printf(" %#" PRIx64, contents[i][j]);
    }
    printf("\n");
    fflush(stdout);
    // Put the original text back for the remaining calls of this document.
    put_text(c);
}

static int fits(char class, const u8 *s, size_t i) {
    int c = s[i], before = i ? s[i - 1] : 0;
    switch (class) {
    case '"': return c == '"';
    case '0': return (is_digit(c) || c == '-') && !is_digit(before) && before != '.';
    case '[': return c == '[';
    case '{': return c == '{';
    case 'w': return is_space(c);
    case 'a': return c == 't' || c == 'f' || c == 'n';
    case 'e': return before == '\\';
    case 'u': return before == 'u' && i > 1 && s[i - 2] == '\\';
    case 's': return before == '"';
    case 'v': return c && strchr("\"[{tfn-0123456789", c);
    }
    return 1;
}
static u64 position(char class, const u8 *s, size_t n) {
    if (!n) return 0;
    size_t from = chance(20) ? 0 : below(n);
    if (class && !chance(10)) for (size_t i = from; i < n && i < from + 400; i++) if (fits(class, s, i)) return i;
    return from;
}
// Spans of valid strings in the text, two words each.
static u64 make_spans(const u8 *s, size_t n, u64 *out, u64 most) {
    u64 k = 0;
    for (size_t i = below(4) ? 0 : below(n + 1); i < n && k + 2 <= most; i++) {
        if (s[i] != '"' || (chance(10) && n > 40)) continue;
        Str r = read_string(s, n, i, 0, 0);
        if (!r.end) continue;
        out[k++] = i + 1;
        out[k++] = (r.end - i - 2) << 1 | (r.escapes || chance(3));
        if (chance(90)) i = r.end - 1;
    }
    return k;
}
static u64 load64(const u8 *s, size_t n, size_t i) { u64 w = 0; for (size_t j = 0; j < 8 && i + j < n; j++) w |= (u64)s[i + j] << (8 * j); return w; }
// Describe the member prefixes of the object at i as portableLayout does.
static u64 make_plan(const u8 *s, size_t n, size_t i, u64 *out) {
    u64 k = 0;
    if (i >= n || s[i] != '{') return 0;
    for (size_t from = i; k < 120;) {
        size_t j = from;
        while (j < n && is_space(s[j])) j++;
        j++;
        while (j < n && is_space(s[j])) j++;
        Str key = read_string(s, n, j, FNV, PRIME);
        if (!key.end) break;
        u64 column = key.size == 1 ? s[j + 1] == 'n' ? 1 : s[j + 1] == 'p' ? 2 : s[j + 1] == 'x' ? 3 : 0 : 0;
        j = key.end;
        while (j < n && is_space(s[j])) j++;
        j++;
        while (j < n && is_space(s[j])) j++;
        u64 w = j - from, head = load64(s, n, from);
        if (w > 24 || j >= n) break;
        if (w < 8) head <<= 8 * (8 - w);
        if (w <= 6) out[k++] = w | column << 8 | head;
        else { out[k++] = w | column << 8; out[k++] = head; }
        if (w > 8) out[k++] = load64(s, n, j - 8);
        if (w > 16) out[k++] = load64(s, n, from + 8);
        static u64 discard[2 * TEXT + 8];
        Reader r = {.s = s, .n = n, .i = j, .tape = discard, .depth = 3};
        if (!value(&r)) break;
        from = r.i;
        while (r.i < n && is_space(s[r.i])) r.i++;
        if (r.i >= n || s[r.i] != ',') break;
    }
    return k;
}
// The state of a stream after a few portable steps, so that one damaged word
// meets otherwise consistent neighbours.
static void make_state(Case *c) {
    memset(contents[1], 0, 32 * 8);
    // Columns without room for one item, and a start inside the text.
    if (chance(10)) c->value[2 + below(3)] = below(2);
    if (chance(10)) contents[1][0] = position('v', c->text, c->n);
    if (!c->bent && !chance(20)) return;
    memset(contents[1], 0, 32 * 8);
    state_at(c, below(chance(50) ? 8 : 300), chance(50), 0, contents[1]);
    u64 *st = contents[1];
    if (chance(15)) {
        // Any depth, with containers that this text never opened.
        u64 d = chance(70) ? (chance(50) ? 62 : 125) + below(5) : below(129);
        u64 top = st[3] & 1;
        st[2] = d;
        st[3] = (rnd() & ~1ull) | top;
        st[4] = d > 64 ? rnd() : 0;
        if (d < 64) st[3] &= (1ull << d) - 1;
        else if (d > 64 && d < 128) st[4] &= (1ull << (d - 64)) - 1;
    }
    if (!c->bent) return;
    u64 d = st[2];
    switch (below(8)) {
    case 4: st[14] = 1; st[15] = c->n - st[0] + below(4) - 1; return;
    case 5: st[13 + below(3)] = below(4); st[14] = below(3); return;
    case 0: d = d < 128 && chance(50) ? d : d + below(8); if (d < 128) st[3 + d / 64] |= 1ull << (d % 64); return; // a kind above the depth
    case 1: st[1] = below(8); return;
    case 2: { int k = (int)below(3); st[10 + k] = c->value[2 + k] + below(4) - 2; return; }
    case 3: st[0] = c->n - 170 - below(12); return;
    default: break;
    }
    for (u64 k = 1 + below(3); k--;) {
        u64 i = below(16);
        contents[1][i] = i == 1 && chance(70) ? below(9) : i == 2 && chance(50) ? 126 + below(5) : chance(50) ? hostile(c->n) : hostile(c->value[2 + below(3)]);
    }
}
static u64 bend(const Case *c, u64 v, u64 n) { return c->bent && chance(45) ? hostile(n) : v; }
static void arguments(Case *c) {
    const u8 *s = c->text;
    const char (*t)[4] = tok[c->entry];
    u64 p = 0, spans = 0, at = below(4) ? 0 : below(40);
    Str token = {0};
    c->keyLen = 0;
    memset(c->value, 0, sizeof c->value);
    memset(c->count, 0, sizeof c->count);
    for (int i = 0; i < toks[c->entry]; i++) {
        u64 v = 0;
        int words = 1;
        switch (t[i][0]) {
        case 'P':
            v = position(t[i][1], s, c->n);
            if (i < 3) { p = v; token = t[i][1] == 's' ? read_string(s, c->n, p - 1, 0, 0) : read_string(s, c->n, p, 0, 0); }
            if (t[i][1] == 'i' && chance(20)) v |= 1ull << 63;
            v = bend(c, v, c->n);
            break;
        case 'Q': // The end of the string at P, or with Qe the offset of its last quote.
            v = token.end && chance(97) ? token.end - (t[i][1] == 'e') : position('"', s, c->n);
            v = bend(c, v, c->n);
            break;
        case 'E': {
            // The end of the value at P.
            static u64 discard[2 * TEXT + 8];
            Reader r = {.s = s, .n = c->n, .i = p, .tape = discard};
            v = p < c->n && value(&r) && chance(95) ? r.i : below(c->n + 1);
            v = bend(c, v, c->n);
            break; }
        case 'K': {
            // The bytes between two quotes, often damaged.
            size_t i0 = p < c->n ? p + 1 : 0, k = 0;
            while (i0 + k < c->n && s[i0 + k] != '"' && k < 1000) k++;
            memcpy(c->key, s + i0, k);
            c->keyLen = k;
            if (k && chance(20)) c->key[below(k)] ^= 1;
            if (k && chance(10)) c->keyLen = below(k);
            for (size_t j = 0; j < c->keyLen; j++) if (!c->key[j] || c->key[j] >= 0x80) c->key[j] = 'k';
            break; }
        case 'W': c->keyLen = (size_t)sprintf((char *)c->key, "%s", below(3) ? chance(50) ? "true" : "false" : "null"); break;
        case 'C': v = bend(c, p < c->n ? s[p] : below(256), 256); break;
        case 'D': v = bend(c, chance(70) ? below(4) : 120 + below(12), 128); break;
        case 'H': v = chance(50) ? FNV : word(); break;
        case 'F': v = chance(50) ? PRIME : word(); break;
        case 'N': // A length, or the count of words in the spans, the size of an encoding, a position.
            v = t[i][1] == 'u' ? spans : t[i][1] == 'a' ? at : t[i][1] == 'q' ? 2 : below(40);
            if (t[i][1] == 'q') for (size_t j = 0; j < c->n; j++) v += s[j] < 32 ? 6 : s[j] == '"' || s[j] == '\\' ? 2 : 1;
            at = t[i][1] == 'q' ? v + 16 : at;
            v = bend(c, v, t[i][1] == 'u' ? spans : t[i][1] == 'q' ? v : c->n);
            break;
        case 'M': v = bend(c, below(4), 3); break;
        case 'G': v = chance(20) ? (u64[]){1, 127, 128, 2047, 2048, 65535, 65536, 0x10ffff}[below(8)] : 1 + below(0x10ffff); v = bend(c, v, 0x10ffff); break;
        case 'R': v = 1 + below(3); if (c->bent && chance(20)) v = 0; break;
        case 'O':
            if (t[i][1] == 't') v = TOTALS;
            else if (t[i][1] == 'x') v = chance(50) ? 24 : 3 * below(70);
            else if (t[i][1] == 'p' || t[i][1] == 's') v = 3;
            else if (t[i][1] == 'c') v = entries[c->entry].name[0] == 'x' ? 3 : 1 + below(3);
            else if (t[i][1] == 'l') v = chance(90) ? 201 : below(210);
            else if (t[i][1] == '2') v = 2 + below(2);
            else if (t[i][1] == 'e') v = chance(80) ? c->n + 1 + below(3) : below(c->n + 3);
            else if (t[i][1] == 'k') v = 2 + below(chance(70) ? 12 : 300);
            else if (t[i][1] == 'n') v = 1 + below(chance(70) ? 12 : 300);
            else v = chance(40) ? 257 : below(chance(80) ? 40 : 300);
            if (c->bent && chance(40) && entries[c->entry].name[0] != 'x') v = below(chance(70) ? 4 : 40);
            break;
        case 'S':
            spans = make_spans(s, c->n, contents[i], chance(50) ? 2 * below(20) : WORDS - 8);
            v = spans + (chance(50) ? 0 : below(5));
            if (c->bent && spans) for (u64 k = 1 + below(3); k--;) contents[i][below(spans)] = chance(30) ? hostile(c->n) << 1 | below(2) : hostile(c->n);
            words = 0;
            break;
        case 'X': v = c->bent && chance(15) ? below(18) : t[i][1] == 'b' ? 17 : 16; words = 0; break;
        case 'V':
            v = c->count[i] = make_plan(s, c->n, p, contents[i]);
            if (c->bent && v) for (u64 k = 1 + below(3); k--;) contents[i][below(v)] = chance(50) ? hostile(c->n) : contents[i][below(v)] ^ 1ull << below(64);
            if (c->bent && chance(20)) c->count[i] = below(v + 1);
            words = 0;
            break;
        case 'Y': v = below(chance(70) ? 64 : 4096); c->count[i] = chance(20) ? v : below(v + 1); break;
        case 'Z':
            v = t[i][1] == 'u' ? at + token.size + (chance(50) ? 0 : below(30)) : t[i][1] == 'x' ? at : 4 + below(8);
            if (c->bent && chance(50)) v = chance(50) ? below(v + 1) : below(20);
            break;
        }
        u64 most = is_bytes(t[i][0]) ? 8 * (WORDS - 8) : WORDS - 8;
        if (is_buffer(t[i][0])) {
            if (v > most) { v = most; c->bent = 1; }
            if (words) for (u64 j = 0; j < (is_bytes(t[i][0]) ? v / 8 + 1 : v); j++) contents[i][j] = mix(c->salt + j);
            // A cursor into the buffer before it.
            if (t[i][0] == 'O' && t[i][1] == 'c') contents[i][0] = bend(c, chance(50) ? 0 : 3 * below(c->value[i - 1] / 3 + 1), c->value[i - 1]);
        }
        c->value[i] = v;
    }
    if (isStream[c->entry]) {
        make_state(c);
        // The reader must neither use nor change the word of its caller.
        // json.streamBytes counts the bytes that it has checked in it.
        if (c->value[1] > 16) contents[1][16] = strcmp(entries[c->entry].name, "streamBytes") ? c->salt : c->bent && !binary ? hostile(c->n) : 0;
        c->count[1] = chance(50) ? 0 : below(chance(50) ? 6 : 200);
        c->count[2] = below(3);
        c->count[3] = chance(40) ? rnd() >> 1 | 1 : 0;
    }
}

static u64 rounds = 48;
static unsigned bentShare = 25;
static void fuzz_document(u64 seed, u64 index, int only) {
    make_document(seed, index);
    Case c = {.text = doc, .n = docLen};
    c.mode = chance(50) ? AT_END : chance(50) ? AT_START : INSIDE;
    c.salt = rnd();
    put_text(&c);
    for (u64 k = 0; k < rounds; k++) {
        // Half of the calls go to functions that have a kernel of their own.
        c.entry = only >= 0 ? only : (int)below(COUNT);
        if (only < 0 && chance(50)) for (int i = 0; i < COUNT && !entries[c.entry].hooked; i++) c.entry = (c.entry + 1) % COUNT;
        const char *layout = entries[c.entry].layout;
        if (entryFailures[c.entry] > 200 || (binary && layout[0] != 'B' && strcmp(entries[c.entry].name, "streamBytes") && strcmp(entries[c.entry].name, "hashSpansBytes") && strcmp(entries[c.entry].name, "x_utf8"))) continue;
        if (strstr(layout, "Oe") && c.n > WORDS - 16) continue;
        // Whole-document functions need only one call for each text.
        if (strstr(layout, "Oe") || entries[c.entry].name[0] == 'x') if (only < 0 && k > 8 && !chance(15)) continue;
        c.bent = entries[c.entry].name[0] != 'x' && chance(bentShare);
        arguments(&c);
        if (fails(&c, 0)) report(&c, seed, index);
    }
}

// A crash that the handlers cannot catch ends one child. The parent names
// the document and continues after it.
static int fuzz(u64 seed, u64 first, u64 count, int only) {
    struct Shared { volatile u64 index, calls[COUNT], stops[COUNT], notes, bent, failures; } *shared =
        mmap(NULL, sizeof *shared, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANON, -1, 0);
    u64 next = first;
    int lost = 0;
    while (next < first + count && lost < 20) {
        fflush(stdout);
        pid_t pid = fork();
        if (!pid) {
            parent = getppid();
            handlers();
            for (u64 i = next; i < first + count; i++) {
                shared->index = i;
                fuzz_document(seed, i, only);
                if ((i & 63) == 63 || i + 1 == first + count) {
                    for (int j = 0; j < COUNT; j++) {
                        shared->calls[j] += perEntry[j];
                        shared->stops[j] += stopsPer[j];
                        perEntry[j] = stopsPer[j] = 0;
                    }
                    shared->notes += notes;
                    shared->failures += failures;
                    shared->bent += bentCalls;
                    notes = failures = bentCalls = 0;
                }
            }
            fflush(stdout);
            kill(getpid(), SIGUSR1); // _exit belongs to the Vela runtime here
        }
        int status;
        // Waiting takes no CPU time, so on_tick does not look here.
        for (pid_t ended = 0; ended != pid; ended = waitpid(pid, &status, WNOHANG)) {
            if (parent && getppid() != parent) { kill(pid, SIGKILL); return 1; }
            usleep(20000);
        }
        if (WIFSIGNALED(status) && WTERMSIG(status) == SIGUSR1) break;
        printf("FAIL process seed=%" PRIu64 " doc=%" PRIu64 " ended with status %#x\n", seed, shared->index, status);
        shared->failures++;
        lost++;
        next = shared->index + 1;
    }
    u64 calls = 0;
    for (int j = 0; j < COUNT; j++) { calls += shared->calls[j]; printf("calls %s %" PRIu64 " stopped %" PRIu64 "\n", entries[j].name, shared->calls[j], shared->stops[j]); }
    printf("total documents=%" PRIu64 " calls=%" PRIu64 " hostile=%" PRIu64 " scratch=%" PRIu64 " failures=%" PRIu64 "\n", count, calls, shared->bent, shared->notes, shared->failures);
    fflush(stdout);
    return shared->failures != 0;
}

// Every length up to 70 and every position of each special byte in each
// filler, with the end of the text against a guard page.
// Long texts, since a kernel leaves the end of a text to the portable body:
// every ASCII byte in every place, then hex digits and their neighbours.
static u64 preset[16], cut;
static void stream_case(int entry, size_t n) {
    docLen = n;
    Case c = {.text = doc, .n = n, .mode = (int)(rnd() % 3), .salt = rnd(), .entry = entry};
    c.value[1] = tok[entry][1][1] == 'b' ? 17 : 16;
    c.value[2] = c.value[3] = 2 + below(40);
    c.value[4] = 1 + below(20);
    c.count[2] = below(2);
    c.count[3] = cut;
    memcpy(contents[1], preset, 128);
    put_text(&c);
    if (fails(&c, 0)) report(&c, 0, n);
}
// Every length of the state and the columns around the smallest ones.
static void stream_lengths(int entry) {
    for (int size = 400; size <= 6000; size += 5600) for (u64 words = 0; words < 19; words++) for (u64 kinds = 0; kinds < 4 * 4 * 3; kinds++) for (int mode = 0; mode < 3; mode++) {
        state = mix(words * 1000 + kinds * 10 + (u64)mode + (u64)size * 100000);
        size_t k = (size_t)sprintf((char *)doc, "[0");
        while (k < (size_t)size) k += (size_t)sprintf((char *)doc + k, "%s", (const char *[]){",1", ",\"a\\n\"", ",{\"k\":2.5}", ",[]"}[below(4)]);
        doc[k++] = ']';
        docLen = k;
        Case c = {.text = doc, .n = k, .mode = mode, .salt = rnd(), .entry = entry};
        c.value[1] = words;
        c.value[2] = kinds % 4;
        c.value[3] = kinds / 4 % 4;
        c.value[4] = kinds / 16;
        memset(contents[1], 0, 17 * 8);
        put_text(&c);
        if (fails(&c, 0)) report(&c, 0, k);
    }
}
// Every depth near a word boundary with every single container kind.
static void stream_states(int entry) {
    static const u8 depths[] = {0, 1, 2, 3, 62, 63, 64, 65, 66, 126, 127, 128, 129};
    static const char *const texts[] = {",1", ",\"q\":1", "1,", "\"q\":1,"};
    for (size_t t = 0; t < 4; t++) for (size_t i = 0; i < sizeof depths; i++) for (int at = 0; at < 8; at++) for (int bit = -1; bit < 128; bit++) for (int top = 0; top < 2; top++) {
        state = mix(t * 7 + i * 1000003 + (u64)at * 1009 + (u64)(bit + 1) * 31 + (u64)top);
        size_t k = 0;
        while (k < 300) k += (size_t)sprintf((char *)doc + k, "%s", texts[t]);
        memset(preset, 0, sizeof preset);
        preset[1] = (u64)at;
        preset[2] = depths[i];
        preset[3] = (u64)top;
        if (bit >= 0) preset[3 + bit / 64] |= 1ull << (bit % 64);
        stream_case(entry, k);
    }
    memset(preset, 0, sizeof preset);
}
// Two windows with the cut at every byte of every kind of token. Long tokens
// reach back into the part of a window that a kernel reads itself.
static void stream_cuts(int entry) {
    static const char *const items[] = {
        "-120.5e-17", "0", "-0.25E+2", "1234567890123456", "98765432109876543210", "true", "false", "null", "[]", "{}", "\"\"",
        "\"a\\n\\\\b\\\"c\\/\"", "\"\\u00e9\\u4eac\"", "\"\\ud83d\\ude00\\ud83D\\uDE00x\"", "\"\xc3\xa9\xe4\xba\xac\xf0\x9f\x98\x80\"",
        "{ \"a\\t\" : 1 , \"\\ud83d\\ude00\"\n:\n[ 1 , -2 ] }", "[[1,2],[3.5,\"x\"],{\"k\":{}}]"};
    static const size_t pads[] = {0, 60, 130, 260};
    for (size_t i = 0; i < sizeof items / sizeof *items; i++) for (int object = 0; object < 2; object++) for (int before = 0; before < 2; before++)
        for (size_t pad = 0; pad < 4; pad++) for (int after = 0; after < 2; after++) {
            size_t k = 0, from;
            doc[k++] = object ? '{' : '[';
            for (int j = 0; j < (before ? 60 : 1); j++) k += (size_t)sprintf((char *)doc + k, object ? "\"q\":%d," : "%d,", j);
            from = k;
            if (object) {
                doc[k++] = '"';
                memset(doc + k, 'k', pads[pad]);
                k += pads[pad];
                k += (size_t)sprintf((char *)doc + k, "\\n\" : ");
            }
            const char *item = items[i];
            if (*item == '"' || is_digit(*item)) {
                // Stretch the token itself.
                doc[k++] = (u8)*item;
                if (*item == '"' || *item != '0') { memset(doc + k, *item == '"' ? 's' : '7', pads[pad]); k += pads[pad]; }
                item++;
            }
            k += (size_t)sprintf((char *)doc + k, "%s", item);
            size_t to = k;
            if (after) for (int j = 0; j < 90; j++) k += (size_t)sprintf((char *)doc + k, object ? ",\"w\":%d" : " ,%d", j);
            doc[k++] = object ? '}' : ']';
            for (size_t at = from; at <= to + 1 && at < k; at++) {
                state = mix(at + 1009 * i + 31 * pad);
                cut = 1ull << 63 | at;
                stream_case(entry, k);
            }
        }
    cut = 0;
}
// Pairs of numbers, containers that close into the other kind, and escapes
// at every offset of a block and of the kernel's window of 2 KB.
// Coefficients and powers of ten whose value lies next to the middle of two
// neighbours: all below 10^19 within 2^-121 of one, apart from exact ties,
// some that need the whole error bound of a 64-bit product, and for each high
// word of the kernel's table of powers two that read wrongly if it is one off.
static const struct { u64 w; int q; } middles[] = {
    {272104041512242479u, 200}, {544208083024484958u, 200}, {792644927852378159u, 79}, {899810892172646163u, 283},
    {988604177511166241u, -347}, {1088416166048969916u, 200}, {1360520207561212395u, 199}, {1585289855704756318u, 79},
    {1799621784345292326u, 283}, {1859887555230199653u, 158}, {1904728290585697353u, 199}, {1977208355022332482u, -347},
    {2176832332097939832u, 200}, {2377934783557134477u, 78}, {2721040415122424790u, 199}, {3007273377140036463u, 209},
    {3140220177380599931u, 307}, {3170579711409512636u, 79}, {3507665085003296281u, -73}, {3599243568690584652u, 283},
    {3719775110460399306u, 158}, {3809456581171394706u, 199}, {3954416710044664964u, -347}, {3963224639261890795u, 78},
    {4353664664195879664u, 200}, {4499054460863230815u, 282}, {4755869567114268954u, 78}, {4943020887555831205u, -348},
    {5442080830244849580u, 199}, {5529436763613147623u, 138}, {6012387399222131223u, 318}, {6014546754280072926u, 209},
    {6280440354761199862u, 307}, {6341159422819025272u, 79}, {6536997556035455193u, -184}, {6802601037806061975u, 198},
    {7015330170006592562u, -73}, {7120190517612959703u, 120}, {7198487137381169304u, 283}, {7322325862592278999u, 74},
    {7439550220920798612u, 158}, {7555784487484408317u, 227}, {7618913162342789412u, 199}, {7908833420089329928u, -347},
    {7926449278523781590u, 78}, {8531063483820583261u, 195}, {8643988913946659879u, 115}, {8707329328391759328u, 200},
    {8998108921726461630u, 282}, {9299437776150998265u, 157}, {9511739134228537908u, 78}, {9523641452928486765u, 198},
    {9886041775111662410u, -348}, {9400422815642311390u, -140}, {9458173934489818147u, -137}, {9839286450005068942u, -134},
    {9639173126029523462u, -131}, {9358807596605820259u, -227}, {9610200710704179010u, -227}, {9436143628383076370u, -252},
    {9984681535470180439u, -249}, {9532347821514280373u, -246}, {9986399569094291315u, -243}, {9447916336063833262u, 93},
    {4611036414195777990u, -326}, {8563696989931656527u, -323}, {9049150863863727845u, -311}, {5261466413365012882u, -309},
    {5642381207798613142u, -301}, {4763785906219538211u, -298}, {8478327128629890230u, -288}, {4281068505992061509u, -285},
    {7558451956938444856u, -270}, {7311942435656448061u, -257}, {9551154598874121708u, -256}, {8308587421042714936u, -248},
    {8604219334000303789u, -233}, {8040641094749919985u, -225}, {9598502309718589211u, -218}, {9952050002930394559u, -209},
    {6285997654543816699u, -194}, {7841146514574595173u, -193}, {8987849328989836499u, -191}, {6741573444851012215u, -186},
    {8349167514985247142u, -171}, {6339416297633258896u, -164}, {8623178578200033138u, -148}, {8372350658248261866u, -151},
    {8951297985079858322u, -139}, {8361181055162539057u, -143}, {8944767486330668295u, -122}, {2963152397128970570u, -122},
    {8455192147702632037u, -106}, {8610969359072570353u, -98}, {8296969777422355304u, -94}, {6291298042614148827u, -95},
    {8772272875208985976u, -75}, {6196051112711665913u, -72}, {7256445900382639815u, -63}, {6368370230962201674u, -52},
    {8953232314347625464u, -42}, {8896465936351864769u, -35}, {7017874075212197688u, -24}, {8974983052429667992u, -21},
    {8475596278587141423u, -13}, {7353144090962115297u, -14}, {6475341199364050004u, 12}, {7616684161213887257u, 4},
    {8586876024626777611u, 18}, {7080389833965972442u, 27}, {7343697546668569417u, 40}, {8328108301311053246u, 40},
    {9461699564833135103u, 54}, {8436338814999231422u, 61}, {4051506300286314818u, 67}, {9556493918494021749u, 64},
    {7186759645520342885u, 90}, {5231502217352123818u, 90}, {8618815832299983492u, 111}, {9038435765295149952u, 106},
    {5702003752097211832u, 116}, {5758689585889114416u, 120}, {9886627783654071813u, 138}, {9596370264964778117u, 132},
    {6195990334543158719u, 152}, {4682942052598891372u, 151}, {7531678638261027258u, 173}, {9908257078656836317u, 170},
    {8388309530494191262u, 183}, {4645641671057821320u, 190}, {9893602012977104127u, 192}, {2835114130444575848u, 201},
    {4741371254521311911u, 212}, {4338825694204897532u, 209}, {6408042236187204576u, 235}, {8561782846249788623u, 226},
    {7231041301770691238u, 252}, {8338199794826285463u, 255}, {9739018408359103333u, 262}, {5545896770392289182u, 267},
    {8184660024677330608u, 276}, {7808087808217028419u, 272}, {3300747027458419214u, 288}, {7607034784182209381u, 288},
    {9304860492619581886u, -79}, {7152336323644744769u, 145}, {3877237563197964777u, 82}, {8296770813030219777u, -238},
    {7747120508765278440u, 195}, {6057465120486461674u, -13}, {7147381183776426733u, 100}, {5676253994777159001u, -76},
    {6566958816400073110u, 261}, {9659701178426807191u, -299}, {8192754535582977286u, -138}, {5400125873416214692u, 38},
    {5245656510977738441u, -121}, {6404772972583417454u, -105}, {5264614209371177267u, -200}, {6348708931833179626u, -184},
    {6774918735855079152u, 121}, {8788732041211323399u, 73}, {8667697163024322637u, -38}, {9101717388112766578u, -38},
    {8716756565730128294u, -165}, {8939435652993965396u, -117}, {9840781563938288125u, -4}, {6913492093875324375u, -4},
    {8159889457220160761u, -99}, {9068353742498493353u, -19}, {8691358206585649089u, 238}, {8114304011017528374u, -210},
    {9042065893587628224u, -129}, {6176155775817676393u, 31}};
// Write a number of any kind and return its length.
// The pair macro takes up to 22 digits. No test fails if it takes 23: with 18
// to 23 places, exact fractions gave the right double for its division in
// 360,000 cases beside a middle, though 10^23 itself is not a double.
static size_t any_number(char *out) {
    char digits[40];
    int n, q, kind = (int)below(8);
    if (kind < 3) {
        size_t i = below(sizeof middles / sizeof *middles);
        n = sprintf(digits, "%" PRIu64, middles[i].w + below(3) % 2);
        q = middles[i].q;
    } else if (kind == 3) { // 54 bits with the last one set, a tie if the power is small
        static const u64 five[] = {1, 5, 25, 125, 625};
        int down = (int)below(5);
        n = sprintf(digits, "%" PRIu64, ((1ull << 53 | (rnd() >> 11) | 1) * five[down] / (down == 4 ? 2 : 1)));
        q = -down;
    } else if (kind == 4) {
        return (size_t)sprintf(out, "%s%" PRIu64, chance(30) ? "-" : "", below(2000));
    } else {
        n = 1 + (int)below(kind == 5 ? 25 : 18);
        for (int i = 0; i < n; i++) digits[i] = (char)('0' + (chance(85) ? below(10) : chance(50) ? 0 : 9));
        if (digits[0] == '0' && n > 1) digits[0] = '7';
        q = kind == 5 ? (int)below(801) - 400 : (int)below(30) - 25;
    }
    size_t k = 0;
    if (chance(30)) out[k++] = '-';
    int point = chance(40) ? n : chance(50) ? 1 : (int)below((u64)n + 12) - 11;
    if (kind == 6 && q <= 0) point = n + q; // no exponent
    if (point <= 0 && point > -26) {
        out[k++] = '0'; out[k++] = '.';
        for (int i = point; i < 0; i++) out[k++] = '0';
        memcpy(out + k, digits, (size_t)n); k += (size_t)n;
    } else {
        if (point > n || point <= 0) point = n;
        for (int i = 0; i < n; i++) { if (i == point) out[k++] = '.'; out[k++] = digits[i]; }
    }
    q += n - point;
    if (q || chance(10)) k += (size_t)sprintf(out + k, "%c%s%s%d", chance(50) ? 'e' : 'E', q < 0 ? "-" : chance(30) ? "+" : "", chance(10) ? "00" : "", q < 0 ? -q : q);
    return k;
}
// Arrays of numbers, flat or in rows of one to four, with the same gap behind
// every comma. One item or one gap may differ.
static void stream_arrays(int entry) {
    static const char *const odd[] = {"", "-", "01", "-01", "1.", ".5", "1e", "1e+", "1.5.5", "1e5e5", "+1", "1x", "\"1\"", "null", "[]", "{}", "[1]", "1 2", "1e400", "1.7976931348623157e308", "1.7976931348623159e308", "-1.7976931348623159e308", "2e308", "-3.5e308", "17976931348623158079e289", "9999999999999999999e290",
        "2.2250738585072014e-308", "2.2250738585072011e-308", "-4.9e-324", "2e-324", "1e-400", "0e400", "-0e-999", "1:2", "1]", "1}", "nul", "/", ":"};
    for (int round = 0; round < 24000; round++) {
        state = mix((u64)round + 77777);
        int row = (int)below(5), rows = row ? 1 + (int)below(14) : 1, flat = row ? row : (int)below(60);
        int total = rows * flat, at = chance(45) && total ? (int)below((u64)total) : -1, plain = chance(50);
        int gap = chance(50) ? 0 : (int)below(14), wide = chance(50) ? 0 : (int)below(10), other = chance(25) && total ? (int)below((u64)total) : -1;
        int line = chance(25);
        size_t k = (size_t)sprintf((char *)doc, "%*s%s", (int)below(70), "", row ? "[" : "");
        size_t first = k;
        for (int r = 0, item = 0; r < rows; r++) {
            if (r) { doc[k++] = ','; if (line) doc[k++] = '\n'; memset(doc + k, ' ', (size_t)wide); k += (size_t)wide; }
            doc[k++] = '[';
            for (int i = 0; i < flat; i++, item++) {
                if (i) { doc[k++] = ','; if (line && gap) doc[k++] = '\n'; size_t g = (size_t)gap + (item == other ? 1 + below(3) : 0); memset(doc + k, item == other && chance(20) ? '\t' : ' ', g); k += g; }
                if (item == at && chance(50)) k += (size_t)sprintf((char *)doc + k, "%s", odd[below(sizeof odd / sizeof *odd)]);
                else if (item == at || !plain) k += any_number((char *)doc + k);
                else k += (size_t)sprintf((char *)doc + k, "%s%d.%0*d", chance(30) ? "-" : "", (int)below(200), 1 + (int)below(15), (int)below(9));
                if (item == other && chance(30)) doc[k++] = ' ';
            }
            doc[k++] = ']';
        }
        size_t last = k;
        if (row) doc[k++] = ']';
        // Another byte in place of a bracket or comma.
        if (chance(30)) for (int tries = 0; tries < 60; tries++) {
            size_t j = first + below(last - first);
            if (!strchr("[],", doc[j]) || !doc[j]) continue;
            doc[j] = (u8)"[]{},: x\"1-\\"[below(12)];
            break;
        }
        // The kernel leaves the last 176 bytes to the body.
        if (chance(80)) { memset(doc + k, ' ', 200); k += 200; }
        stream_case(entry, k);
        if (round % 12) continue;
        for (size_t c = first + !first; c <= last && c < first + 400; c++) { cut = 1ull << 63 | c; stream_case(entry, k); }
        cut = 0;
    }
}
static void stream_shapes(int entry) {
    static const char *const numbers[] = {
        "1", "0", "-0", "-1.5", "65.613616999999977", "-120.5e-17", "1E+5", "0.000001", "12345678901234567", "123456789012345678",
        "1234567890123456789", "-9223372036854775808", "18446744073709551615", "98765432109876543210", "1.234567890123456789012345", "-0.1234567890123456789012",
        "1234567890123456789012345", "9007199254740993", "1.7976931348623157e308", "01", "-01", "00.5", "1.", ".5", "-", "1e", "1e400", "+1", "1.5.5", "--1", "1x", ""};
    enum { MANY = sizeof numbers / sizeof *numbers };
    static const char *const gaps[] = {"[%s,%s]", "[%s, %s]", "[ %s ,%s ]", "[%s,%s", "[%s,%s,7]", "[%s,%s}", "[%s:%s]", "[%s,%s],"};
    static u8 tail[600];
    size_t t = 0;
    while (t < 320) t += (size_t)sprintf((char *)tail + t, ",[%zu,-2.25]", t);
    tail[t++] = ']';
    for (int a = 0; a < MANY; a++) for (int b = 0; b < MANY; b++) for (int g = 0; g < 8; g++) {
        state = mix((u64)a * 64 + (u64)b * 4096 + (u64)g);
        // The pair between two ordinary ones, or as the first.
        size_t k = (size_t)sprintf((char *)doc, "[%*s", (int)below(70), "");
        if (chance(70)) k += (size_t)sprintf((char *)doc + k, "[1,2],");
        size_t from = k;
        k += (size_t)sprintf((char *)doc + k, gaps[g], numbers[a], numbers[b]);
        size_t to = k;
        memcpy(doc + k, tail, t);
        k += t;
        stream_case(entry, k);
        // Cut a few of them everywhere, and with the cut close to the end.
        if (g < 2 && (a * 7 + b) % 5 == 0) for (int close = 0; close < 2; close++) for (size_t at = from; at <= to + 1; at++) {
            cut = 1ull << 63 | at;
            stream_case(entry, close ? to + 12 : k);
        }
        cut = 0;
    }
    static const char *const closes[] = {
        "{\"a\":[1,2]}", "{\"a\":[{}]}", "[{\"a\":1}]", "[{\"a\":[]}]", "{\"a\":{\"b\":[[],{}]}}", "[[{}],[[]]]", "{\"a\":[{\"b\":[1]}],\"c\":{}}",
        "{\"a\":[1,2}]", "[{\"a\":1]}", "{\"a\":[{]}}", "[{}}", "[[]}", "{\"a\":{}]", "{\"a\":\"b\"]", "[\"b\"}", "[true}", "{\"a\":null]"};
    for (size_t i = 0; i < sizeof closes / sizeof *closes; i++) for (size_t j = 0; j < sizeof closes / sizeof *closes; j++) for (int object = 0; object < 2; object++)
        for (int shift = 0; shift < 66; shift++) {
            state = mix(i * 4096 + j * 64 + (u64)shift);
            size_t k = (size_t)sprintf((char *)doc, object ? "{%*s\"p\":%s%s\"q\":%s%s" : "[%*s%s%s%s%s", shift, "", closes[i], chance(50) ? "," : " ,\n", closes[j], chance(50) ? "" : "  ");
            for (int m = 0; m < 50; m++) k += (size_t)sprintf((char *)doc + k, object ? ",\"r\":%d" : ",%d", m);
            doc[k++] = object ? '}' : ']';
            stream_case(entry, k);
        }
    static const char *const escapes[] = {"\\n", "\\\\", "\\\"", "\\u00e9", "\\ud83d\\ude00", "\\\\\\\\\\\"", "\\ud83d", "\\x", "\\", "\x1f", "\\u12g4",
        // A class table may hold control bytes and backslashes as one kind.
        "\x01\\\"", "\\\x01", "\\\t\"", "\t\\\"", "\\\\\x01\\", "\x02\\\\\"", "\\\x1f\\\"", "\x01\x01\\\"", "\n\\\\\"", "\x7f\\\"", "\\\x7f",
        // Letters of escapes with other high bits.
        "\\\xdc\x80", "\\\xe2\x82\xac", "\\\xe6\x80\x80", "\\\xee\x80\x80", "\\\xf2\x80\x80\x80", "\\\xf4\x80\x80\x80"};
    for (size_t i = 0; i < sizeof escapes / sizeof *escapes; i++) for (size_t shift = 0; shift < 2200; shift++) {
        // Blocks of 64 bytes start at any offset, windows after 2048.
        if (shift > 140 && shift < 1900 && shift % 64 > 2 && shift % 64 < 50) continue;
        state = mix(shift * 16 + i);
        int key = chance(30);
        size_t k = (size_t)sprintf((char *)doc, key ? "{\"" : "[\"");
        memset(doc + k, 's', shift);
        k += shift;
        k += (size_t)sprintf((char *)doc + k, "%s%s\"%s", escapes[i], chance(50) ? "" : escapes[below(6)], key ? ":0" : "");
        if (chance(20)) { u8 *quote = doc + 1; *quote = (u8)"\x01\\\x1f"[below(3)]; }
        for (int m = 0; m < 70; m++) k += (size_t)sprintf((char *)doc + k, key ? ",\"r\":%d" : ",%d", m);
        doc[k++] = key ? '}' : ']';
        stream_case(entry, k);
        if (shift % 3) continue;
        // The same with the end of a window inside the escape.
        for (size_t at = shift + 2; at < shift + 15; at++) { cut = 1ull << 63 | at; stream_case(entry, k); }
        cut = 0;
    }
}
// Bytes that fit nowhere outside of strings, in front of a token or behind it.
static void stream_strays(int entry) {
    static const char *const strays[] = {"\\", "\x01", "\x1f", "\\\"", "\x01\"", "\x01\\\"", "\\\x01\"", "\\\\", "\\\\\"", "\x7f", "\x0b", "\x0c\"", "\"", "\t\\", "\n\x01"};
    static const char *const tokens[] = {"\"a\\n\"", "12", "true", "[]", "{}", "\"b\"", "-1.5e3"};
    for (size_t i = 0; i < sizeof strays / sizeof *strays; i++) for (size_t shift = 0; shift < 200; shift++) for (int behind = 0; behind < 2; behind++) {
        state = mix(shift * 64 + i * 2 + (u64)behind + 31337);
        size_t many = chance(30) ? 400 : below(3), k = 0;
        doc[k++] = '[';
        for (size_t m = 0; m < many; m++) k += (size_t)sprintf((char *)doc + k, "%s,", chance(50) ? "\"\\\\\"" : tokens[below(7)]);
        memset(doc + k, ' ', shift);
        k += shift;
        const char *token = tokens[below(7)];
        k += (size_t)sprintf((char *)doc + k, "%s%s", behind ? token : strays[i], behind ? strays[i] : token);
        for (int m = 0; m < 50; m++) k += (size_t)sprintf((char *)doc + k, ",%s", tokens[below(7)]);
        doc[k++] = ']';
        if (chance(30)) cut = 1ull << 63 | (1 + below(k - 1));
        stream_case(entry, k);
        cut = 0;
    }
}
// Strings of many escapes, good and bad ones, in long documents and windows.
static size_t some_escape(size_t k, int kind);
static void stream_escapes(int entry) {
    static const char *const bad[] = {
        "\\u0000", "\\ud83d\\u0000", "\\udc00", "\\udfff\\ud800", "\\ud83dx", "\\ud83d\\u0041", "\\ud83d\\ud83d", "\\ud83d\\ue000", "\\ud83d\\udbff",
        "\\ud83d\\n", "\\ud83d\\\"", "\\ud83dxude00", "\\ud83d\\xde00", "\\ud83d\\Ude00", "\\ud83d \\ude00", "\\ud83d\\ude0", "\\ud83d\\udeg0",
        "\\u000", "\\u00", "\\u", "\\U0041", "\\u 041", "\\u+041", "\\u004G", "\\u004`", "\\u004@", "\\u004/", "\\u004:", "\\u\xc3\xa9\x34\x31", "\\0", "\\'"};
    enum { BAD = sizeof bad / sizeof *bad, FIXED = BAD * 2 * 300 };
    for (u64 i = 0; i < FIXED + 12000; i++) {
        state = mix(i + 424242);
        // First each bad one at any offset, as the first and behind others.
        int fixed = i < FIXED, dense = fixed ? (int)(i / BAD % 2) : chance(50);
        size_t k = 0, strings = fixed ? 1 : 1 + below(40), wrong = fixed ? 0 : chance(50) ? below(strings) : ~0ull;
        doc[k++] = '[';
        for (size_t m = fixed ? 0 : below(300); m--;) k += (size_t)sprintf((char *)doc + k, "7,");
        for (size_t j = 0; j < strings; j++) {
            doc[k++] = '"';
            size_t fill = fixed ? (size_t)(i / (BAD * 2)) : below(chance(70) ? 12 : 200);
            if (dense) for (size_t m = fill / 2; m--;) { memcpy(doc + k, "\\n", 2); k += 2; }
            else { memset(doc + k, 's', fill); k += fill; }
            if (!fixed) for (size_t m = below(30); m--;) { if (chance(60)) k = some_escape(k, (int)below(5)); else doc[k++] = (u8)('a' + below(26)); }
            if (j == wrong) k += (size_t)sprintf((char *)doc + k, "%s", bad[fixed ? i % BAD : below(BAD)]);
            if (chance(50)) doc[k++] = 'e';
            doc[k++] = '"';
            doc[k++] = ',';
        }
        for (int m = 0; m < 60; m++) k += (size_t)sprintf((char *)doc + k, "%d,", m);
        doc[k - 1] = ']';
        if (chance(30)) cut = 1ull << 63 | (1 + below(k - 1));
        stream_case(entry, k);
        cut = 0;
    }
}
// Long strings over several windows of 2048 bytes. A kernel can pass over
// blocks of 64 bytes without a token once a window had many of them. First
// put each piece at every offset around the edges of the next windows, then
// any mixture of long strings, pieces and stretches of short tokens.
static void stream_stretches(int entry) {
    static const char *const pieces[] = {
        "\\n", "\\\\", "\\\"", "\\\\\\\"", "\\u00e9", "\\ud83d\\ude00", "\",\"", "\",1,\"", "\",[],{\"k\":2},\"", "\" , \"", "\",\"\",\"", "\\\\\",\"", "\\\"\",\"",
        "\xc3\xa9", "\xf0\x9f\x98\x80", "\x7f", "\x01", "\x1f", "\n", "\t\\n", "\\n\x01", "\\", "\\q", "\\\x01", "\x01\\\"", "\"", "\"\"", "\",", "\"x", "\",,\"", "\":\"", "\",01,\"", "\"]",
        "\\u0000", "\\ud83d", "\\ude00", "\\ud83d\\u0041", "\\u12g4"};
    static const int edges[] = {2040, 3000, 4032, 4092, 6140};
    enum { PIECES = sizeof pieces / sizeof *pieces, EDGES = sizeof edges / sizeof *edges, AROUND = 76, FIXED = PIECES * EDGES * AROUND };
    // An escape at the edge of a block, whole blocks of plain text, and then
    // something right at the start of a block: the escape must not reach it.
    static const char *const first[] = {"\\n", "\\\\", "\\\"", "\\u0041", "\\\\\\n"};
    static const char *const second[] = {"\"", "\\n", "\\\\", "\\\"", "\x01", "\",\"", "\\q", "n"};
    static const int gaps[] = {1, 2, 3, 8, 20, 31, 32, 33, 40};
    for (int i = 0; i < 5 * 8 * 9 * 9 * 12; i++) {
        state = mix((u64)i + 1618033);
        int j = i;
        const char *one = first[j % 5], *two = second[(j /= 5) % 8];
        int gap = gaps[(j /= 8) % 9], off = (j /= 9) % 9;
        size_t edge = 64 * (34 + (size_t)(j / 9) * 9), at = edge - 2 + (size_t)off % 3, next = edge + 64 * (size_t)gap - 1 + (size_t)off / 3, k;
        k = (size_t)sprintf((char *)doc, "[\"");
        memset(doc + k, 's', next + 400);
        memcpy(doc + at, one, strlen(one));
        if (next < at + strlen(one)) continue;
        memcpy(doc + next, two, strlen(two));
        k = next + strlen(two) + (chance(50) ? 0 : below(300));
        if (strcmp(two, "\"") || chance(30)) doc[k++] = '"'; else k = next + 1;
        for (int m = 0; m < 60; m++) k += (size_t)sprintf((char *)doc + k, ",%d", m);
        doc[k++] = ']';
        stream_case(entry, k);
    }
    for (u64 i = 0; i < FIXED + 9000; i++) {
        state = mix(i + 31415926);
        size_t k = 0;
        if (i < FIXED) {
            size_t at = (size_t)edges[i / PIECES % EDGES] + i / (PIECES * EDGES);
            const char *piece = pieces[i % PIECES];
            k = (size_t)sprintf((char *)doc, "[\"");
            memset(doc + k, chance(50) ? ' ' : 's', at - k);
            k = at + (size_t)sprintf((char *)doc + at, "%s", piece);
            size_t more = chance(50) ? below(100) : 1500 + below(3000);
            memset(doc + k, chance(50) ? ',' : 't', more);
            k += more;
            doc[k++] = '"';
        } else {
            int wrong = chance(30);
            doc[k++] = '[';
            for (size_t m = below(60); m--;) k += (size_t)sprintf((char *)doc + k, "7,");
            for (size_t parts = 1 + below(7); parts--;) {
                doc[k++] = '"';
                for (size_t runs = 1 + below(5); runs--;) {
                    size_t fill = chance(60) ? 600 + below(3000) : below(150);
                    memset(doc + k, (u8)" s,[:7}"[below(7)], fill);
                    k += fill;
                    // The first 16 of them keep the document valid.
                    for (size_t m = below(3); m--;) k += (size_t)sprintf((char *)doc + k, "%s", pieces[below(wrong && chance(20) ? PIECES : 16)]);
                }
                doc[k++] = '"';
                if (chance(40)) for (size_t m = below(900); m--;) k += (size_t)sprintf((char *)doc + k, "%s", (const char *[]){",1", ",[]", ",\"a\"", ",2.5", " "}[below(5)]);
                if (parts) doc[k++] = ',';
            }
        }
        for (int m = 0; m < 60; m++) k += (size_t)sprintf((char *)doc + k, ",%d", m);
        doc[k++] = ']';
        if (chance(20)) cut = 1ull << 63 | (1 + below(k - 1));
        stream_case(entry, k);
        cut = 0;
    }
}
// Text in which most characters are \\uXXXX. A kernel can check them by
// whole blocks once a window had many, and then lists only those that it does
// not know to be valid. one_code writes a code that is no surrogate.
static size_t one_code(size_t k) {
    static const char *const near[] = {"0005", "5000", "0055", "5555", "0050", "0001", "1000", "0100", "0010", "d7ff", "D7FF", "e000", "E000", "d000", "0d80", "00D8"};
    if (chance(25)) {
        const char *text = near[below(sizeof near / sizeof *near)];
        return k + (size_t)sprintf((char *)doc + k, "\\u%s", text);
    }
    u32 unit = 1 + (u32)below(0xd7ff);
    return k + (size_t)sprintf((char *)doc + k, chance(50) ? "\\u%04x" : "\\u%04X", unit);
}
static void stream_codes(int entry) {
    static const char *const odd[] = {
        "\\u0000", "\\ud800", "\\uD800", "\\udbff", "\\udc00", "\\uDFFF", "\\udfff\\ud800", "\\ude00\\ud83d", "\\ud83d\\ud83d\\ude00", "\\ud83d\\ude00\\ude00", "\\ud83d\\u0041", "\\ud83dx",
        "\\u", "\\u0", "\\u00", "\\u004", "\\u\\u0041", "\\u0\\u0041", "\\u00\\u0041", "\\u004\\u0041", "\\U0041", "\\p0041", "\\50041", "\\00041", "\\v0041", "\\x41", "\\", "\\\\\\", "\x01", "\x1f\\u0041", "\\\x01u0041",
        "\\u\x01" "0041", "\\ud\x01" "80", "\x01u0041", "\\u00\"41", "\"", "\"\\u0041", "\\\\u004", "\\u 041", "\\u+041",
        // White space that a string must not hold, and escapes outside of strings.
        "\t", "\n", "\r", "\\u0041\t\\u0041", "\t\n\r\t", "\\\t", "\\u00\n1", "\"\\,\"", "\"\\n,\"", "\" \\u0041,\"", "\",\\,\"", "\",\\u0041,\"", "\",\\\\,\"", "\",\\\"a\",\"",
        "\",1\\u0041,\"", "\",1\\,\"", "\",true\\n,\"", "\",nul\\u006c,\"", "\",[\\u0041],\"", "\",[]\\u0041,\"", "\",{\\u0041:1},\"", "\",{\"a\"\\n:1},\"", "\",{\"a\":\\n},\"", "\",\\ud83d\\ude00,\"",
        // Valid ones from here on.
        "\\ud83d\\ude00", "\\uD800\\uDC00", "\\udbff\\udfff", "\\ud83d\\ude00\\ud83d\\ude00", "\\\\u0000", "\\\\\\u0041", "\\\"", "\\n", "\\\\", "\",\"", "\",\"\\u0041", "\\u0041\",\"", "\",\"\",\"", "\",7,\"", "\xc3\xa9", "u0041", "abcdefg", "\"\t,\n\r\"", "\" ,\t[\n]\r, \"", "\",{\n\"\\n\"\t:\r1\n}\t,\"", "\\\\u0041u0041"};
    enum { ODD = sizeof odd / sizeof *odd, GOOD = 21, PLACES = 200, FIXED = ODD * PLACES, BYTES = 4 * 256 * 9, MIXED = 12000 };
    for (u64 i = 0; i < FIXED + BYTES + MIXED; i++) {
        state = mix(i + 2718281828);
        size_t k = 0;
        doc[k++] = '[';
        if (i < FIXED + BYTES) {
            // One odd place in the second, third or fourth window, among codes.
            u64 at = i < FIXED ? i / ODD : i - FIXED;
            size_t place = i < FIXED ? (at < 70 ? 2045 + at : at < 140 ? 2600 + at : 4090 + at - 140) : 2100 + at % 9 * 7 + 2048 * below(3), run;
            for (size_t m = below(3); m--;) k += (size_t)sprintf((char *)doc + k, "\"\\u0041\",");
            doc[k++] = '"';
            for (run = (place - k) % 6; run--;) doc[k++] = 'x';
            while (k < place) k = one_code(k);
            if (i < FIXED) k += (size_t)sprintf((char *)doc + k, "%s", odd[i % ODD]);
            else { k = one_code(k); doc[k - 4 + at / 9 % 4] = (u8)(at / 36); }
            for (size_t more = chance(50) ? 20 + below(300) : 1000; more--;) k = one_code(k);
            doc[k++] = '"';
        } else {
            // Dense and thin stretches, in long and in short strings.
            u64 wrong = chance(50) ? below(3000) : ~0ull, codes = 0;
            for (size_t parts = 1 + below(6); parts--;) {
                int dense = chance(75), shorter = chance(40);
                doc[k++] = '"';
                for (size_t m = 50 + below(700); m--; codes++) {
                    if (codes == wrong) k += (size_t)sprintf((char *)doc + k, "%s", odd[below(ODD - GOOD)]);
                    else if (chance(dense ? 90 : 5)) k = one_code(k);
                    else if (chance(dense ? 50 : 5)) k += (size_t)sprintf((char *)doc + k, "%s", odd[ODD - 1 - below(GOOD)]);
                    else doc[k++] = (u8)('a' + below(26));
                    if (shorter && chance(25)) k += (size_t)sprintf((char *)doc + k, "%s", (const char *[]){"\",\"", "\" , \"", "\",[],\"", "\",{\"", "\",-1.5,\""}[below(3) + (chance(20) && m < 2 ? 2 : 0)]);
                }
                doc[k++] = '"';
                if (parts) doc[k++] = ',';
            }
        }
        for (int m = 0; m < 60; m++) k += (size_t)sprintf((char *)doc + k, ",%d", m);
        doc[k++] = ']';
        if (chance(20)) cut = 1ull << 63 | (1 + below(k - 1));
        stream_case(entry, k);
        cut = 0;
    }
}
// A kernel that gives up too early costs only time, which no comparison of
// results shows. differential.py makes the Vela bodies of json.stream note
// the offset at which they first take over, for text and for bytes. They get
// nothing of a valid document that is an array.
extern u64 k_taken[2];
static int kept_mode(void) {
    static const struct { const char *what, *piece; int inside, often; } kinds[] = {
        {"plain strings", ",\"some text\",\"\",\"x\"", 0, 200}, {"a long string", "abcdefgh", 1, 4000}, {"two-byte escapes", "\\n\\\"\\\\\\/", 1, 300},
        {"escapes in short strings", ",\"\\n\",\"a\\\\\",\"\\\"b\"", 0, 200}, {"code units", "\\u00e9\\u20AC", 1, 300}, {"surrogate pairs", "\\ud83d\\ude00", 1, 300},
        {"pairs among text", "ab\\uD83D\\uDE00\\n cdefgh", 1, 300}, {"characters", "\xc3\xa9\xe2\x82\xac\xf0\x9f\x98\x80", 1, 400}, {"integers", ",1,23,-456,7890123,0", 0, 200},
        {"fractions", ",1.5,-0.25,3.14159,100.001", 0, 200}, {"17 digits", ",65.613616999999977,-0.12345678901234567", 0, 150}, {"exponents", ",1e5,-2.5E-3,7e+10", 0, 200},
        {"rows of two", ",[1.5,-2.25],[3,4]", 0, 200}, {"rows of three", ",[1.5,-2.25,7],[3,4,5]", 0, 200}, {"records", ",{\"id\":17,\"name\":\"x\",\"ok\":true}", 0, 150},
        {"escaped keys", ",{\"a\\n\":1,\"\\ud83d\\ude00\":[]}", 0, 150}, {"empty containers", ",[],{},[[]],[{}]", 0, 200}, {"literals", ",true,false,null", 0, 200},
        {"whitespace", " ,\n\t 1 ,  [ 2 , 3 ] , { \"a\" : null }", 0, 150}, {"many code units", "\\u00e9\\u20AC\\uD7ff\\u0005", 1, 800}, {"nesting", ",[[[[[[1]]]]]],{\"a\":{\"b\":{\"c\":[{}]}}}", 0, 100}};
    int bad = 0;
    for (int e = 0; e < COUNT; e++) if (isStream[e] && !strncmp(entries[e].name, "portableStream", 14))
        for (size_t i = 0; i < sizeof kinds / sizeof *kinds; i++) for (int form = 0; form < 2 + 12; form++) {
            // In long texts with wide and narrow columns, then in short ones.
            int narrow = form == 1, often = form < 2 ? kinds[i].often : form - 1;
            size_t k = (size_t)sprintf((char *)doc, kinds[i].inside ? "[0,\"" : "[0");
            for (int j = 0; j < often; j++) k += (size_t)sprintf((char *)doc + k, "%s", kinds[i].piece);
            if (kinds[i].inside) doc[k++] = '"';
            // A kernel may leave the last tokens if they are longer than the
            // part of the end that it copies, so a long string is not the last.
            for (int j = 0; form < 2 && j < 60; j++) k += (size_t)sprintf((char *)doc + k, ",%d", j);
            doc[k++] = ']';
            docLen = k;
            Case c = {.text = doc, .n = k, .mode = AT_END, .entry = e};
            c.value[1] = tok[e][1][1] == 'b' ? 17 : 16;
            c.value[2] = c.value[3] = c.value[4] = narrow ? 24 : 8000;
            memset(contents[1], 0, 17 * 8);
            put_text(&c);
            k_taken[0] = k_taken[1] = ~0ull;
            int failed = fails(&c, 0);
            u64 at = k_taken[tok[e][1][1] == 'b'];
            int early = at != ~0ull;
            if (early) printf("%s %s%s: %zu bytes, TOO EARLY, the body takes over at %" PRIu64 "%s\n", entries[e].name, kinds[i].what, narrow ? ", narrow columns" : "", k, at, failed ? ", FAILED" : "");
            else printf("%s %s%s: %zu bytes%s\n", entries[e].name, kinds[i].what, narrow ? ", narrow columns" : "", k, failed ? ", FAILED" : "");
            bad |= early | failed;
        }
    return bad;
}
// Short texts and the last bytes of longer ones. A kernel may read them from a
// copy with other bytes behind it, which must not complete a token.
static void small_case(int entry, size_t n, u64 index) {
    u64 begin = 0;
    if (tok[entry][0][0] == 'L' && chance(8)) {
        // The end of a view of about 2^32 bytes. Of a longer rest a kernel may
        // also read some bytes in front.
        if (n > 100) { memmove(doc + 40, doc, n); memset(doc, '7', 40); n += 40; begin = 40; }
        unmapped = (1ull << 32) + 2 - below(40) - n;
        begin += unmapped;
    }
    docLen = n;
    Case c = {.text = doc, .n = n, .mode = chance(50) ? AT_END : 1 + (int)below(2), .salt = rnd(), .entry = entry};
    c.value[1] = tok[entry][1][1] == 'b' ? 17 : 16;
    int wide = chance(50);
    c.value[2] = c.value[3] = wide ? 600 : 2 + below(20);
    c.value[4] = wide ? 600 : 1 + below(12);
    // Go on behind some tokens, take one token at a time, or cut the text.
    c.count[1] = chance(25) ? 1 + below(chance(70) ? 6 : 200) : 0;
    c.count[2] = chance(25);
    c.count[3] = chance(70) || !n ? 0 : chance(50) ? rnd() >> 1 | 1 : 1ull << 63 | (1 + below(n));
    memset(contents[1], 0, 17 * 8);
    contents[1][0] = begin;
    if (unmapped) c.count[1] = c.count[3] = 0;
    // The end of the text may come behind a pause, and a caller may write
    // anything into both words.
    if (!c.count[3] && chance(25)) contents[1][15] = (u64[]){1, n - begin % (n + 1), n, n + 1, n + 2, 1ull << 32, 1ull << 63, ~0ull, rnd()}[below(9)];
    if (!c.count[3] && chance(8)) contents[1][14] = (u64[]){1, 1, 2, 3, 1ull << 32, (1ull << 32) + 1, 1ull << 63, ~0ull}[below(8)];
    onOwnStack = chance(5);
    put_text(&c);
    if (fails(&c, 0)) report(&c, 0, index);
    onOwnStack = 0;
    unmapped = 0;
}
static void stream_small(int entry) {
    static const char *const tokens[] = {"[", "]", "{", "}", ",", ":", "\"a\"", "\"", "1", "-", " ", "true", "\\", "nul"};
    static const char *const kinds[] = {"1", "-22.5", "0.1", "\"s\"", "\"\"", "\"a longer string with \\\" in it\"", "\"\\u00e9\\ud83d\\ude00\"", "true", "null", "[]", "{}", "{\"k\":1}", "{\"a\\n\":[{}]}",
        "13.404954", "[1.5,2.5]", "[1.5,2.5,3.5]", "6e7", "-1.25E-3", "12345678901234567890123", "0.30000000000000004441", "[[[]]]", "\"\xe2\x82\xac\"", " 7 ", "[ ]",
        "123456789012345678901234567890123456789012345678901234567890123456789", "0.1234567890123456789012345678901234567890123456789012345678901234567890e-5", "4.9406564584124654e-324", "9007199254740993", "1e400"};
    static const char *const ends[] = {"]", "", ",", ",]", "]]", "} ", "-]", "-", "1.", "1e", "1e+", "01]", "\"", "\"ab", "\"\\", "\"\\u", "\"\\u12", "\"\\ud83d\\ude0", "\"\\ud83d\\ude00", "tru", "nul", "{\"k\"", "{\"k\":", "{\"k\":1,",
        "\"\\\\", "\"\\\\\\", "\"\\\\\\\\", "\"ab\\n\\", "\"\\u0041\\", "\"\\ud83d\\", "\"\\ud83d\\ude00\\", "{\"k\\\\\\", "{\"k\":\"\\\\\\"};
    enum { TOKENS = sizeof tokens / sizeof *tokens, KINDS = sizeof kinds / sizeof *kinds, ENDS = sizeof ends / sizeof *ends };
    u64 index = 0;
    for (int length = 0, all = 1; length <= 5; length++, all *= TOKENS) for (int i = 0; i < all; i++) {
        state = mix(++index + 0x5a11);
        size_t k = 0;
        for (int d = 0, j = i; d < length; d++, j /= TOKENS) k += (size_t)sprintf((char *)doc + k, "%s", tokens[j % TOKENS]);
        small_case(entry, k, index);
    }
    for (int i = 0; i < 65536 + 256; i++) {
        state = mix(++index + 0x5a11);
        doc[0] = (u8)i;
        doc[1] = (u8)(i >> 8);
        small_case(entry, i < 65536 ? 2 : 1, index);
    }
    // Every length, each kind of item in front and each end behind it. Space
    // at the start, between or behind them makes up the length.
    for (size_t size = 1; size < 1500; size += size < 760 ? 1 : 7) for (int kind = 0; kind < KINDS; kind++) for (int end = 0; end < ENDS; end++) {
        state = mix(++index + 0x5a11);
        size_t last = strlen(ends[end]), k = 0;
        int mixed = chance(40), open = chance(90);
        if (size < last + 1) continue;
        size_t lead = chance(20) ? below(size - last) : 0;
        memset(doc, chance(50) ? ' ' : '\n', lead);
        k = lead;
        if (open) doc[k++] = '[';
        int values = 0;
        for (;;) {
            const char *item = kinds[mixed ? below(KINDS) : (u64)kind];
            if (k + strlen(item) + 1 + last > size) break;
            if (values++) doc[k++] = ',';
            k += (size_t)sprintf((char *)doc + k, "%s", item);
        }
        // What can open a value needs a comma in front.
        if (values && end >= 6 && k + 1 + last <= size) doc[k++] = ',';
        if (chance(60)) while (k + last < size) doc[k++] = ' ';
        k += (size_t)sprintf((char *)doc + k, "%s", ends[end]);
        if (chance(70)) while (k < size) doc[k++] = (u8)" \n\t\r"[below(4)];
        small_case(entry, k, index);
    }
    // A last token that is long, with more left than a copy can hold.
    for (int i = 0; i < 24000; i++) {
        static const char *const parts[] = {"s", "\\n", "\\\\", "\\\"", "\\u0041", "\\ud83d\\ude00", "\xc3\xa9", "ab\\n"};
        static const char *const lasts[] = {"\"]", "\"", "", "\\", "\\\\", "\\\\\\", "\\u", "\\u004", "\\ud83d", "\\ud83d\\", "\":1}", "\" ,2]", "\x01\"]"};
        state = mix(++index + 0x5a11);
        size_t k = 0, size = chance(50) ? 400 + below(300) : below(9000);
        doc[k++] = '[';
        for (u64 m = below(chance(50) ? 400 : 20); m--;) k += (size_t)sprintf((char *)doc + k, "%s,", kinds[below(KINDS)]);
        u64 what = below(4);
        if (what < 3) {
            // One kind of part or a mixture, and the text may end inside.
            u64 part = below(8);
            doc[k++] = '"';
            for (size_t m = k + size; k < m;) k += (size_t)sprintf((char *)doc + k, "%s", parts[what ? part : below(8)]);
            k += (size_t)sprintf((char *)doc + k, "%s", lasts[below(13)]);
        } else {
            if (chance(50)) doc[k++] = '7';
            memset(doc + k, ' ', size);
            k += size;
            k += (size_t)sprintf((char *)doc + k, "%s", ends[below(ENDS)]);
        }
        if (chance(30)) { size_t m = below(300); memset(doc + k, ' ', m); k += m; }
        small_case(entry, k, index);
    }
    // Every byte behind a closed document, and in the last places of one.
    for (int b = 0; b < 256; b++) for (size_t gap = 0; gap < 72; gap++) for (int front = 0; front < 6; front++) {
        state = mix(++index + 0x5a11);
        size_t k = (size_t)sprintf((char *)doc, "%s", (const char *[]){"[]", "{\"a\":1}", "[1,2]", "[\"x\"]", "[[1.5,2.5]", "7"}[front]);
        if (chance(30)) { k = 0; doc[k++] = '['; for (size_t m = below(300); m--;) k += (size_t)sprintf((char *)doc + k, "8,"); k += (size_t)sprintf((char *)doc + k, "9]"); }
        if (chance(70)) { memset(doc + k, ' ', gap); k += gap; }
        doc[k++] = (u8)b;
        if (chance(30)) k += (size_t)sprintf((char *)doc + k, "%s", ends[below(ENDS)]);
        // With enough space behind it, the document ends before the last bytes.
        if (chance(40)) { size_t m = below(700); memset(doc + k, ' ', m); k += m; }
        small_case(entry, k, index);
    }
}
// Closed documents with one to fourteen more tokens behind them, which all have
// to be refused. A kernel looks for the next offset behind the last bracket, so
// each token may lie directly behind it, and the rest may be of any length.
static void stream_junk(int entry, u64 count) {
    static const char *const closers[] = {"1]", "\"a\"]", "[]]", "{}]", "[1]]", "[1,2]]", "[1,2],[3,4]]", "[1,2],[3,4],[5,6]]", "[[[2]]]]", "[[[[[[[[[1]]]]]]]]]]", "{\"k\":1}]", "{\"k\":{\"k\":[1]}}]",
        "true]", "null]", "1.5 ]", "\"a\\n\"]", "[1.5,-2],[7,8]\n]", "12345678901234567890123]", "{\"k\":\"v\"}]", "[1,2,3]]"};
    static const char *const behind[] = {"x", ",", ":", "]", "}", "[", "{", "1", "\"", "\"a\"", "t", "true", "e5", ".5", "-", "0", ",1", ",\"a\"", "]]", "}]", "\x01", "\\", "\xc3\xa9", "[1,2]", "{\"k\":1}", "\"k\":1", "\n,", "\"\\n\"", "/", "+"};
    enum { CLOSERS = sizeof closers / sizeof *closers, BEHIND = sizeof behind / sizeof *behind };
    for (u64 i = 0; i < count; i++) {
        state = mix(i + 0x7a11);
        size_t k = (size_t)below(chance(50) ? 70 : 3);
        memset(doc, ' ', k);
        doc[k++] = '[';
        for (u64 m = below(chance(70) ? 120 : 600), kind = below(6); m--;) k += (size_t)sprintf((char *)doc + k, "%s,", (const char *[]){"1", "\"ab\"", "[1,2]", "{\"k\":1}", "[]", "true"}[kind]);
        k += (size_t)sprintf((char *)doc + k, "%s", closers[i % CLOSERS]);
        // One kind all along, or any mixture, with or without space between.
        u64 tokens_ = 1 + i / CLOSERS % 14, one = below(BEHIND), mixed = below(3), gaps = below(4);
        for (u64 m = 0; m < tokens_; m++) {
            if (gaps == 1 || (gaps == 2 && m)) doc[k++] = ' ';
            if (gaps == 3) for (u64 g = below(chance(80) ? 3 : 60); g--;) doc[k++] = (u8)" \n"[below(2)];
            k += (size_t)sprintf((char *)doc + k, "%s", behind[mixed ? below(BEHIND) : one]);
        }
        // So much space that the last block before the copy ends anywhere.
        size_t n = chance(60) ? below(260) : below(700);
        memset(doc + k, ' ', n);
        k += n;
        if (chance(15)) k += (size_t)sprintf((char *)doc + k, "%s", behind[below(BEHIND)]);
        small_case(entry, k, i);
    }
}
// The kernel remembers how far a number stands from its comma. An old distance
// must not count in a copy of the last bytes, which begins elsewhere. On the
// small stack nothing is mapped that far in front of the copy.
static void stream_distances(int entry) {
    static const char *const rows[] = {"[3.5,4.5]", "[3.5,4.5,5.5]", "3.5,4.5", "[3.5, 4.5]", "[7]", "{\"k\":3.5}"};
    for (int i = 0; i < 1500; i++) {
        state = mix((u64)i + 0xd157);
        size_t k = 0, gap = i % 3 ? 66000 + below(50000) : below(3000);
        k += (size_t)sprintf((char *)doc, "%s", i % 2 ? "[[1.5," : "[1.5,");
        memset(doc + k, ' ', gap);
        k += gap;
        k += (size_t)sprintf((char *)doc + k, "%s", i % 2 ? "2.5]" : "2.5");
        int ones = (int)below(140), filler = (int)below(4);
        while (ones--) k += (size_t)sprintf((char *)doc + k, "%s", (const char *[]){",[5]", ",\"s\"", ",[]", ",{\"a\":5}"}[filler]);
        for (u64 more = 1 + below(40), kind = below(6); more--;) k += (size_t)sprintf((char *)doc + k, ",%s", rows[chance(80) ? kind : below(6)]);
        if (chance(90)) doc[k++] = ']';
        docLen = k;
        Case c = {.text = doc, .n = k, .mode = (int)below(3), .salt = rnd(), .entry = entry};
        c.value[1] = tok[entry][1][1] == 'b' ? 17 : 16;
        c.value[2] = c.value[3] = c.value[4] = 600;
        memset(contents[1], 0, 17 * 8);
        onOwnStack = 1;
        put_text(&c);
        if (fails(&c, 0)) report(&c, 0, (u64)i);
        onOwnStack = 0;
    }
}
// Documents of one value, with any state around them. Outside of containers a
// kernel reads the byte behind the value itself, takes such a document only up
// to a certain length, and has to leave a full column to the body.
static size_t text_of(size_t k, size_t most, int broken) {
    static const char *const pieces[] = {"a", "a", "abc", " ", "\xc3\xa9", "\xe4\xba\xac", "\xf0\x9f\x8c\x8a", "\\n", "\\\"", "\\\\", "\\u00e9", "\\ud83d\\ude00", "]", ",", ":", "{", "1"};
    static const char *const bad[] = {"\x01", "\\x", "\\u12", "\\ud800", "\n", "\\", "\"", "\x7f"};
    u64 only = below(4);
    size_t end = k + most;
    while (k < end) {
        const char *piece = broken && !below(most + 1) ? bad[below(8)] : only ? pieces[only == 1 ? 0 : below(17)] : pieces[7 + below(5)];
        k += (size_t)sprintf((char *)doc + k, "%s", piece);
    }
    return k;
}
static void stream_scalars(int entry, u64 count) {
    static const char *const values[] = {"1", "0", "-0", "-1", "12.5", "1e5", "1E+5", "-2.5e-3", "1e22", "1e23", "123456789012345678", "0.1", "1e308", "1e309", "-1e999", "5e-324", "1e-400", "9007199254740993", "true", "false", "null", "\"\"", "[]", "{}", "[1]",
        "-", "01", "1.", ".5", "1e", "1e+", "1ee5", "1e5e5", "1.5.5", "1e5.5", "+1", "-a", "tru", "fals", "nul", "truee", "nulll", "True", "t", "f", "n", "\"", "\"a", "\\", ",", ":", "]", "}", "\"a\"e5", "truee5", "1 e5", "\"\\n\"e5"};
    static const char *const behind[] = {",", ":", "]", "}", "[", "{", "1", "\"", "\"a\"", "true", "e", "E5", "e5e5", ".", ".5", "-", "\x01", "\x1f", "\x0b", "\x7f", "\\", "\xc3\xa9", "x", ", 1", "]]", "1 2 3 4 5 6 7 8 9 10"};
    for (u64 i = 0; i < count; i++) {
        state = mix(i + 0x5ca1a);
        size_t start = chance(70) ? 0 : 1 + below(90), k = start;
        memset(doc, chance(50) ? ' ' : 'x', k);
        size_t space = chance(50) ? 0 : chance(70) ? below(8) : chance(80) ? below(140) : below(700);
        memset(doc + k, ' ', space);
        k += space;
        u64 kind = below(10);
        if (kind < 6) k += (size_t)sprintf((char *)doc + k, "%s", values[i % (sizeof values / sizeof *values)]);
        else if (kind < 9) {
            doc[k++] = '"';
            k = text_of(k, chance(60) ? below(40) : below(560), chance(30));
            if (chance(95)) doc[k++] = '"';
        } else {
            size_t digits = 1 + below(chance(70) ? 30 : 560), point = below(digits + 1), e = chance(30);
            if (chance(30)) doc[k++] = '-';
            for (size_t d = 0; d < digits; d++) { if (d == point && d) doc[k++] = '.'; doc[k++] = (u8)('0' + (d ? below(10) : 1 + below(9))); }
            if (e) k += (size_t)sprintf((char *)doc + k, "e%d", (int)below(700) - 350);
        }
        if (chance(50)) {
            size_t gap = chance(50) ? 0 : chance(60) ? 1 : below(140);
            memset(doc + k, chance(50) ? ' ' : '\n', gap);
            k += gap;
            if (chance(50)) k += (size_t)sprintf((char *)doc + k, "%s", behind[below(sizeof behind / sizeof *behind)]);
            else if (chance(50)) doc[k++] = (u8)below(256);
        }
        // So much space that the rest has a length near one of the limits.
        size_t rest = k - start, want = chance(40) ? rest : (size_t[]){176, 512, 128, 64}[below(4)] - 3 + below(7);
        if (want > rest) { memset(doc + k, ' ', want - rest); k += want - rest; }
        docLen = k;
        if (tok[entry][0][0] != 'L') sanitize();
        if (docLen < start) start = docLen;
        Case c = {.entry = entry, .text = doc, .n = docLen, .mode = chance(70) ? AT_END : (int)below(3), .salt = rnd()};
        c.value[1] = tok[entry][1][1] == 'b' ? 17 : 16;
        u64 room_ = (u64[]){2, 3, 16, 300}[below(4)];
        c.value[2] = c.value[3] = room_;
        c.value[4] = room_ / 2 + (room_ & 1);
        memset(contents[1], 0, 17 * 8);
        contents[1][0] = start;
        if (chance(30)) for (int w = 5; w < 10; w++) contents[1][w] = rnd() >> below(64);
        if (chance(30)) for (int w = 0; w < 3; w++) { u64 left = below(4); contents[1][10 + w] = c.value[2 + w] > left ? c.value[2 + w] - left : 0; }
        if (chance(10)) { contents[1][14] = 1; contents[1][15] = chance(50) ? 0 : docLen - start + below(4) - 1; }
        if (chance(4)) contents[1][(int[]){1, 2, 3, 4, 13, 15}[below(6)]] = 1 + below(6);
        if (chance(5)) c.value[1] = 14 + below(5);
        if (c.value[1] > 16 && !strcmp(entries[entry].name, "streamBytes") && chance(50)) contents[1][16] = chance(10) ? hostile(docLen - start) : below(docLen - start + 2);
        put_text(&c);
        openText = strcmp(entries[entry].name, "streamBytes") && !is_text(doc, docLen);
        if (fails(&c, 0)) report(&c, 0, i);
        openText = 0;
    }
}
// Short and middle texts with characters of every size, whole and broken, and a
// count in state[16] that ends at any byte, also inside a character. Nothing
// in front of the cursor matters.
static void stream_counts(int entry, u64 count) {
    if (strcmp(entries[entry].name, "streamBytes")) return;
    static const char *const fronts[] = {"[\"", "{\"", "\"", "[1,\"", "[[],{\"k\":\"", " [ \"", "[null,\""};
    static const char *const closes[] = {"\"]", "\":1}", "\"", "\",2]", "\"}]", "\" ] ", "\"]"};
    static const char *const bad[] = {"\x80", "\xbf", "\xc0\x80", "\xc1\xbf", "\xc3", "\xe0\x9f\xbf", "\xe4\xba", "\xed\xa0\x80", "\xf0\x8f\xbf\xbf", "\xf0\x9f\x8c", "\xf4\x90\x80\x80", "\xf5\x80\x80\x80", "\xff", "\xe4\xc3\xa9"};
    for (u64 i = 0; i < count; i++) {
        state = mix(i + 0xc0147);
        size_t start = chance(60) ? 0 : 1 + below(90), k = start, shape = i % 7;
        for (size_t z = 0; z < k; z++) doc[z] = (u8)rnd();
        k += (size_t)sprintf((char *)doc + k, "%s", fronts[shape]);
        size_t want = chance(50) ? below(24) : chance(60) ? below(190) : chance(50) ? 160 + below(30) : below(900);
        k = text_of(k, want, 0);
        k += (size_t)sprintf((char *)doc + k, "%s", closes[shape]);
        docLen = k;
        if (chance(50)) {
            // Put something broken over a part of it, or cut it off.
            size_t at = start + below(docLen - start);
            if (chance(15)) docLen = at;
            else if (chance(20)) doc[at] = 0;
            else if (chance(30)) doc[at] = (u8)rnd();
            else { const char *b = bad[below(14)]; for (size_t z = 0; b[z] && at + z < docLen; z++) doc[at + z] = (u8)b[z]; }
        }
        size_t rest = docLen - start;
        Case c = {.entry = entry, .text = doc, .n = docLen, .mode = chance(70) ? AT_END : (int)below(3), .salt = rnd()};
        c.value[1] = 17;
        c.value[2] = c.value[3] = c.value[4] = chance(80) ? 300 : 2;
        memset(contents[1], 0, 17 * 8);
        contents[1][0] = start;
        contents[1][16] = chance(30) ? 0 : chance(95) ? below(rest + 2) : hostile(rest);
        // A window that more text follows may end inside a character.
        if (chance(20)) { contents[1][14] = 1; contents[1][15] = chance(80) ? 0 : rest + below(4) - 1; if (chance(50) && rest > 180) c.n = docLen -= below(rest - 176); }
        if (chance(3)) c.value[1] = 14 + below(5);
        put_text(&c);
        // With the whole rest counted as checked a kernel may believe it.
        u64 counted = contents[1][16];
        rest = docLen - start;
        if (counted && counted <= rest && !is_text(doc + start, counted)) continue;
        if (fails(&c, 0)) report(&c, 0, i);
    }
}
static void stream_sweep(int entry) {
    u64 junk = getenv("PROBE_JUNK") ? strtoull(getenv("PROBE_JUNK"), 0, 10) : 60000;
    u64 scalars = getenv("PROBE_SCALARS") ? strtoull(getenv("PROBE_SCALARS"), 0, 10) : 400000;
    stream_scalars(entry, scalars);
    stream_counts(entry, scalars);
    if (getenv("PROBE_SCALARS")) return;
    stream_junk(entry, junk);
    if (getenv("PROBE_JUNK")) return;
    stream_small(entry);
    stream_distances(entry);
    if (getenv("PROBE_SMALL")) return;
    stream_lengths(entry);
    stream_escapes(entry);
    stream_stretches(entry);
    stream_codes(entry);
    stream_shapes(entry);
    stream_strays(entry);
    stream_arrays(entry);
    if (getenv("PROBE_SHORT")) return;
    stream_cuts(entry);
    stream_states(entry);
    static const char *const heads[] = {
        "{\"a\" : 1 , \"b\\n\":\"c\" ,\"d\":[ ],\"e\":{ } ,\"f\":[true , false,null],\"g\":-2.5 ,\"h\":[\"x\\u00e9\\ud83c\\udf0a\"]",
        "[ 1 ,\"b\" ,[ ] ,{ \"a\":1 } ,true,\"\\\\\",[1.5],[-7 ],0.1e1 ,[[]],[{}],\"\\\"\",12345678901234567890",
        "[[[0]],[1,2],[30,4.5],[-6.25,7] ,[0,-0.5],[1234567890.123456789,8],[12345678901234567.25,1]",
        "[[[0]],[1,2,3],[4,5,6],[-7.5,8,9],[10,11.25,12],[1,2,3],[3,2,1],[0,0,0]",
        "[[1,2,3,4,5,6,7.5,-8,9,10,11,12,13,14],[1e5,2e-3,-3E+7,4e0,5,6,7e1]"};
    static const char hex[] = "09/:AFG@afg`8dDcC";
    static char tail[400], text[1200];
    for (int h = 0; h < 5; h++) {
        size_t n = strlen(heads[h]), t = 0;
        while (t < 300) t += (size_t)sprintf(tail + t, h ? ",1" : ",\"q\":1");
        tail[t++] = h ? ']' : '}';
        for (size_t at = 0; at <= n; at++) for (int b = 0; b < 128; b++) for (int insert = 0; insert < 2; insert++) {
            // Byte zero stands for leaving the byte out.
            if (!insert && at == n) continue;
            size_t k = 0;
            state = mix(at * 1009 + (u64)b * 31 + (u64)insert + (u64)h * 7919);
            memcpy(doc, heads[h], at);
            k = at;
            if (b) doc[k++] = (u8)b;
            memcpy(doc + k, heads[h] + at + !insert, n - at - !insert);
            k += n - at - !insert;
            memcpy(doc + k, tail, t);
            stream_case(entry, k + t);
        }
    }
    for (int pair = 0; pair < 2; pair++) for (int i = 0; i < 17 * 17 * 17 * 17; i++) {
        state = mix((u64)i * 2 + (u64)pair);
        size_t k = (size_t)sprintf(text, "[%*s\"%s\\u%c%c%c%c\"", (int)below(66), "", pair ? "\\uD83c" : "", hex[i % 17], hex[i / 17 % 17], hex[i / 289 % 17], hex[i / 4913]);
        for (int j = 0; j < 100; j++) k += (size_t)sprintf(text + k, ",1");
        text[k++] = ']';
        memcpy(doc, text, k);
        stream_case(entry, k);
    }
}
// One byte value or two that alternate, from any place up to the very end of
// the text. A loop that passes over some class of bytes needs an end of its
// own: nothing in such a text stops it. All 256 values, since a kernel may put
// control bytes or the bytes of a broken character in a class with others.
static const char *const openings[] = {
    "", "{", "[", "\"", "\"a", "\"\\", "\"\\u", "\"\\u00", "\"\\u0041", "\"\\ud83d", "\"\\ud83d\\", "\"\\ud83d\\u", "\"\\ud83d\\udc", "\"a\"", "1", "-", "1.", "1e", "1e+", "0", "t", "tr", "true", "f", "n",
    "{\"k\"", "{\"k\":", "{\"k\":1", "{\"k\":1,", "{\"k\":\"", "{\"k\":\"v\"", "{\"k\":{", "{\"k\":[", "{\"k\":{}", "{\"k\":[]", "{\"k\":-", "{\"k\":1.5", "{\"k\":t", "{\"k\":null", "{\"", "{\"k", "{\"k\\", "{}", "{\"k\":1}", "{} ",
    "[1", "[1,", "[1.5,2", "[\"a\"", "[\"a\",", "[[", "[[]", "[[1,2],", "[[1,2],[", "[[1,2],[3", "[{}", "[{},", "[]", "[1]", "[true", "[12345678901234567890",
    "[{\"k\":1}", "[{\"k\":1},", "[{\"k\":1},{", "[{\"k\":1},{\"k\"", "[{\"k\":1},{\"k\":", "[{\"k\":1},{\"k\":2", "[{\"k\":1},{\"k\":2,", "[{\"k\":1},{\"k\":\"", "[{\"k\":1},{\"k\":2}", "[{\"k\":1},{\"k\":[", "[{\"k\":1},{\"k\":{\"m\":",
    "{\"data\":[{\"a\":1,\"b\":2},{\"a\":3,\"b\":4},{\"b\":", "{\"data\":[{\"a\":1},{\"b\":2},{\"a\":3,", "{\"data\":[{\"a\":1},{\"b\":2},{", "{\"data\":[1,2,3", "{\"data\":[1,2,3,", "{\"id\":1,\"data\":{\"x\":[", "{\"data\":\"", "{\"data\":1,\"data\":",
    "[{\"id\":1,\"name\":\"abcdefghijklmnop\",\"tags\":[\"x\",\"y\"],\"n\":{\"m\":1}},{\"id\":2,\"name\":\"abcdefghijklmnop\",\"tags\":[",
    "[{\"id\":1,\"name\":\"abcdefghijklmnop\",\"tags\":[\"x\",\"y\"],\"n\":{\"m\":1}},{\"id\":2,\"name\":\"abcdefghijklmnop\",\"tags\":[\"x\",\"y\"],\"n\":{\"m\":1}"};
enum { OPENINGS = sizeof openings / sizeof *openings };
// A text that ends in n bytes of the values a and b, and one call of each of
// these functions on it.
static void run_case(int only, int opening, int a, int b, size_t n, u64 index) {
    size_t k = 0;
    state = mix(index + 0xf00d);
    // Some kernels leave the first bytes to their body. Others take a stretch
    // of ordinary text first.
    u64 front = below(8);
    if (front > 3) { k = front == 7 ? below(130) : 16; memset(doc, front == 6 ? '[' : ' ', k); }
    if (front == 3) for (u64 m = below(60); m--;) k += (size_t)sprintf((char *)doc + k, k ? "\"ab\",8," : "[\"k\",");
    size_t h = strlen(openings[opening]), from = k;
    memcpy(doc + k, openings[opening], h);
    k += h;
    for (size_t i = 0; i < n; i++) doc[k + i] = (u8)(i & 1 ? b : a);
    docLen = k + n;
    if (docLen && chance(10)) doc[docLen - 1] = (u8)"\"}],:0\\ "[below(8)];
    Case c = {.text = doc, .n = docLen, .mode = chance(85) ? AT_END : 1 + (int)below(2), .salt = rnd()};
    put_text(&c);
    u64 own = state;
    int words = is_text(doc, docLen);
    for (int e = 0; e < COUNT; e++) {
        if ((only >= 0 && e != only) || entryFailures[e] > 200) continue;
        // A string is valid UTF-8 without NUL, and the caller of
        // portableStreamBytes has checked that. They may still not leave any
        // other text, but what they return is open.
        c.entry = e;
        state = mix(own + (u64)e * 77);
        arguments(&c);
        for (int i = 0; i < toks[e]; i++) {
            if (tok[e][i][0] != 'P') continue;
            // The last place in front of the run that this kernel may get.
            size_t at = k, end = k < docLen ? k + 1 : docLen;
            u64 where = below(10);
            if (where < 6) for (size_t j = end; j-- > from;) if (fits(tok[e][i][1], doc, j)) { at = j; break; }
            if (where < 8 && at < docLen) c.value[i] = at;
        }
        if (isStream[e] && chance(70)) { memset(contents[1], 0, 16 * 8); c.count[1] = c.count[3] = 0; c.value[2] = c.value[3] = c.value[4] = 300; }
        openText = !words && tok[e][0][0] != 'B' && strcmp(entries[e].name, "streamBytes") && strcmp(entries[e].name, "hashSpansBytes") && strcmp(entries[e].name, "x_utf8");
        if (fails(&c, 0)) report(&c, 0, index);
        openText = 0;
    }
}
static const u8 pairValues[] = {0, 1, 8, 9, 10, 11, 13, 28, 31, 32, 33, 34, 43, 44, 45, 46, 47, 48, 57, 58, 64, 69, 91, 92, 93, 96, 101, 110, 116, 117, 123, 124, 125, 127, 128, 0xa0, 0xbf, 0xc3, 0xe2, 0xed, 0xf0, 0xff};
enum { PAIRS = sizeof pairValues };
static void run_sweep(int only) {
    for (int a = 0; a < 256; a++) for (int j = 0; j < 150; j++) {
        state = mix((u64)a * 1000 + (u64)j);
        int opening = (int)below(OPENINGS), pair = j % 3 == 2;
        size_t n = chance(50) ? 176 + below(125) : chance(95) ? below(300) : 300 + below(20000);
        run_case(only, opening, pair ? pairValues[a % PAIRS] : a, pair ? pairValues[below(PAIRS)] : a, n, (u64)a * 1000 + (u64)j);
    }
}
// The same for every opening, value and length, in parts of a whole.
static int runs(int part, int parts, int only) {
    handlers();
    for (int o = 0; o < OPENINGS; o++) for (int a = 0; a < 256 + PAIRS * PAIRS; a++) {
        if ((o * 256 + a) % parts != part) continue;
        u64 index = 1000000 + ((u64)o << 24 | (u64)a << 12);
        int x = a < 256 ? a : pairValues[(a - 256) / PAIRS], y = a < 256 ? a : pairValues[(a - 256) % PAIRS];
        state = mix(index);
        int step = a < 256 ? 1 : 11;
        for (int n = a < 256 ? 0 : (int)below(11); n <= 300; n += step) run_case(only, o, x, y, (size_t)n, index + (u64)n);
        for (int i = 0; i < 2 && a < 256; i++) run_case(only, o, x, y, i ? 300 + below(2000) : 4096 * (1 + below(8)) - below(40), index + 1000 + (u64)i);
    }
    for (int e = 0; e < COUNT; e++) printf("calls %s %" PRIu64 " stopped %" PRIu64 " open %" PRIu64 "\n", entries[e].name, perEntry[e], stopsPer[e], openResults[e]);
    printf("total calls=%" PRIu64 " scratch=%" PRIu64 " failures=%" PRIu64 "\n", total, notes, failures);
    return failures != 0;
}
// Random documents in this process until the first difference.
static int seek(u64 seed, u64 count, int only) {
    handlers();
    seeking = 1;
    for (u64 i = 0; i < count; i++) fuzz_document(seed, i, only);
    printf("nothing after %" PRIu64 " calls\n", total);
    return 0;
}
static int find(const char *name);
// Functions that a sweep calls: the kernels and those below. A sweep of one
// function makes exactly the calls that the whole sweep makes of it, so each
// takes its random numbers from a state of its own.
static int swept(int e) {
    static const char *const more[] = {"numberEnd", "portableDigits", "portableFixed", "portableBinary", "portableNumber", "portableNumberRows",
        "portableHashRun", "portableHashSimple", "hashSpans", "hashSpansBytes", "portableRepeats", "portableRepeat", "portableUnescape", "hashDecode", "portableScan", "x_rows", "x_mixed", "x_named", "x_utf8"};
    for (size_t i = 0; i < sizeof more / sizeof *more; i++) if (!strcmp(entries[e].name, more[i])) return 1;
    return entries[e].hooked;
}
// The function of this name if the sweep of `only`, or of all, includes it.
static int chosen(const char *name, int only) {
    int e = find(name);
    if (e >= 0 && !swept(e)) { printf("total calls=0 scratch=0 failures=1: %s is swept but not listed\n", name); fflush(stdout); kill(getpid(), SIGKILL); }
    return e >= 0 && swept(e) && (only < 0 || only == e) ? e : -1;
}
static void own_state(u64 at, int e) { state = mix(at * 128 + (u64)e + 0x51ee9); }
// Every length up to 2100 and those around 65536, at any alignment against
// both guard pages, with all byte values, factors and starting hashes.
static void hash_sweep(int only) {
    int run = chosen("portableHashRun", only), simple = chosen("portableHashSimple", only), spans = chosen("hashSpans", only);
    if (run < 0 && simple < 0 && spans < 0) return;
    for (size_t i = 0; i < 2101 + 300; i++) for (int round = 0; round < (i > 120 && i < 330 ? 102 : 6); round++) {
        size_t n = i < 2101 ? i : 65536 - 150 + (i - 2101);
        state = mix(i * 64 + (u64)round);
        const u64 factors[] = {PRIME, 1, rnd() | 1, rnd() & ~1ull, rnd() | 1, chance(50) ? 0 : ~0ull};
        const u64 factor = factors[round < 6 ? round : 2 * (int)below(3)];
        const u64 seeds[] = {FNV, rnd(), 0, ~0ull};
        size_t before = below(40), after = chance(50) ? 0 : 1 + below(40);
        // Near the shortest strings cut into segments, take every alignment.
        if (round >= 6) { before = (size_t)(round - 6) / 2 % 16; after = round >= 70 ? 1 + (size_t)round % 16 : 0; }
        docLen = before + n + after;
        for (size_t j = 0; j < docLen; j++) doc[j] = (u8)rnd();
        Case c = {.text = doc, .n = docLen, .mode = round < 6 ? round % 3 : round % 2, .salt = rnd()};
        if (spans >= 0) {
            // Spans enough for the kernel, all near this length.
            c.entry = spans;
            u64 most = n > 2100 ? 9 : 8 + below(40), *w = contents[1];
            for (u64 k = 0; k < most; k++) {
                size_t size = k ? n - below(n < 9 ? n + 1 : 9) : n, from = k ? below(docLen - size + 1) : before;
                if (n > 2100 && k > 1) size = below(300);
                w[2 * k] = from;
                w[2 * k + 1] = size << 1;
            }
            c.value[1] = c.value[2] = 2 * most;
            c.value[3] = seeds[below(4)];
            c.value[4] = factor;
            c.value[5] = 2;
            contents[5][0] = rnd();
            contents[5][1] = rnd();
            put_text(&c);
            if (fails(&c, 0)) report(&c, 0, i);
            memset(c.value, 0, sizeof c.value);
        }
        own_state(i * 128 + (u64)round, 1);
        // A run has no quotes, backslashes or control bytes.
        for (size_t j = before; j < before + n; j++) if (doc[j] < 32 || doc[j] == '"' || doc[j] == '\\') doc[j] ^= 0x80;
        if (after && chance(70)) doc[before + n] = (u8)"\"\\\x1f"[below(3)];
        put_text(&c);
        c.value[1] = before;
        c.value[2] = seeds[below(4)];
        c.value[3] = factor;
        c.entry = run;
        if (run >= 0 && fails(&c, 0)) report(&c, 0, i);
        if (simple < 0) continue;
        own_state(i * 128 + (u64)round, 2);
        for (u64 k = below(4); k-- && n > 2;) {
            size_t j = before + below(n - 1);
            doc[j] = '\\';
            doc[j + 1] = (u8)"\"\\/bfnrtux"[below(10)];
        }
        put_text(&c);
        c.entry = simple;
        c.value[4] = 1;
        contents[4][0] = rnd();
        if (fails(&c, 0)) report(&c, 0, i);
    }
}
// Every short text over the alphabet of numbers, at the end of the text and
// well before it, where kernels read whole vectors.
static void number_sweep(int only) {
    static const char letters[] = "019-+.eE,";
    static const char *const names[] = {"numberEnd", "portableDigits", "portableFixed", "portableBinary", "portableNumber", "portableNumberRows"};
    int list[6], some = 0;
    for (int f = 0; f < 6; f++) some += (list[f] = chosen(names[f], only)) >= 0;
    if (!some) return;
    for (int i = 0; i < 9 * 9 * 9 * 9 * 9; i++) for (int far = 0; far < 2; far++) {
        size_t k = 0;
        u8 head[6];
        for (int j = i, d = 0; d < 5; d++, j /= 9) head[d] = (u8)letters[j % 9];
        int row = i % 3 == 0;
        if (row) doc[k++] = '[';
        memcpy(doc + k, head, 5);
        k += 5;
        // A kernel for long numbers asks for 80 bytes.
        if (far) { memset(doc + k, ' ', 120); k += 120; }
        docLen = k;
        state = mix((u64)i * 2 + (u64)far);
        Case c = {.text = doc, .n = k, .mode = (int)(rnd() % 3), .salt = rnd()};
        put_text(&c);
        for (int f = 0; f < 6; f++) {
            if ((f == 5) != row) continue;
            if ((c.entry = list[f]) < 0) continue;
            own_state((u64)i * 2 + (u64)far, c.entry);
            arguments(&c);
            c.value[1] = 0;
            if (fails(&c, 0)) report(&c, 0, (u64)i);
        }
    }
    // Numbers of up to 80 digits with a byte or two that may not belong there.
    for (u64 i = 0; i < 300000; i++) for (int f = 0; f < 5; f += 4) {
        if (list[f] < 0) continue;
        own_state(i, 700 + f);
        size_t before = chance(50) ? 0 : below(30), k = before, whole = chance(70) ? below(25) : below(70), places = chance(75) ? 1 + below(60) : 0;
        memset(doc, ' ', k);
        if (chance(20)) { doc[k++] = '0'; if (!places) places = 1 + below(60); }
        else { doc[k++] = (u8)('1' + below(9)); while (whole--) doc[k++] = (u8)('0' + below(10)); }
        if (places) { doc[k++] = '.'; if (chance(30)) for (size_t m = below(40); m--;) doc[k++] = '0'; while (places--) doc[k++] = (u8)('0' + below(10)); }
        if (chance(50)) k += (size_t)sprintf((char *)doc + k, "%c%s%0*d", "eE"[below(2)], (const char *[]){"", "+", "-"}[below(3)], (int)below(6), (int)below(400));
        for (u64 wrong = chance(20) ? 0 : 1 + below(2); wrong--;) {
            size_t at = before + below(k - before);
            u8 b = (u8)"0019.-+eE ,]:/a\x01\xb0"[below(17)];
            if (chance(50)) doc[at] = b;
            else if (chance(60)) { memmove(doc + at + 1, doc + at, k - at); doc[at] = b; k++; }
            else if (k - before > 1) { memmove(doc + at, doc + at + 1, k - at - 1); k--; }
        }
        u8 fill = (u8)", ]7}\n.e-0"[below(10)];
        for (size_t m = chance(80) ? 70 + below(40) : below(20); m--;) doc[k++] = fill;
        docLen = k;
        Case c = {.entry = list[f], .text = doc, .n = k, .mode = chance(60) ? AT_END : (int)below(3), .salt = rnd()};
        arguments(&c);
        c.value[1] = before;
        put_text(&c);
        if (fails(&c, 0)) report(&c, 0, i);
    }
}
// Records that end at the end of the text, for every width of a prefix and
// every length of a string that a kernel learns.
static void record_sweep(int only) {
    static const char *const names[] = {"portableRepeats", "portableRepeat", "x_rows"};
    int list[3], some = 0;
    for (int f = 0; f < 3; f++) some += (list[f] = chosen(names[f], only)) >= 0;
    if (!some) return;
    for (int key = 1; key < 23; key++) for (int length = 0; length < 52; length++) for (int shape = 0; shape < 6; shape++) {
        state = mix((u64)key * 1024 + (u64)length * 8 + (u64)shape);
        size_t k = 0;
        int wrapped = shape & 1;
        if (wrapped) k += (size_t)sprintf((char *)doc, "{\"data\":");
        doc[k++] = '[';
        for (int i = 0; i < 9; i++) {
            if (i) doc[k++] = ',';
            doc[k++] = '{';
            if (shape / 2 == 1) k += (size_t)sprintf((char *)doc + k, "\"n\":%d,", i * 7919);
            k += (size_t)sprintf((char *)doc + k, "\"%.*s\":\"", key, "abcdefghijklmnopqrstuvwxyz");
            memset(doc + k, 's', (size_t)length);
            k += (size_t)length;
            doc[k++] = '"';
            if (shape / 2 == 2) k += (size_t)sprintf((char *)doc + k, ",\"p\":%d", i);
            doc[k++] = '}';
        }
        doc[k++] = ']';
        if (wrapped) doc[k++] = '}';
        // Also without the brackets, in the middle of a string.
        for (int lost = 0; lost < 12; lost++) {
            docLen = k - (size_t)lost;
            Case c = {.text = doc, .n = docLen, .mode = AT_END, .salt = rnd()};
            put_text(&c);
            for (int f = 0; f < 3; f++) {
                if ((c.entry = list[f]) < 0) continue;
                own_state((u64)(((key * 64 + length) * 8 + shape) * 16 + lost), c.entry);
                arguments(&c);
                if (fails(&c, 0)) report(&c, 0, (u64)key);
            }
        }
    }
}
// Records with members in any order, beside names that are almost the same.
static size_t some_space(size_t k, int style) {
    for (u64 j = style == 0 ? 0 : style == 1 ? 1 : below(4) ? below(2) : below(70); j--;) doc[k++] = (u8)(style < 2 || chance(70) ? ' ' : "\t\n\r"[below(3)]);
    return k;
}
static size_t some_value(size_t k, int deep) {
    static const char *const plain[] = {"0", "7", "10", "1234567", "12345678", "123456789012345678", "9223372036854775807", "9223372036854775808",
        "18446744073709551615", "18446744073709551616", "99999999999999999999", "-1", "-0", "1.5", "2e3", "-12.25E-7", "1234567.5", "12345678e1", "true", "false",
        "null", "\"\"", "\"text\"", "\"a\\n\"", "\"\\\\\"", "\"\\\"\"", "\" \\\" \\\\ \"", "\"\\u0041\"", "\"\\ud83d\\ude00 x\"", "\"{\\\"a\\\":[1,2]}\"",
        "[]", "{}", "[ ]", "{ }", "[1,2]", "{\"a\":1}", "[[],{}]", "{\"a\":{\"b\":[1,{}]}}", "[\"]\",\"}\"]"};
    if (deep) {
        int levels = chance(50) ? 1 + (int)below(8) : 118 + (int)below(12), from = (int)k;
        for (int i = 0; i < levels; i++) { if (chance(50)) doc[k++] = '['; else k += (size_t)sprintf((char *)doc + k, "{\"%c\":", (int)('a' + below(3))); }
        size_t opened = k;
        k += (size_t)sprintf((char *)doc + k, "%s", plain[below(sizeof plain / sizeof *plain)]);
        for (size_t i = opened; i-- > (size_t)from;) if (doc[i] == '[') doc[k++] = ']'; else if (doc[i] == '{') doc[k++] = '}';
        return k;
    }
    if (chance(20)) { doc[k++] = '"'; size_t n = below(chance(80) ? 20 : 200); memset(doc + k, 's', n); k += n; doc[k++] = '"'; return k; }
    if (chance(10)) {
        // Longer than any window that a kernel takes a number from.
        if (chance(40)) doc[k++] = '-';
        doc[k++] = (u8)('1' + below(9));
        for (size_t n = below(50); n--;) doc[k++] = (u8)('0' + below(10));
        if (chance(70)) { doc[k++] = '.'; for (size_t n = 1 + below(50); n--;) doc[k++] = (u8)('0' + below(10)); }
        if (chance(40)) k += (size_t)sprintf((char *)doc + k, "%c%s%0*d", "eE"[below(2)], (const char *[]){"", "+", "-"}[below(3)], (int)below(20), (int)below(200));
        return k;
    }
    return k + (size_t)sprintf((char *)doc + k, "%s", plain[below(sizeof plain / sizeof *plain)]);
}
// scan.utf8 reads a range of bytes that may touch the page behind it or in front
// of it. What lies around it must not matter: often that is the rest of a cut
// character. Put a sequence at a random place of a range of up to 40 bytes,
// mostly below 19, where the kernel has a path of its own.
static void range_case(int e, const u8 *seq, size_t k, u64 index) {
    static const u8 *const pieces[] = {(const u8 *)"a", (const u8 *)"\xc3\xa9", (const u8 *)"\xe4\xba\xac", (const u8 *)"\xf0\x9f\x8c\x8a", (const u8 *)"\x7f", (const u8 *)" "};
    size_t n = chance(80) ? below(19) : below(41), front = chance(50) ? 0 : 1 + below(20), behind = chance(50) ? 0 : 1 + below(20), at = front;
    if (n < k) n = k;
    size_t place = front + below(n - k + 1), end = front + n;
    for (size_t i = 0; i < front + n + behind; i++) doc[i] = (u8)(0x80 + below(64));
    int plain = chance(50);
    for (int half = 0; half < 2; half++) {
        size_t stop = half ? end : place;
        if (half) at = place + k;
        while (at < stop) {
            const u8 *piece = pieces[plain ? 0 : below(6)];
            size_t size = strlen((const char *)piece);
            if (at + size > stop) { doc[at++] = 'z'; continue; }
            memcpy(doc + at, piece, size);
            at += size;
        }
    }
    memcpy(doc + place, seq, k);
    if (chance(20) && front) doc[front - 1] = (u8[]){0xc3, 0xe4, 0xf0, 0xff, 0}[below(5)];
    docLen = front + n + behind;
    Case c = {.entry = e, .text = doc, .n = docLen, .mode = behind ? front ? (int)below(3) : AT_START : chance(80) ? AT_END : (int)below(3), .salt = rnd()};
    c.value[1] = front;
    c.value[2] = end;
    put_text(&c);
    if (fails(&c, 0)) report(&c, 0, index);
    if (index % 16) return;
    // Ranges that are empty, turned around or end outside.
    const u64 far[] = {0, 1, front, end, docLen - 1, docLen, docLen + 1, docLen + 18, 1ull << 32, 1ull << 63, ~0ull, ~0ull - 7};
    c.value[1] = far[below(12)];
    c.value[2] = far[below(12)];
    if (fails(&c, 0)) report(&c, 0, index);
}
static void range_sweep(int only) {
    int e = chosen("x_utf8", only);
    if (e < 0) return;
    static const u8 edges[] = {0, 1, 0x7f, 0x80, 0x8f, 0x90, 0x9f, 0xa0, 0xbf, 0xc0, 0xc1, 0xc2, 0xdf, 0xe0, 0xe1, 0xec, 0xed, 0xee, 0xef, 0xf0, 0xf1, 0xf3, 0xf4, 0xf5, 0xf8, 0xff, 'a'};
    // PROBE_RANGES asks for the longer run: every three bytes, and more of four.
    const char *more = getenv("PROBE_RANGES");
    u64 rounds2 = more ? 40 : 6, count4 = more ? 20000000 : 400000, index = 0;
    u8 seq[4];
    state = mix(0x0f8 + (more ? strtoull(more, 0, 10) : 0));
    for (u64 r = 0; r < rounds2; r++) for (u64 v = 0; v < 1 << 16; v++) {
        seq[0] = (u8)(v >> 8);
        seq[1] = (u8)v;
        range_case(e, seq, r % 3 ? 2 : 1, index++);
    }
    for (u64 v = 0; more && v < 1 << 24; v++) {
        seq[0] = (u8)(v >> 16);
        seq[1] = (u8)(v >> 8);
        seq[2] = (u8)v;
        range_case(e, seq, 3, index++);
    }
    for (u64 v = 0; v < count4; v++) {
        u64 z = rnd();
        // Any four edges, or a start that needs three or four bytes and any others.
        for (int i = 0; i < 4; i++) seq[i] = z & 1 ? edges[(z >> (8 * i + 8)) % sizeof edges] : (u8)(z >> (8 * i + 8));
        if (!(z & 1)) { seq[0] = (u8)(0xe0 + seq[0] % 0x15); if (z & 2) { seq[2] = 0x80 | (seq[2] & 63); seq[3] = 0x80 | (seq[3] & 63); } }
        range_case(e, seq, z & 1 && z & 4 ? 3 : 4, index++);
    }
}
static void named_sweep(int only) {
    int entry = chosen("x_named", only);
    if (entry < 0) return;
    static const u8 sizes[] = {1, 2, 3, 7, 8, 9, 15, 16, 17, 23, 24, 25, 31, 32, 33, 40};
    static const u8 counts[] = {1, 1, 2, 3, 3, 5, 7, 8, 8, 9, 12, 0};
    for (int round = 0; round < 150000; round++) {
        state = mix((u64)round + 5555555);
        u8 name[16][48];
        size_t length[16], many = counts[below(sizeof counts)], family = sizes[below(sizeof sizes)];
        int alike = chance(50);
        Case c = {.entry = entry, .text = doc, .mode = chance(70) ? AT_END : (int)below(3), .salt = rnd()};
        for (size_t j = 0; j < many; j++) {
            length[j] = alike ? family : sizes[below(sizeof sizes)];
            for (size_t k = 0; k < length[j]; k++) name[j][k] = (u8)(alike ? k < 8 || k + 8 >= length[j] ? 'a' + k % 4 : 'a' + below(2) : 'a' + below(4));
            if (alike && length[j] < 18) name[j][below(length[j])] = (u8)('a' + below(26));
            if (chance(1)) length[j] = 0;
            memcpy(c.key + c.keyLen, name[j], length[j]);
            c.keyLen += length[j];
            if (j + 1 < many) c.key[c.keyLen++] = '\n';
        }
        size_t k = chance(40) ? 16 : below(40);
        memset(doc, ' ', k);
        size_t start = k, records = chance(20) ? 1 : 1 + below(30);
        int style = (int)below(3), clean = chance(60);
        for (size_t r = 0; r < records && k < 12000; r++) {
            if (r) { k = some_space(k, style); doc[k++] = ','; k = some_space(k, style); }
            doc[k++] = '{';
            size_t members = chance(5) ? 0 : many + below(4), turn = chance(50) ? below(many + 1) : 0;
            for (size_t m = 0; m < members; m++) {
                if (m) doc[k++] = ',';
                k = some_space(k, style);
                doc[k++] = '"';
                size_t j = many ? (m + turn) % many : 0;
                int wanted = many && m < many && chance(93);
                if (many && (wanted || chance(60))) {
                    memcpy(doc + k, name[j], length[j]);
                    // Another key with the same ends, one byte apart.
                    if (!wanted && length[j]) doc[k + (length[j] > 16 && chance(70) ? 8 + below(length[j] - 16) : below(length[j]))] = (u8)('a' + below(3));
                    k += length[j];
                    if (!clean && length[j] && chance(3)) k = k - 1 + (size_t)sprintf((char *)doc + k - 1, "\\u%04x", name[j][length[j] - 1]);
                } else for (size_t z = below(36); z--;) doc[k++] = (u8)('a' + below(4));
                doc[k++] = '"';
                k = some_space(k, style);
                doc[k++] = ':';
                k = some_space(k, style);
                if (wanted && chance(clean ? 90 : 50)) k += (size_t)sprintf((char *)doc + k, "%" PRIu64, rnd() >> below(64));
                else k = some_value(k, chance(12));
                k = some_space(k, style);
            }
            doc[k++] = '}';
        }
        size_t last_ = k;
        k = some_space(k, style);
        if (chance(85)) doc[k++] = ']';
        if (chance(80)) { size_t n = below(chance(50) ? 40 : 300); memset(doc + k, chance(70) ? ' ' : 'x', n); k += n; }
        if (chance(35)) { size_t at = start + below(last_ - start); if (chance(70)) doc[at] = (u8)"\"\\,:]}{[ x1\n\x01-.e"[below(17)]; else { memmove(doc + at, doc + at + 1, k - at - 1); k--; } }
        if (chance(10)) k = start + below(k - start + 1);
        docLen = c.n = k;
        c.value[2] = start;
        c.value[3] = many ? below(many + 1) : 0;
        c.value[4] = 201;
        c.value[5] = many;
        size_t rows = chance(70) ? records : below(records + 1);
        u64 before = many * below(3);
        c.value[6] = before + many * rows + (chance(20) && many ? below(many) : 0);
        c.value[7] = 3;
        memset(contents[4], 0, 8 * 201);
        memset(contents[5], 0, 8 * (many + 1));
        for (u64 j = 0; j < c.value[6]; j++) contents[6][j] = mix(c.salt + j);
        contents[7][0] = before;
        contents[7][1] = 0;
        contents[7][2] = chance(70) ? ~0ull : below(records + 2);
        // Arguments that no caller in the library passes.
        if (chance(8)) {
            int bad = (int)below(7);
            if (bad == 0) c.value[2] = hostile(c.n);
            if (bad == 1) c.value[3] = hostile(many);
            if (bad == 2) c.value[4] = below(201);
            if (bad == 3) c.value[5] = below(many + 3);
            if (bad == 4) contents[7][0] = hostile(c.value[6]);
            if (bad == 5) c.value[7] = below(3);
            if (bad == 6) contents[5][below(many + 1)] = rnd();
        }
        put_text(&c);
        if (fails(&c, 0)) report(&c, 0, (u64)round);
    }
}
// The text in doc from a brace on through both ways into the record kernel.
static void record_case(int mixed, int named, size_t start, size_t records, u64 i) {
    Case c = {.text = doc, .n = docLen, .mode = chance(70) ? AT_END : (int)below(3), .salt = rnd()};
    put_text(&c);
    u64 wanted = below(4), most = chance(70) ? 40 : below(records + 2);
    if (mixed >= 0) {
        c.entry = mixed;
        c.value[1] = start;
        c.value[2] = wanted;
        c.value[3] = most;
        if (fails(&c, 0)) report(&c, 0, i);
    }
    if (named < 0) return;
    c.entry = named;
    c.keyLen = 5;
    memcpy(c.key, "n\np\nx", 5);
    c.value[1] = 0;
    c.value[2] = start;
    c.value[3] = wanted;
    c.value[4] = 201;
    c.value[5] = 3;
    c.value[6] = 3 * records;
    c.value[7] = 3;
    memset(contents[4], 0, 8 * 201);
    memset(contents[5], 0, 8 * 4);
    for (u64 j = 0; j < c.value[6]; j++) contents[6][j] = mix(c.salt + j);
    contents[7][0] = contents[7][1] = 0;
    contents[7][2] = most;
    if (fails(&c, 0)) report(&c, 0, i);
}
// Records with a value that fills the list of a kernel many times over, so the
// list runs out at any point of a string or of nested containers.
static void long_member_sweep(int only, u64 count) {
    static const char *const escapes[] = {"\\\"", "\\\\", "\\n", "\\/", "\\\" ", "\\\\x", "\\\"\\\\", "\\u0041", "\\ud83d\\ude00", "a\\t", "\\\"  \\\\", ", \\\"", "]\\\"", "\\b:", "\\\":"};
    static const char *const items[] = {"1,", "[],", "{},", "\"a\",", "[1,2],", "{\"n\":5},", "{\"p\":[1]},", "\"\\\"\",", "[[1]],", "true,", "{\"k\":\"]\"},",
        // A requested name in an inner object, with space that the fast path leaves out.
        "{  \"n\" : 5},", "{\"k\":1,\n  \"p\" :  2},", "{ \"x\"  :{\t\t\"n\":1 } },", "[  1 , 2 ],", "{  },"};
    enum { ITEMS = sizeof items / sizeof *items };
    int mixed = chosen("x_mixed", only), named = chosen("x_named", only);
    if (mixed < 0 && named < 0) return;
    for (u64 i = 0; i < count; i++) {
        state = mix(i + 0x10e6);
        size_t k = 16 + below(chance(50) ? 64 : 1);
        memset(doc, ' ', k);
        size_t start = k, records = 1 + below(3);
        for (size_t r = 0; r < records; r++) {
            if (r) doc[k++] = ',';
            doc[k++] = '{';
            static const char *const names[] = {"n", "p", "x", "s", "long"};
            size_t turn = below(5), members = 2 + below(4), at = below(members);
            for (size_t m = 0; m < members; m++) {
                k += (size_t)sprintf((char *)doc + k, "%s\"%s\":", m ? "," : "", names[(m + turn) % 5]);
                if (m != at) { k += (size_t)sprintf((char *)doc + k, "%d", (int)below(5000)); continue; }
                // Few kinds of parts, and now and then any other.
                size_t parts = below(chance(50) ? 130 : 1400), first = below(15), second = below(15), rare = chance(50) ? 0 : 1 + below(40), kinds[] = {below(ITEMS), below(ITEMS)};
                if (chance(75)) {
                    doc[k++] = '"';
                    for (size_t z = below(70); z--;) doc[k++] = 'a';
                    for (size_t z = 0; z < parts; z++) k += (size_t)sprintf((char *)doc + k, "%s", escapes[rare && !below(rare) ? below(15) : z & 1 ? first : second]);
                    for (size_t z = below(70); z--;) doc[k++] = 'b';
                    doc[k++] = '"';
                } else {
                    size_t deep = chance(80) ? below(6) : 58 + below(10);
                    if (chance(40)) parts = below(4);
                    for (size_t z = 0; z < deep; z++) doc[k++] = '[';
                    doc[k++] = '[';
                    for (size_t z = 0; z < parts; z++) k += (size_t)sprintf((char *)doc + k, "%s", items[rare && !below(rare) ? below(ITEMS) : z & 1 ? kinds[0] : kinds[1]]);
                    k += (size_t)sprintf((char *)doc + k, "0]");
                    for (size_t z = 0; z < deep; z++) doc[k++] = ']';
                }
            }
            doc[k++] = '}';
        }
        if (chance(30)) { size_t at = start + below(k - start); doc[at] = (u8)"\"\\,:]}{[ x1\nu"[below(13)]; }
        doc[k++] = ']';
        size_t rest = chance(80) ? 192 + below(300) : below(200);
        memset(doc + k, ' ', rest);
        docLen = k + rest;
        record_case(mixed, named, start, records, i);
    }
}
// One value of a record, most of them no JSON, with good records behind it. A
// kernel leaves the last records to its body, which would hide what it accepts.
static void odd_member_sweep(int only, u64 count) {
    static const char *const values[] = {
        "1.", "1.e5", "1e", "1e+", "1e-", "-", "-.5", ".5", "01", "-01", "00", "0.", "-0.", "0e", "0.5", "0e5", "1.5.2", "1..2", "1e5e1", "1e5.5",
        "12345678.", "12345678e", "12345678.5e", "12345678.5e+", "12345678.5", "12345678e5", "123456789012345678901.", "123456789012345678901e-",
        "-12345678.", "+1", "0x1", "1a", "12345678a", "1 2", "1\0112", "1-2", "1+2", "1.5-", "--1", "-a", "-\"a\"", "tru", "truee", "true1", "nul",
        "nulll", "fals", "falsee", "TRUE", "t", "true false", "null\"a\"", "\"a", "a\"", "\"a\"b", "\"a\"\"b\"", "\"a\" \"b\"", "\"a\"\\n\"",
        "\"a\"\"\\n\"", "\"a\" \\\"", "\"a\" \\\"b\"", "\"a\\nb\"c\\n\"", "\"a\\\"b\" \"c\"", "\"a\\\"\" \"", "\"a\\\"\"", "\"\\\"\"", "\"\\\"\\\"",
        "\"\\\\\"", "\"\\\\\\\"", "\"\\\\\" \"\\\\\"", "\"\\x\"", "\"\\0\"", "\"\\a\"", "\"\\A\"", "\"\\ \"", "\"\\\"", "\"\\u\"", "\"\\u12\"",
        "\"\\u12g4\"", "\"\\u0041\"", "\"\\U0041\"", "\"\\ud800\"", "\"\\ud83d\\ude00\"", "\"\\ude00\"", "\"\\ud83d\\n\"", "\"\\n\\u004\"",
        "\"\\n\\ud800\"", "\"\001\"", "\"a\037\"", "\"\\\001\"", "\"a\012b\"", "\"\\n\011\"", "\001", "\\", "\\n", "\\\"a\"", "\"\\\303\251\"",
        "\"\\\342\202\254\"", "\"\\\334\200\"", "\"\\\346\227\245\"", "\"\\\356\200\200\"", "\"\\\362\200\200\200\"", "\"\\\364\200\200\200\"",
        "\"a\\n\\\342\202\254\"", "\"\303\251\"", "\"\177\"", "\"\\\177\"", "[", "{", "[1", "{\"a\":1", "[1}", "{\"a\":1]", "[[1}]", "[[1]", "[1]]",
        "{\"a\":[1}]", "[1,]", "[,1]", "[,]", "[1 2]", "[1,,2]", "[:1]", "[1:2]", "[}", "[1,}", "{]", "{1}", "{\"a\"}", "{\"a\":}", "{\"a\":1,}",
        "{,\"a\":1}", "{\"a\":1 \"b\":2}", "{\"a\" 1}", "{\"a\"::1}", "{\"a\":1:2}", "{a:1}", "{\"a\":1,\"b\"}", "{\"a\":1,2}", "[{}]", "[[],]",
        "[{},]", "[{},{}]", "[[]]", "{\"a\":{}}", "{}{}", "[][]", "[] []", "{} []", "[]1", "{}\"a\"", "[1]x", "[]x", "[ ]", "{ }", "{\"n\":1}",
        "{  \"n\" : 5 }", "{\"k\":1,  \"p\" :2}", "[{  \"x\" :1}]", "[  ]", "{ \"n\":1, \"n\" :2}", "", " ", "  ", ",", ":", "}", "]",
    };
    static const char *const names[] = {"n", "p", "x", "s", "long", "N"}, *const spaces[] = {"", "", "", " ", "  ", "\n\t ", "         "};
    enum { VALUES = sizeof values / sizeof *values };
    int mixed = chosen("x_mixed", only), named = chosen("x_named", only);
    if (mixed < 0 && named < 0) return;
    for (u64 i = 0; i < count; i++) {
        state = mix(i + 0x0dd5);
        size_t k = 16 + below(chance(50) ? 260 : 1);
        memset(doc, ' ', k);
        size_t start = k, good = below(4), records = good + 1 + below(8), at = below(4), wide = chance(30);
        for (size_t r = 0; r < records; r++) {
            if (r) doc[k++] = ',';
            doc[k++] = '{';
            size_t turn = below(6), members = r == good ? at + 1 + below(3) : 1 + below(4);
            for (size_t m = 0; m < members; m++) {
                int odd = r == good && m == at;
#define GAP (wide ? spaces[below(7)] : "")
                k += (size_t)sprintf((char *)doc + k, "%s%s\"%s\"%s:%s", m ? "," : "", GAP, names[(m + turn) % 6], GAP, GAP);
                static const char *const around[] = {"%s", "%s", "%s", "[%s]", "[1,%s]", "[%s,2]", "{\"n\":%s}", "{\"k\":1,\"p\":%s}", "[[%s]]"};
                if (odd) k += (size_t)sprintf((char *)doc + k, around[below(9)], values[i % VALUES]);
                else k += (size_t)sprintf((char *)doc + k, "%d", (int)below(chance(50) ? 100 : 100000000));
                k += (size_t)sprintf((char *)doc + k, "%s", GAP);
            }
            doc[k++] = '}';
        }
        doc[k++] = ']';
        size_t rest = chance(90) ? 192 + below(300) : below(200);
        memset(doc + k, ' ', rest);
        docLen = k + rest;
        record_case(mixed, named, start, records, i);
    }
}
// A string that ends around the end of a window of the record kernel, where it
// carries its state over, with each end and what follows at each place there.
static void window_edge_sweep(int only) {
    static const char *const tails[] = {
        "\\\",\"n\":5}", "\\\"\",\"n\":5}", "\\\\\",\"n\":5}", "\\\\\\\",\"n\":5}", "\\\\\\\"\",\"n\":5}", "\\u0041\",\"n\":5}", "\\n\\\",\"n\":5}",
        "\\x\",\"n\":5}", "\",\"n\":5}", "\" , \"n\" : 5 }", "\"  ,  \"n\"  :  5  }", "\",\"n\":  12345}", "\",\"x\":[1 , 2],\"n\":7}",
        "\",\"x\":{ \"n\" :1},\"n\":7}", "\",\"x\":[  ],\"n\":7}", "\",\"n\":12 34}", "\",\"n\":5 5}", "\" x,\"n\":5}", "\" \"n\":5}", "\",\"n\":5,}",
        "\",  ,\"n\":5}", "\",\"n\":123456789012}", "\",\"x\":\"\\\"\",\"n\":5}", "\",\"x\":\"\\\\\",\"n\":5}", "\",\"n\" 5}", "\",\"n\":1  ]",
        "\"  }",
    };
    static const size_t edges[] = {64, 256, 768, 1792, 3840, 5888};
    int mixed = chosen("x_mixed", only), named = chosen("x_named", only);
    if (mixed < 0 && named < 0) return;
    for (size_t e = 0; e < sizeof edges / sizeof *edges; e++)
        for (size_t t = 0; t < sizeof tails / sizeof *tails; t++)
            for (size_t pad = edges[e] - 60; pad < edges[e] + 4; pad++)
                for (int filler = 0; filler < 3; filler++) {
                    state = mix(pad * 64 + t * 4 + (size_t)filler + 0xed9e);
                    memset(doc, ' ', 16);
                    size_t k = 16 + (size_t)sprintf((char *)doc + 16, "{\"s\":\"");
                    // Plain bytes, escapes throughout, or some of both.
                    for (size_t z = 0; z < pad; z++) doc[k++] = filler == 1 || (filler == 2 && z < 90 + (pad & 1)) ? (pad - z) & 1 ? 'n' : '\\' : 'a';
                    if ((pad & 1) && filler) doc[22] = 'n';
                    k += (size_t)sprintf((char *)doc + k, "%s,{\"n\":1,\"p\":2},{\"p\":3},{\"s\":4}]", tails[t]);
                    memset(doc + k, ' ', 260);
                    docLen = k + 260;
                    record_case(mixed, named, 16, 4, pad);
                }
}
// Strings with escapes in rows, decoded into buffers with little room.
static size_t some_escape(size_t k, int kind) {
    static const char *const hex[] = {"0123456789abcdef", "0123456789ABCDEF", "0123456789abCDeF"};
    static const u32 tops[] = {0x80, 0x800, 0xd800, 0xe000, 0x10000};
    u32 unit[2] = {0}, many = 1;
    if (chance(1)) {
        // No escape, but a whole character behind the backslash. Its first
        // byte may be one of the letters with other high bits.
        u8 c = (u8)(0xc2 + below(0xf5 - 0xc2));
        doc[k++] = '\\';
        doc[k++] = c;
        for (int n = c < 0xe0 ? 1 : c < 0xf0 ? 2 : 3, j = 0; j < n; j++) doc[k++] = (u8)(j ? 0x80 : c == 0xe0 ? 0xa0 : c == 0xf0 ? 0x90 : 0x80 + below(c == 0xf4 || c == 0xed ? 16 : 64));
        return k;
    }
    if (kind == 0) { doc[k++] = '\\'; doc[k++] = (u8)"\"\\/bfnrt"[below(8)]; return k; }
    if (kind == 4) { unit[0] = 0xd800 + (u32)below(1024); unit[1] = 0xdc00 + (u32)below(1024); many = 2; }
    else if (kind == 5) unit[0] = 0xd800 + (u32)below(2048);
    else if (chance(20)) unit[0] = (tops[below(5)] - (u32)below(2)) & 0xffff;
    else unit[0] = kind == 1 ? 1 + (u32)below(127) : kind == 2 ? 0x80 + (u32)below(0x780) : 0x800 + (u32)below(0xd000);
    for (u32 i = 0; i < many; i++) {
        const char *digits = hex[below(3)];
        doc[k++] = '\\';
        doc[k++] = 'u';
        for (int j = 12; j >= 0; j -= 4) doc[k++] = (u8)digits[unit[i] >> j & 15];
    }
    return k;
}
static void decode_case(int entry, size_t start, size_t end, u64 index, int wide) {
    Case c = {.entry = entry, .text = doc, .n = docLen, .mode = chance(60) ? AT_END : (int)below(3), .salt = rnd()};
    Str r = read_string(doc, docLen, start - 1, 0, 0);
    u64 at = chance(50) ? 0 : below(80), size = r.end ? r.size : end - start;
    c.value[1] = start;
    c.value[2] = end;
    c.value[3] = at + size + (wide ? 128 + below(200) : chance(40) ? 0 : chance(50) ? below(20) : below(300));
    if (!wide && chance(5)) c.value[3] = below(c.value[3] + 1);
    c.value[4] = at;
    put_text(&c);
    if (fails(&c, 0)) report(&c, 0, index);
}
static void escape_sweep(int only) {
    static const char *const names[] = {"portableUnescape", "hashDecode"};
    for (int f = 0; f < 2; f++) {
        int entry = chosen(names[f], only);
        if (entry < 0) continue;
        // Every code unit in each of four places, then every byte in place of
        // each byte of an escape, and then any mixture.
        enum { UNITS = 4 * 65536, BYTES = 5 * 6 * 256 * 12, MIXED = 250000 };
        for (u64 i = 0; i < UNITS + BYTES + MIXED; i++) {
            state = mix(i + 777777777);
            size_t k = chance(50) ? 0 : below(140), start, end, places[6];
            memset(doc, ' ', k);
            doc[k++] = '"';
            start = k;
            for (size_t n = chance(30) ? 0 : below(chance(70) ? 70 : 200); n--;) doc[k++] = (u8)(chance(90) ? 'a' + below(26) : 0xc3 - 0x80 * (n & 1));
            if (i < UNITS + BYTES) {
                u64 lane = i < UNITS ? i >> 16 : (i - UNITS) % 5;
                for (u64 j = 0; j < 5; j++) {
                    places[j] = k;
                    if (j != lane || i >= UNITS) k = some_escape(k, 1 + (int)below(3));
                    else k += (size_t)sprintf((char *)doc + k, chance(50) ? "\\u%04x" : "\\u%04X", (unsigned)(i & 65535));
                }
                if (i >= UNITS) doc[places[lane] + (i - UNITS) / 5 % 6] = (u8)((i - UNITS) / 30);
            } else {
                int shape = (int)below(4), kind = (int)below(5);
                for (size_t n = 1 + below(chance(70) ? 12 : 60); n--;) {
                    k = some_escape(k, shape == 0 ? kind : chance(1) ? 5 : (int)below(5));
                    size_t apart = shape < 2 ? 0 : shape == 2 ? below(5) : chance(80) ? below(20) : below(150);
                    memset(doc + k, 'm', apart);
                    k += apart;
                }
                if (chance(15)) { size_t j = start + below(k - start); if (chance(60)) doc[j] = (u8)"\\u\"gG/:@`\x01\x80 0"[below(13)]; else { memmove(doc + j, doc + j + 1, k - j - 1); k--; } }
            }
            // Kernels want room behind the escapes, so give it to most.
            int wide = i < UNITS || chance(60);
            size_t n = chance(40) ? 0 : below(chance(60) ? 20 : 160);
            memset(doc + k, chance(80) ? 't' : '0', n);
            k += n;
            end = k;
            doc[k++] = '"';
            n = wide ? 128 + below(70) : chance(30) ? 0 : below(chance(50) ? 20 : 200);
            memset(doc + k, chance(60) ? ' ' : '\\', n);
            docLen = k + n;
            // An earlier quote ends the string.
            Str r = read_string(doc, docLen, start - 1, 0, 0);
            if (r.end && chance(95)) end = r.end - 1;
            else if (!r.end && chance(20)) end = start + below(end - start + 1);
            // The range may also end inside an escape.
            if (chance(5)) end = start + below(docLen - start + 1);
            decode_case(entry, start, end, i, wide);
        }
    }
}
// Nested values beside every kind of text, for the scan of one value.
static size_t some_tree(size_t k, size_t limit, int levels, int style) {
    int kind = levels == 0 ? 0 : (int)below(4);
    if (kind < 2 || k > limit) {
        if (chance(25)) { doc[k++] = '"'; for (size_t n = 1 + below(4); n--;) { k = some_escape(k, (int)below(5)); for (size_t m = below(chance(80) ? 6 : 90); m--;) doc[k++] = (u8)"ab[]{},: :"[below(10)]; } doc[k++] = '"'; return k; }
        return some_value(k, 0);
    }
    doc[k++] = kind == 2 ? '[' : '{';
    size_t members = chance(15) ? 0 : 1 + below(chance(80) ? 4 : 40);
    for (size_t m = 0; m < members; m++) {
        if (m) { doc[k++] = ','; if (k > limit) { doc[k++] = '"'; doc[k++] = '"'; if (kind == 3) { doc[k++] = ':'; doc[k++] = '0'; } break; } }
        k = some_space(k, style);
        if (kind == 3) {
            doc[k++] = '"';
            if (chance(15)) k = some_escape(k, (int)below(5));
            for (size_t n = below(chance(80) ? 9 : 70); n--;) doc[k++] = (u8)('a' + below(26));
            doc[k++] = '"';
            k = some_space(k, style);
            doc[k++] = ':';
            k = some_space(k, style);
        }
        k = some_tree(k, limit, levels - 1, style);
        k = some_space(k, style);
    }
    if (!members) k = some_space(k, style);
    doc[k++] = kind == 2 ? ']' : '}';
    return k;
}
static void scan_sweep(int only) {
    int entry = chosen("portableScan", only);
    if (entry < 0) return;
    for (u64 round = 0; round < 250000; round++) {
        own_state(round, 77);
        size_t start = chance(30) ? 0 : below(140), k = start, limit = start + (chance(50) ? 40 : chance(70) ? 400 : 9000);
        u64 around = chance(75) ? below(4) : 110 + below(20);
        memset(doc, chance(50) ? ' ' : '\\', k);
        if (chance(25)) {
            // A chain of containers about as deep as allowed.
            size_t most = 125 + below(7), levels = chance(20) ? below(200) : most > around ? most - around : 1 + below(3), from = k;
            for (size_t i = 0; i < levels; i++) {
                if (chance(50)) doc[k++] = '['; else { doc[k++] = '{'; k += (size_t)sprintf((char *)doc + k, "\"%.*s\":", (int)below(3), "ab"); }
                if (chance(4)) k = some_space(k, 2);
            }
            size_t opened = k;
            if (chance(80)) k = some_value(k, 0); else k += (size_t)sprintf((char *)doc + k, chance(50) ? "[]" : "{}");
            for (size_t i = opened; i-- > from;) if (doc[i] == '[' || doc[i] == '{') { doc[k++] = doc[i] + 2; if (chance(4)) k = some_space(k, 2); }
        } else do { k = start; k = some_tree(k, limit, 1 + (int)below(6), (int)below(3)); } while (doc[start] != '[' && doc[start] != '{');
        size_t end = k;
        if (chance(45)) {
            size_t at = start + below(end - start);
            if (chance(60)) doc[at] = (u8)"\"\\,:]}{[ x1\n\x01-.e\x80\x1f"[below(18)];
            else if (chance(50)) { memmove(doc + at, doc + at + 1, k - at - 1); k--; }
            else { memmove(doc + at + 1, doc + at, k - at); doc[at] = (u8)"\"\\,:]}{[ x1\n\x01-.e"[below(16)]; k++; }
        }
        if (chance(10)) k = start + 1 + below(k - start);
        else for (size_t n = chance(40) ? 0 : below(chance(50) ? 70 : 300); n--;) doc[k++] = (u8)(chance(50) ? ' ' : "\"\\,]}[{1a\n"[below(10)]);
        docLen = k;
        Case c = {.entry = entry, .text = doc, .n = k, .mode = chance(70) ? AT_END : (int)below(3), .salt = rnd()};
        c.value[1] = start;
        c.value[2] = around;
        put_text(&c);
        if (fails(&c, 0)) report(&c, 0, round);
    }
}
// Values of up to about 64 bytes with 256 bytes of text from their start, some
// with one less: a kernel can walk those without listing their tokens. Every
// ASCII byte in every place, a few more bytes put in, and each byte left out.
static void near_sweep(int only) {
    static const char *const values[] = {
        "[]", "{}", "[1]", "[1,2,3]", "[-1.5, 2.25,0]", "[0,0.0,-0,-0.5]", "[12345678]", "[123456789]", "[1234567812345678,1]", "[12345678123456781]",
        "[0.12345678]", "[0.1234567812345678,2]", "[0.12345678123456781]", "[12345678.5,0.5]", "[1e5,2E-3]", "[true,false,null]", "[false]", "[null, true]",
        "[\"a\",\"b\"]", "[\"\",\"\"]", "[\"a\\n\"]", "[\"]\",\"[[[\"]", "[\"}{\", \"]]]]\",[]]", "[\"0123456789abcde\"]", "[\"0123456789abcdef\"]", "[\"0123456789abcdefg\"]",
        "[\"0123456789abcdef0123456789abcde\",1]", "[\"0123456789abcdef0123456789abcdef\",1]", "[\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789\"]",
        "[\"\xc3\xa9\xe2\x82\xac\xf0\x9f\x98\x80\"]", "{\"a\":1}", "{\"a\": 1, \"b\": \"x\"}", "{\"\":{}}", "{\"a\":{\"b\":{\"c\":[]}}}", "{\"k\":true,\"l\":false,\"m\":null}",
        "{\"0123456789abcdef\":\"0123456789abcdef\"}", "{\"a}\":\"{\",\"b]\":[{}]}", "{\"id\":17,\"name\":\"Ada\",\"tags\":[\"x\",\"y\"],\"ok\":true}",
        "[[],{}]", "[[1],[2,[3]],{\"a\":[4]}]", "[[[[[[[[[[]]]]]]]]]]", "[{\"a\":[{\"b\":[{\"c\":[{}]}]}]}]", "[[[1,2],[3,4]],[[5,6],[7,8]]]", "[ 1 , 2 ]", "{ \"a\" : 1 }", "[\n  1,\n  2\n]",
        "[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[1]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]", "[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]",
        "[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]", "{\"0123456789abcdef0123456789abcdef0123456789abcdef012345678\":1}",
        "{\"0123456789abcdef0123456789abcdef0123456789abcdef\":\"0123456789abcdef0123456789\"}", "[\"0123456789abcdef0123456789abcdef0123456789abcdef\",\"]\",12345678.12345678]",
        "{\"0123456789abcdef0123456789abcdef0123456789abcdef\":12345678.12345678,\"b\":2}", "{\"0123456789abcdef0123456789abcdef0123456789abcdef01\":[1,2],\"b\":{}}"};
    enum { VALUES = sizeof values / sizeof *values };
    int entry = chosen("portableScan", only);
    if (entry < 0) return;
    for (size_t v = 0; v < VALUES; v++) {
        size_t size = strlen(values[v]);
        // what: a byte in place of another one, one more, or one left out.
        for (size_t place = 0; place <= size; place++) for (int what = 0; what < 128 + 48 + 1 + 20; what++) {
            own_state(v << 20 | place << 10 | (u64)what, 55);
            size_t start = chance(50) ? 0 : below(70), k = start;
            memset(doc, chance(50) ? ' ' : '-', k);
            memcpy(doc + k, values[v], size);
            k += size;
            u8 *at = doc + start + place;
            if (what < 128) { if (place == size) continue; *at = (u8)what; }
            else if (what < 176) { memmove(at + 1, at, size - place); *at = (u8)"\"\"\\\\,,::[[]]{{}}  \n\t00112 9-+..eEtfn\x01\x1f\x7f\x80\xff\xc3/a!#~\0"[what - 128]; k++; }
            else if (what == 176) { if (place == size) continue; memmove(at, at + 1, size - place - 1); k--; }
            else if (place) continue;   // the value itself, twenty times
            // The end of the text and what stands there.
            size_t whole = start + (chance(60) ? 256 : chance(30) ? 255 : 250 + below(200));
            const char *fill = (const char *[]){"]", "}", " ", ",", "]}", "1", "\"", ",1]", "\\"}[below(9)];
            for (size_t j = 0; k < whole; j++) doc[k++] = (u8)fill[j % strlen(fill)];
            docLen = k;
            Case c = {.entry = entry, .text = doc, .n = k, .mode = chance(70) ? AT_END : (int)below(3), .salt = rnd()};
            c.value[1] = start;
            c.value[2] = chance(75) ? below(3) : chance(50) ? 60 + below(70) : 128 - below(5);
            put_text(&c);
            if (fails(&c, 0)) report(&c, 0, v << 20 | place << 10 | (u64)what);
        }
    }
    // A bracket in a string makes a long value look short. Its items go on to
    // the end of the text, which ends at every place of them.
    static const char *const heads[] = {"[\"]\"", "{\"a\":\"}\"", "[\"]]]]]]]]\"", "[{\"}\":\"]\"}", "[1,[\"]]\"]", "{\"}\":0"};
    static const char *const items[] = {"1", "\"1\"", "\"\"", "true", "null", "-0.5", "[]", "{}", "12345678.12345678", "\"0123456789abcdef\"", "[1,2]", "{\"b\":false}",
        "[", "{\"b\":", "[[],", "{\"b\":1,\"c\":"};
    for (int head = 0; head < 6; head++) for (int item = 0; item < 16; item++) for (int gap = 0; gap < 2; gap++) for (size_t size = 250; size < 350; size++) for (int closed = 0; closed < 2; closed++) {
        u64 at = (u64)head << 20 | (u64)item << 15 | (u64)gap << 14 | (u64)size << 1 | (u64)closed;
        own_state(at, 56);
        int object = heads[head][0] == '{', nest = item >= 12;
        size_t start = chance(60) ? 0 : below(70), k = start;
        memset(doc, ' ', k);
        k += (size_t)sprintf((char *)doc + k, "%s", heads[head]);
        for (int first = 1; k < start + size; first = 0) {
            if (!nest || first) { doc[k++] = ','; if (gap) doc[k++] = ' '; if (object) k += (size_t)sprintf((char *)doc + k, "\"k\":%s", gap ? " " : ""); }
            k += (size_t)sprintf((char *)doc + k, "%s", items[item]);
        }
        if (!closed || nest) k = start + size;
        else doc[k++] = object ? '}' : ']';
        docLen = k;
        Case c = {.entry = entry, .text = doc, .n = k, .mode = chance(80) ? AT_END : (int)below(3), .salt = rnd()};
        c.value[1] = start;
        c.value[2] = chance(75) ? 0 : below(4);
        put_text(&c);
        if (fails(&c, 0)) report(&c, 0, at);
    }
}
// Strings of any length as spans of a text and of bytes, which need not be
// valid and can end at the end of memory.
static void span_sweep(int only) {
    int entry[2] = {chosen("hashSpans", only), chosen("hashSpansBytes", only)};
    static const u64 sizes[] = {0, 0, 1, 7, 8, 9, 15, 16, 17, 31, 32, 33, 63, 64, 65, 127, 128, 129, 255, 256, 257, 4079, 4080, 4095, 4096, 4097, 4112};
    if (entry[0] < 0 && entry[1] < 0) return;
    for (u64 round = 0; round < 60000; round++) {
        own_state(round, 99);
        u64 *w = contents[1], used = 0, most = 8 + below(chance(80) ? 20 : 300);
        int kind = (int)below(4), dirty = chance(20);
        size_t k = chance(50) ? 0 : below(70);
        memset(doc, chance(50) ? ' ' : 'z', k);
        for (u64 j = 0; j < most && k < 60000; j++) {
            size_t n = chance(60) ? below(40) : chance(97) ? sizes[below(21)] : sizes[below(sizeof sizes / sizeof *sizes)];
            doc[k++] = '"';
            size_t from = k;
            int escaped = kind == 1 || (kind > 1 && chance(50)), wide = chance(20);
            while (k - from < n) {
                if (escaped && chance(n > 200 ? 5 : 20)) { k = some_escape(k, chance(70) ? 0 : 1 + (int)below(4)); continue; }
                if (wide && chance(30)) { memcpy(doc + k, "\xc3\xa9", 2); k += 2; continue; }
                u8 b = (u8)(32 + below(95));
                doc[k++] = b == '"' || b == '\\' ? '_' : b;
            }
            if (dirty && k > from && chance(20)) doc[from + below(k - from)] = (u8)"\x00\x80\xff\xc3\x01\\"[below(6)];
            w[used++] = from;
            w[used++] = (k - from) << 1 | (u64)(escaped || chance(3));
            if (j + 1 < most || chance(50)) { doc[k++] = '"'; for (u64 m = below(4); m--;) doc[k++] = ' '; }
        }
        docLen = k;
        // Empty spans anywhere, also at the very end.
        for (u64 j = below(5); j--;) { u64 at = 2 * below(used / 2); w[at] = chance(50) ? k : below(k + 1); w[at + 1] = below(2); }
        if (chance(12)) for (u64 j = 1 + below(2); j--;) {
            u64 at = 2 * below(used / 2), left = w[at] <= k ? k - w[at] : 0;
            if (chance(40)) w[at] = chance(50) ? k + 1 + below(20) : hostile(k);
            else w[at + 1] = (chance(50) ? left + 1 + below(20) : hostile(k)) << 1 | below(2);
        }
        int text = is_text(doc, k);
        Case c = {.text = doc, .n = k, .mode = chance(60) ? AT_END : (int)below(3), .salt = rnd()};
        c.value[1] = used + (chance(80) ? 0 : below(4));
        c.value[2] = chance(97) ? used : chance(50) ? used - 1 : hostile(used);
        c.value[3] = chance(50) ? FNV : rnd();
        c.value[4] = chance(50) ? PRIME : rnd() | (u64)chance(80);
        c.value[5] = chance(97) ? 2 : below(4);
        contents[5][0] = rnd();
        contents[5][1] = rnd();
        put_text(&c);
        for (int f = 0; f < 2; f++) {
            c.entry = entry[f];
            if (c.entry >= 0 && (f || text) && fails(&c, 0)) report(&c, 0, round);
        }
    }
}
static int sweep(int only) {
    static const char fillers[] = " a7\"\\[0";
    static const char special[] = "\"\\ ,]}:.e-09\t\n\x0b\x0c\r\x01\x1f\x7f/u";
    handlers();
    room = TEXT;
    for (size_t n = 0; n <= 70; n++) for (size_t f = 0; f < sizeof fillers - 1; f++) for (size_t at = 0; at <= n; at++)
        for (size_t x = 0; x < sizeof special - 1; x++) {
            memset(doc, fillers[f], n);
            if (at < n) doc[at] = (u8)special[x]; else if (x) break;
            docLen = n;
            state = mix(n * 1000003 + f * 1009 + at * 31 + x);
            Case c = {.text = doc, .n = n, .mode = (int)(rnd() % 3), .salt = rnd()};
            put_text(&c);
            for (int e = 0; e < COUNT; e++) {
                if (!(only >= 0 ? e == only : swept(e)) || entryFailures[e] > 200) continue;
                c.entry = e;
                own_state(((n * 1009 + f) * 128 + at) * 64 + x, e);
                arguments(&c);
                for (int i = 0; i < toks[e]; i++) if (tok[e][i][0] == 'P') c.value[i] = chance(60) ? 0 : below(at + 2);
                if (fails(&c, 0)) report(&c, 0, 0);
            }
        }
    number_sweep(only);
    hash_sweep(only);
    record_sweep(only);
    named_sweep(only);
    long_member_sweep(only, 20000);
    odd_member_sweep(only, 60000);
    range_sweep(only);
    window_edge_sweep(only);
    escape_sweep(only);
    scan_sweep(only);
    near_sweep(only);
    span_sweep(only);
    run_sweep(only);
    for (int e = 0; e < COUNT; e++) if (isStream[e] && (only >= 0 ? e == only : swept(e))) stream_sweep(e);
    printf("total calls=%" PRIu64 " scratch=%" PRIu64 " failures=%" PRIu64 "\n", total, notes, failures);
    return failures != 0;
}

static int find(const char *name) {
    for (int i = 0; i < COUNT; i++) if (!strcmp(entries[i].name, name)) return i;
    return -1;
}
static size_t take(void *p, size_t n) { return fread(p, 1, n, stdin) == n; }

// Requests on stdin: entry, mode, salt, text length, key length, eight values,
// eight vector counts, text, key and the contents of each buffer in order, as
// words. Bit 2 of the mode gives the kernel the small stack. The bits above it
// are zero, or the length of a view is 2^32 less that number. Then the text is
// the end of the view, and the state counts from the start of the view.
// Replies: outcome, both results, register mask, the length of a returned text
// or of all buffers and their contents, for each form, then a flag for a
// difference and its description.
static int call_mode(void) {
    handlers();
    u64 head[21];
    static u8 input[TEXT + 64];
    while (take(head, sizeof head)) {
        Case c = {.entry = (int)head[0], .mode = (int)(head[1] & 3), .salt = head[2], .n = head[3], .keyLen = head[4], .text = input};
        if (head[0] >= COUNT || c.n > TEXT || c.keyLen > sizeof c.key) return 2;
        const u64 less = head[1] >> 3;
        if (less && (less > 1 << 20 || tok[c.entry][0][0] != 'L')) return 2;
        onOwnStack = head[1] >> 2 & 1;
        unmapped = less ? (1ull << 32) - less - c.n : 0;
        memcpy(c.value, head + 5, sizeof c.value);
        memcpy(c.count, head + 13, sizeof c.count);
        if ((c.n && !take(input, c.n)) || (c.keyLen && !take(c.key, c.keyLen))) return 2;
        for (int i = 0; i < toks[c.entry]; i++) {
            char k = tok[c.entry][i][0];
            if (!is_buffer(k)) continue;
            size_t size = is_bytes(k) ? (c.value[i] + 7) / 8 : c.value[i];
            if (size > WORDS - 8 || (size && !take(contents[i], 8 * size))) return 2;
        }
        c.bent = 1;
        reason[0] = 0;
        int bad = fails(&c, 1), text = entries[c.entry].results == 3;
        for (int f = 0; f < 2; f++) {
            const Answer *a = &last[f];
            u64 reply[5] = {(u64)a->outcome, a->result[0], a->result[1], a->clobbered, 0};
            if (text && a->outcome == RETURNED && a->result[0]) memcpy(&reply[4], (u8 *)a->result[0] - 8, 8);
            if (!text) for (int i = 0; i < toks[c.entry]; i++) if (is_buffer(tok[c.entry][i][0])) reply[4] += bufferAt[f][i].bytes;
            fwrite(reply, 1, sizeof reply, stdout);
            if (text) { if (reply[4]) fwrite((u8 *)a->result[0], 1, reply[4], stdout); }
            else for (int i = 0; i < toks[c.entry]; i++) if (is_buffer(tok[c.entry][i][0])) fwrite(bufferAt[f][i].p, 1, bufferAt[f][i].bytes, stdout);
        }
        u64 tail[2] = {(u64)bad, strlen(reason)};
        fwrite(tail, 1, sizeof tail, stdout);
        fwrite(reason, 1, tail[1], stdout);
        fflush(stdout);
    }
    return 0;
}

// Print generated documents with this file's verdict for differential.py.
// Read lines of a number and the bits it must give, alone and in documents.
static int numbers_mode(void) {
    static char line[4096];
    static u8 *list[40];
    static size_t lengths[40];
    u64 numbers = 0, alone = 0, bound = 0;
    size_t held = 0, most = 1 + below(40);
    int number = find("portableNumber");
    handlers();
    for (;;) {
        int more = fgets(line, sizeof line, stdin) != NULL;
        if (more) {
            char *gap = strchr(line, ' ');
            if (!gap) return 2;
            size_t n = (size_t)(gap - line);
            u64 want = strtoull(gap + 1, 0, 16);
            state = mix(numbers++ + 99);
            if (number_bits((u8 *)line, 0, n) != want) { printf("strtod differs for %.*s\n", (int)n, line); return 2; }
            // Alone at the end of memory, before a few bytes, and before as many
            // as a kernel for long numbers asks for.
            for (int i = 0; number >= 0 && i < 3; i++) {
                size_t before = i ? below(40) : 0, k = before;
                memset(doc, ' ', k);
                memcpy(doc + k, line, n);
                k += n;
                if (i) { doc[k++] = (u8)", ]}\n"[below(5)]; for (u64 j = i == 2 ? 80 + below(60) : below(40); j--;) doc[k++] = '7'; }
                docLen = k;
                Case c = {.entry = number, .text = doc, .n = k, .mode = i ? (int)below(3) : AT_END, .salt = rnd()};
                c.value[1] = before;
                put_text(&c);
                if (fails(&c, 0)) report(&c, 0, numbers);
                // wrong() compares the kernel's form, this the body's too.
                if (last[1].result[0] != want || last[1].result[1] != before + n) { printf("body: %.*s gives %016" PRIx64 "\n", (int)n, line, last[1].result[0]); failures++; }
                alone++;
            }
            list[held] = realloc(list[held], n + 1);
            memcpy(list[held], line, n);
            lengths[held++] = n;
        }
        if (held == most || (!more && held)) {
            for (int shape = 0; shape < 4; shape++) for (int e = 0; e < COUNT; e++) if (isStream[e]) {
                state = mix(numbers * 64 + (u64)(shape * 32 + e));
                size_t k = 0;
                for (u64 j = chance(50) ? 1 : below(70); j--;) doc[k++] = ' ';
                doc[k++] = '[';
                int spaced = chance(20), signs = chance(50);
                for (size_t j = 0; j < held; j++) {
                    size_t group = shape == 1 ? 2 : shape == 2 ? 3 : 1;
                    if (j) doc[k++] = ',';
                    if (j && spaced) doc[k++] = ' ';
                    if (group > 1 && j % group == 0) { if (j) { doc[k - 1 - (size_t)spaced] = ']'; k -= (size_t)spaced; doc[k++] = ','; } doc[k++] = '['; }
                    if (shape == 3) k += (size_t)sprintf((char *)doc + k, "{\"k%d\":", (int)below(3));
                    if (signs && chance(50)) doc[k++] = '-';
                    memcpy(doc + k, list[j], lengths[j]);
                    k += lengths[j];
                    if (shape == 3) doc[k++] = '}';
                }
                if (shape == 1 || shape == 2) doc[k++] = ']';
                doc[k++] = ']';
                size_t tail = chance(30) ? 0 : below(400);
                memset(doc + k, ' ', tail);
                stream_case(e, k + tail);
                bound++;
            }
            held = 0;
            most = 1 + below(40);
        }
        if (!more) break;
    }
    printf("numbers=%" PRIu64 " alone=%" PRIu64 " documents=%" PRIu64 " calls=%" PRIu64 " failures=%" PRIu64 "\n", numbers, alone, bound, total, failures);
    return failures != 0;
}
static int dump(u64 seed, u64 first, u64 count) {
    for (u64 i = first; i < first + count; i++) {
        make_document(seed, i);
        if (binary) sanitize();
        Reader r;
        u64 head[2 + TOTALS + 1] = {docLen, (u64)document(doc, docLen, &r)};
        memcpy(head + 2, r.total, sizeof r.total);
        head[2 + TOTALS] = head[1] ? r.used : 0;
        fwrite(head, 1, sizeof head, stdout);
        fwrite(doc, 1, docLen, stdout);
        fwrite(r.tape, 8, head[2 + TOTALS], stdout);
    }
    fflush(stdout);
    return 0;
}

int main(int argc, char **argv) {
    make_tails();
    seeking = getenv("PROBE_FIRST") != NULL;
    if (getenv("PROBE_PARENT")) parent = atoi(getenv("PROBE_PARENT"));
    ownStack = region(1 << 16);
    for (int f = 0; f < 2; f++) {
        text_[f] = region(TEXT + 8192);
        key_[f] = region(8192 + 4096);
        for (int i = 0; i < ARGS; i++) { buffer_[f][i] = region(8 * WORDS); header_[f][i] = region(4096); }
    }
    for (int i = 0; i < COUNT; i++) {
        tokens(entries[i].layout, tok[i], &toks[i]);
        isStream[i] = tok[i][1][0] == 'X';
    }
    const char *mode = argc > 1 ? argv[1] : "";
    int result = 2, only = -1;
    const char *name = !strcmp(mode, "fuzz") && argc > 5 ? argv[5] : !strcmp(mode, "seek") && argc > 4 ? argv[4] : !strcmp(mode, "sweep") && argc > 2 ? argv[2] : NULL;
    if (name && (only = find(name)) < 0) { fprintf(stderr, "unknown function %s\n", name); return 2; }
    if (!strcmp(mode, "fuzz") && argc > 4) result = fuzz(strtoull(argv[2], 0, 10), strtoull(argv[3], 0, 10), strtoull(argv[4], 0, 10), only);
    else if (!strcmp(mode, "seek") && argc > 3) result = seek(strtoull(argv[2], 0, 10), strtoull(argv[3], 0, 10), only);
    else if (!strcmp(mode, "swept")) { for (int e = 0; e < COUNT; e++) if (swept(e)) printf("%s\n", entries[e].name); result = 0; }
    else if (!strcmp(mode, "sweep")) result = sweep(only);
    else if (!strcmp(mode, "call")) result = call_mode();
    else if (!strcmp(mode, "runs") && argc > 3) result = runs(atoi(argv[2]), atoi(argv[3]), argc > 4 ? find(argv[4]) : -1);
    else if (!strcmp(mode, "kept")) result = kept_mode();
    else if (!strcmp(mode, "numbers")) result = numbers_mode();
    else if (!strcmp(mode, "dump") && argc > 4) result = dump(strtoull(argv[2], 0, 10), strtoull(argv[3], 0, 10), strtoull(argv[4], 0, 10));
    else fprintf(stderr, "usage: probe fuzz SEED FIRST COUNT [NAME] | seek SEED COUNT [NAME] | sweep [NAME] | runs PART PARTS [NAME] | swept | kept | call | numbers | dump SEED FIRST COUNT\n");
    fflush(stdout);
    if (armed) abort();
    exit(result);
}
