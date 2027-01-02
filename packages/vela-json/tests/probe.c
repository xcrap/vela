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
static void on_tick(int sig) {
    (void)sig;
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
static Answer run(Caller call, const void *fn, const u64 *args, int results, int shim) {
    Answer a = {0};
    fill_stack();
    ticks++;
    int how = sigsetjmp(escape, 0);
    if (!how) {
        armed = 1;
        a.clobbered = call(fn, args, a.result);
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
static void sanitize(void) {
    for (size_t i = 0; i < docLen;) {
        u8 c = doc[i];
        size_t k = c < 0x80 ? 1 : c >= 0xc2 && c < 0xe0 ? 2 : (c & 0xf0) == 0xe0 ? 3 : c >= 0xf0 && c < 0xf5 ? 4 : 0;
        int ok = k && c && docLen - i >= k;
        for (size_t j = 1; ok && j < k; j++) ok = (doc[i + j] & 0xc0) == 0x80;
        if (ok && k == 3) ok = !(c == 0xe0 && doc[i + 1] < 0xa0) && !(c == 0xed && doc[i + 1] > 0x9f);
        if (ok && k == 4) ok = !(c == 0xf0 && doc[i + 1] < 0x90) && !(c == 0xf4 && doc[i + 1] > 0x8f);
        if (!ok) { doc[i] = c ? 'x' : ' '; k = 1; }
        i += k;
    }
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
static void put_text(const Case *c) {
    for (int f = 0; f < 2; f++) {
        // The reference keeps its bounds checks, so it always sits at the end.
        placed[f] = place_behind(textHead, text_[f], c->n, c->n, f ? AT_END : c->mode, f ? 0 : c->salt);
        memcpy(placed[f].p, c->text, c->n);
    }
}
// The text itself, or for L a view of it. That is the address of two words,
// the address of the data and the array that owns it, behind the length. The
// view has the top bit set.
static u64 text_argument(const Case *c, int f) {
    u64 data[2] = {(u64)placed[f].p, (u64)placed[f].p};
    if (tok[c->entry][0][0] != 'L') return data[0];
    headerAt[f][0] = place(header_[f][0], 16, c->n, f || c->salt >> 40 & 1 ? AT_END : AT_START, c->salt >> 33);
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
    if (tok[c->entry][0][0] == 'L') {
        u64 data[2] = {(u64)placed[0].p, (u64)placed[0].p};
        if (memcmp(headerAt[0][0].p, data, 16) || spilled(&headerAt[0][0])) return BECAUSE("kernel wrote to a view or next to it");
    }
    memcpy(&n, (textHead ? placed[0].p : headerAt[0][0].p) - 8, 8);
    if (n != c->n) return BECAUSE("kernel changed the length of its text");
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
    for (size_t i = 1; i < words && i < 16; i++) clean &= !contents[1][i];
    clean &= contents[1][0] <= c->n;
    if (clean && c->count[1]) {
        state_at(c, c->count[1], mix(coin) & 1, 0, st[1]);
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
        if (words >= 16 && st[0][1] + st[1][1] == 1 && st[0][0] == st[1][0] && st[1][0] < c->n && c->text[st[1][0]] != ']') {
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
    int bare = tok[c->entry][0][0] == 'L';
    if (bare) { textHead = 0; put_text(c); }
    int bad = stream_steps(c);
    textHead = 8;
    if (stream_windows || bare) put_text(c);
    return bad;
}
// Compare a finished stream with the columns that the reader above implies.
static int stream_wrong(const Case *c) {
    Reader r;
    u64 begin = contents[1][0];
    for (int i = 1; i < 16; i++) if (contents[1][i]) return 0;
    if (begin > c->n || stream_stuck) return 0;
    int ok = document(c->text + begin, c->n - begin, &r) == 2;
    if (c->value[1] < (tok[c->entry][1][1] == 'b' ? 17 : 16) || c->value[2] < 2 || c->value[3] < 2 || c->value[4] < 1 || last[0].outcome != RETURNED) return 0;
    if (last[0].result[0] != (u64)ok) return BECAUSE("both forms ended with %" PRIu64 ", the grammar says %d", last[0].result[0], ok);
    if (!ok) return finalState[0] > c->n ? BECAUSE("error offset %" PRIu64 " lies past the text", finalState[0]) : 0;
    size_t at[3] = {0};
    for (size_t i = 0; i < r.used; i += 2) {
        u64 tag = r.tape[i] & 255, pos = begin + r.tape[i + 1], want[2] = {pos + 1, 0};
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
    if (a.outcome == TRAPPED && shim) return BECAUSE("both forms trapped");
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
        size_t size = is_bytes(t[0]) ? 1 : 8, used = c->value[i];
        if (t[1] == 'f') used = b.result[1] ? used : 0;
        if (t[1] == 'r') used = b.result[1] ? b.result[0] + 1 : 0;
        if (t[1] == 'p') used = b.result[0] ? used : 0;
        if (t[1] == 's') used = 0;
        if (t[1] == 'u') used = b.result[0] < used ? b.result[0] : used;
        const u8 *p = bufferAt[0][i].p, *q = bufferAt[1][i].p;
        if (memcmp(p, q, size * used)) {
            size_t j = 0;
            while (!memcmp(p + j * size, q + j * size, size)) j++;
            u64 x = 0, y = 0;
            memcpy(&x, p + j * size, size);
            memcpy(&y, q + j * size, size);
            return BECAUSE("argument %d, element %zu of %" PRIu64 ": kernel %#" PRIx64 ", portable body %#" PRIx64, i, j, c->value[i], x, y);
        }
        if (used < c->value[i] && memcmp(p, q, size * c->value[i])) notes++;
    }
    return 0;
}

// Checks against the reader above, independent of both Vela forms.
static int wrong(const Case *c) {
    const char *name = entries[c->entry].name;
    const u8 *s = c->text;
    size_t n = c->n;
    u64 p = c->value[1];
    const Answer *a = &last[0];
    if (a->outcome != RETURNED) return 0;
    if (isStream[c->entry]) return stream_wrong(c);
    if (tok[c->entry][0][0] == 'Y') return append_wrong(c);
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
    } else if (!strcmp(name, "hashSpans")) {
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
static int fails(const Case *c, int fresh) {
    const u64 fills[] = {0, ~0ull, 0x5c5c5c5c5c5c5c5c, c->salt % 251, c->salt};
    stackFill = fills[c->salt / 8 % 5];
    if (fresh) put_text(c);
    return differs(c) || wrong(c);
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
            else if (t[i][1] == 'c') v = 1 + below(3);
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
        if (c->value[1] > 16) contents[1][16] = c->salt;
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
        if (entryFailures[c.entry] > 200 || (binary && layout[0] != 'B')) continue;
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
        while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {}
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
// neighbours: all below 10^19 within 2^-121 of one, apart from exact ties, and
// some that need the whole error bound of a 64-bit product.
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
    {9984681535470180439u, -249}, {9532347821514280373u, -246}, {9986399569094291315u, -243}, {9447916336063833262u, 93}};
// Write a number of any kind and return its length.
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
    static const char *const odd[] = {"", "-", "01", "-01", "1.", ".5", "1e", "1e+", "1.5.5", "1e5e5", "+1", "1x", "\"1\"", "null", "[]", "{}", "[1]", "1 2", "1e400", "1:2", "1]", "1}", "nul", "/", ":"};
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
    static const char *const escapes[] = {"\\n", "\\\\", "\\\"", "\\u00e9", "\\ud83d\\ude00", "\\\\\\\\\\\"", "\\ud83d", "\\x", "\\", "\x1f", "\\u12g4"};
    for (size_t i = 0; i < sizeof escapes / sizeof *escapes; i++) for (size_t shift = 0; shift < 2200; shift++) {
        // Blocks of 64 bytes start at any offset, windows after 2048.
        if (shift > 140 && shift < 1900 && shift % 64 > 2 && shift % 64 < 50) continue;
        state = mix(shift * 16 + i);
        int key = chance(30);
        size_t k = (size_t)sprintf((char *)doc, key ? "{\"" : "[\"");
        memset(doc + k, 's', shift);
        k += shift;
        k += (size_t)sprintf((char *)doc + k, "%s%s\"%s", escapes[i], chance(50) ? "" : escapes[below(6)], key ? ":0" : "");
        for (int m = 0; m < 70; m++) k += (size_t)sprintf((char *)doc + k, key ? ",\"r\":%d" : ",%d", m);
        doc[k++] = key ? '}' : ']';
        stream_case(entry, k);
        if (shift % 3) continue;
        // The same with the end of a window inside the escape.
        for (size_t at = shift + 2; at < shift + 15; at++) { cut = 1ull << 63 | at; stream_case(entry, k); }
        cut = 0;
    }
}
static void stream_sweep(int entry) {
    stream_shapes(entry);
    stream_arrays(entry);
    stream_cuts(entry);
    stream_states(entry);
    static const char *const heads[] = {
        "{\"a\" : 1 , \"b\\n\":\"c\" ,\"d\":[ ],\"e\":{ } ,\"f\":[true , false,null],\"g\":-2.5 ,\"h\":[\"x\\u00e9\\ud83c\\udf0a\"]",
        "[ 1 ,\"b\" ,[ ] ,{ \"a\":1 } ,true,\"\\\\\",[1.5],[-7 ],0.1e1 ,[[]],[{}],\"\\\"\",12345678901234567890",
        "[[[0]],[1,2],[30,4.5],[-6.25,7] ,[0,-0.5],[1234567890.123456789,8],[12345678901234567.25,1]"};
    static const char hex[] = "09/:AFG@afg`8dDcC";
    static char tail[400], text[1200];
    for (int h = 0; h < 3; h++) {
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
// Random documents in this process until the first difference.
static int seek(u64 seed, u64 count, int only) {
    handlers();
    seeking = 1;
    for (u64 i = 0; i < count; i++) fuzz_document(seed, i, only);
    printf("nothing after %" PRIu64 " calls\n", total);
    return 0;
}
static int find(const char *name);
// Every length up to 2100 and those around 65536, at any alignment against
// both guard pages, with all byte values, factors and starting hashes.
static void hash_sweep(int only) {
    int run = find("portableHashRun"), simple = find("portableHashSimple"), spans = find("hashSpans");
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
        if (spans >= 0 && (only < 0 || only == spans)) {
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
        // A run has no quotes, backslashes or control bytes.
        for (size_t j = before; j < before + n; j++) if (doc[j] < 32 || doc[j] == '"' || doc[j] == '\\') doc[j] ^= 0x80;
        if (after && chance(70)) doc[before + n] = (u8)"\"\\\x1f"[below(3)];
        put_text(&c);
        c.value[1] = before;
        c.value[2] = seeds[below(4)];
        c.value[3] = factor;
        c.entry = run;
        if (run >= 0 && (only < 0 || only == run) && fails(&c, 0)) report(&c, 0, i);
        if (simple < 0 || (only >= 0 && only != simple)) continue;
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
    for (int i = 0; i < 9 * 9 * 9 * 9 * 9; i++) for (int far = 0; far < 2; far++) {
        size_t k = 0;
        u8 head[6];
        for (int j = i, d = 0; d < 5; d++, j /= 9) head[d] = (u8)letters[j % 9];
        int row = i % 3 == 0;
        if (row) doc[k++] = '[';
        memcpy(doc + k, head, 5);
        k += 5;
        if (far) { memset(doc + k, ' ', 40); k += 40; }
        docLen = k;
        state = mix((u64)i * 2 + (u64)far);
        Case c = {.text = doc, .n = k, .mode = (int)(rnd() % 3), .salt = rnd()};
        put_text(&c);
        for (int f = 0; f < 6; f++) {
            if ((f == 5) != row) continue;
            c.entry = find(names[f]);
            if (c.entry < 0 || (only >= 0 && c.entry != only)) continue;
            arguments(&c);
            c.value[1] = 0;
            if (fails(&c, 0)) report(&c, 0, (u64)i);
        }
    }
}
// Records that end at the end of the text, for every width of a prefix and
// every length of a string that a kernel learns.
static void record_sweep(int only) {
    static const char *const names[] = {"portableRepeats", "portableRepeat", "x_rows"};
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
                c.entry = find(names[f]);
                if (c.entry < 0 || (only >= 0 && c.entry != only)) continue;
                arguments(&c);
                if (fails(&c, 0)) report(&c, 0, (u64)key);
            }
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
                if ((only >= 0 ? e != only : !entries[e].hooked) || entryFailures[e] > 200) continue;
                c.entry = e;
                arguments(&c);
                for (int i = 0; i < toks[e]; i++) if (tok[e][i][0] == 'P') c.value[i] = chance(60) ? 0 : below(at + 2);
                if (fails(&c, 0)) report(&c, 0, 0);
            }
        }
    number_sweep(only);
    hash_sweep(only);
    record_sweep(only);
    for (int e = 0; e < COUNT; e++) if (isStream[e] && (only >= 0 ? e == only : entries[e].hooked)) stream_sweep(e);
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
// words. Replies: outcome, both results, register mask, the length of a
// returned text or of all buffers and their contents, for each form, then a
// flag for a difference and its description.
static int call_mode(void) {
    handlers();
    u64 head[21];
    static u8 input[TEXT + 64];
    while (take(head, sizeof head)) {
        Case c = {.entry = (int)head[0], .mode = (int)head[1], .salt = head[2], .n = head[3], .keyLen = head[4], .text = input};
        if (head[0] >= COUNT || c.n > TEXT || c.keyLen > sizeof c.key) return 2;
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
    else if (!strcmp(mode, "sweep")) result = sweep(only);
    else if (!strcmp(mode, "call")) result = call_mode();
    else if (!strcmp(mode, "dump") && argc > 4) result = dump(strtoull(argv[2], 0, 10), strtoull(argv[3], 0, 10), strtoull(argv[4], 0, 10));
    else fprintf(stderr, "usage: probe fuzz SEED FIRST COUNT [NAME] | seek SEED COUNT [NAME] | sweep [NAME] | call | dump SEED FIRST COUNT\n");
    fflush(stdout);
    if (armed) abort();
    exit(result);
}
