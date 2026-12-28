#include <arm_neon.h>

// [references, length, bytes...] matches the native ABI in runtime.s.
static const struct { uint64_t refs, len; char data[8]; } empty_text = {0, 0, ""};
#define VX_EMPTY (empty_text.data)

static _Noreturn void vx_oom(void) {
    fputs("runtime error: allocation failed\n", stderr);
    exit(70);
}

static char *vx_alloc(size_t n) {
    if (n > PTRDIFF_MAX - 17) vx_oom();
    uint64_t *p = malloc(17 + n);
    if (!p) vx_oom();
    p[0] = 1;
    p[1] = n;
    char *data = (char *)(p + 2);
    data[n] = 0;
    return data;
}

static const char *vx_copy(const char *data, size_t n) {
    if (!n) return VX_EMPTY;
    return memcpy(vx_alloc(n), data, n);
}

// Three four-bit table lookups classify every adjacent byte pair. A set
// bit survives only if all three nibbles satisfy the corresponding rule.
// Consecutive continuation bytes (PAIR) must be covered by an earlier lead.
static inline uint8x16_t vx_utf8_invalid(uint8x16_t prev, uint8x16_t c, int reject_nul) {
    enum { EXTRA=1, SHORT=2, C0_C1=4, E0=8, F0=16, ED=32, F4=64, PAIR=128 };
    const uint8x16_t high = {
        EXTRA, EXTRA, EXTRA, EXTRA, EXTRA, EXTRA, EXTRA, EXTRA,
        PAIR, PAIR, PAIR, PAIR, SHORT|C0_C1, SHORT, SHORT|E0|ED, SHORT|F0|F4
    };
    enum { ANY=EXTRA|SHORT|PAIR };
    const uint8x16_t low = {
        ANY|C0_C1|E0|F0, ANY|C0_C1, ANY, ANY, ANY|F4, ANY, ANY, ANY,
        ANY, ANY, ANY, ANY, ANY, ANY|ED, ANY, ANY
    };
    enum { CONT=EXTRA|PAIR|C0_C1 };
    const uint8x16_t next = {
        SHORT, SHORT, SHORT, SHORT, SHORT, SHORT, SHORT, SHORT,
        CONT|E0|F0, CONT|E0|F4, CONT|ED|F4, CONT|ED|F4, SHORT, SHORT, SHORT, SHORT
    };
    uint8x16_t first = vextq_u8(prev, c, 15);
    uint8x16_t second = vextq_u8(prev, c, 14);
    uint8x16_t third = vextq_u8(prev, c, 13);
    uint8x16_t lead = vandq_u8(vqtbl1q_u8(high, vshrq_n_u8(first, 4)),
                               vqtbl1q_u8(low, vandq_u8(first, vdupq_n_u8(15))));
    uint8x16_t flags = vandq_u8(lead, vqtbl1q_u8(next, vshrq_n_u8(c, 4)));
    uint8x16_t covered = vorrq_u8(vcgeq_u8(second, vdupq_n_u8(0xe0)),
                                   vcgeq_u8(third, vdupq_n_u8(0xf0)));
    uint8x16_t invalid = vcgtq_u8(c, vdupq_n_u8(0xf4));
    if (reject_nul) invalid = vorrq_u8(invalid, vceqq_u8(c, vdupq_n_u8(0)));
    return vorrq_u8(invalid, veorq_u8(flags, vandq_u8(covered, vdupq_n_u8(PAIR))));
}

static int vx_validate_utf8(const uint8_t *p, size_t length, int reject_nul) {
    if (!length) return 1;
    uint8x16_t previous = vdupq_n_u8(' ');
    while (length >= 64) {
        uint8x16_t a = vld1q_u8(p);
        uint8x16_t b = vld1q_u8(p + 16);
        uint8x16_t c = vld1q_u8(p + 32);
        uint8x16_t d = vld1q_u8(p + 48);
        // A skipped block must be entirely ASCII, including the preceding
        // bytes that could require further continuations. Raw buffers allow NUL.
        uint8x16_t any = vorrq_u8(vorrq_u8(a, b), vorrq_u8(c, d));
        any = vorrq_u8(any, previous);
        if (reject_nul) {
            uint8x16_t min = vminq_u8(vminq_u8(a, b), vminq_u8(c, d));
            any = vorrq_u8(any, vceqq_u8(min, vdupq_n_u8(0)));
        }
        if (vmaxvq_u8(any) >= 128) {
            uint8x16_t bad = vorrq_u8(vx_utf8_invalid(previous, a, reject_nul),
                                      vx_utf8_invalid(a, b, reject_nul));
            bad = vorrq_u8(bad, vorrq_u8(vx_utf8_invalid(b, c, reject_nul),
                                         vx_utf8_invalid(c, d, reject_nul)));
            if (vmaxvq_u8(bad)) return 0;
        }
        p += 64;
        length -= 64;
        previous = d;
    }
    while (length >= 16) {
        uint8x16_t block = vld1q_u8(p);
        if (vmaxvq_u8(vx_utf8_invalid(previous, block, reject_nul))) return 0;
        previous = block;
        p += 16;
        length -= 16;
    }
    // A final ASCII sentinel exposes truncated sequences, even when the
    // input ends on a vector boundary. Never touch bytes beyond the input.
    uint8_t tail[16];
    memset(tail, ' ', sizeof tail);
    memcpy(tail, p, length);
    return !vmaxvq_u8(vx_utf8_invalid(previous, vld1q_u8(tail), reject_nul));
}

static int vx_utf8(const char *text, size_t length) {
    return vx_validate_utf8((const uint8_t *)text, length, 1);
}

vx_result vx_error(const char *msg) {
    if (!msg || !*msg || !vx_utf8(msg, strlen(msg))) msg = "operation failed";
    return (vx_result){ VX_EMPTY, vx_copy(msg, strlen(msg)) };
}

vx_result vx_ok(const char *bytes, size_t length) {
    if (!vx_utf8(bytes, length)) return vx_error("expected NUL-free UTF-8 text");
    return (vx_result){ vx_copy(bytes, length), VX_EMPTY };
}

vx_result vx_success(const char *text) {
    extern void vx_retain(const char *);
    vx_retain(text);
    return (vx_result){ text, VX_EMPTY };
}

vx_result vx_failure_result(const char *msg) {
    return vx_error(msg);
}

_Noreturn void vx_fail(const char *msg) {
    fprintf(stderr, "%s\n", msg);
    exit(1);
}

// An uncaught ? in main transfers the last error reference after cleanup.
_Noreturn void vx_fail_owned(const char *msg) {
    fprintf(stderr, "%s\n", msg);
    vx_release(msg);
    exit(1);
}

vx_result vx_slice(const char *s, uint64_t start, uint64_t stop) {
    if (start > stop || stop > vx_len(s)) return vx_error("slice index out of bounds");
    if (((unsigned char)s[start] & 0xc0) == 0x80 || ((unsigned char)s[stop] & 0xc0) == 0x80)
        return vx_error("slice splits a UTF-8 character");
    return (vx_result){ vx_copy(s + start, stop - start), VX_EMPTY };
}
