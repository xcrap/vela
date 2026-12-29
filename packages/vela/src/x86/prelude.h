// Private translation unit for the native Linux x86-64 backend.
// All scalar values, pointers and IEEE binary64 bits occupy one ABI word.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

typedef uint64_t W;
typedef int64_t S;
typedef double Pair __attribute__((vector_size(16)));

// Keep a loaded XOR independent of a loop-carried shift.
// Hosts without the hint still evaluate the same unsigned expression.
#ifdef __has_builtin
#if __has_builtin(__builtin_assoc_barrier)
#define group_xor(x) __builtin_assoc_barrier(x)
#endif
#endif
#ifndef group_xor
#define group_xor(x) (x)
#endif

static inline double fp(W v) { double f; memcpy(&f, &v, 8); return f; }
static inline W bits(double f) { W v; memcpy(&v, &f, 8); return v; }
static inline W to_signed(double f) {
    if (isnan(f)) return 0;
    if (f >= 0x1p63) return INT64_MAX;
    if (f <= -0x1p63) return (W)INT64_MIN;
    return (W)(S)f;
}
static inline W to_unsigned(double f) {
    // Nonnegative binary64 encodings are ordered. One unsigned test
    // excludes negative values, NaNs and the entire upper half of u64.
    W u = bits(f);
    if (__builtin_expect(u < bits(0x1p63), 1)) return (W)(S)f;
    // Subtracting 2^63 is exact throughout [2^63, 2^64).
    if (u < bits(0x1p64)) return (W)(S)(f - 0x1p63) | (UINT64_C(1) << 63);
    // Positive overflow and +infinity saturate. Both NaN signs map to zero.
    return u <= bits(INFINITY) ? UINT64_MAX : 0;
}

// Preserve the full-width path for either high word. The IR guard
// against zero remains at the source position before both paths.
static inline W udiv(W a, W b) {
    return (a | b) <= UINT32_MAX ? (uint32_t)a / (uint32_t)b : a / b;
}
static inline W urem(W a, W b) {
    return (a | b) <= UINT32_MAX ? (uint32_t)a % (uint32_t)b : a % b;
}
// Divide independently of the loop-carried numerator. For m = ceil(2^64/b)
// and e = m*b - 2^64, we have 0 <= a*e < 2^64 when a and b fit 32 bits.
// Multiplying the low word of a*m by b gives (a%b)*2^64 + a*e, so the
// high word is the remainder. For b=1, m wraps to zero as required.
// The ordinary guard for b=0 precedes this helper.
static inline W fold_rem(W a, W b) {
    if ((a | b) > UINT32_MAX) return a % b;
    W m = UINT64_MAX / b + 1;
    return (W)(((__uint128_t)(a*m) * b) >> 64);
}
static inline W choose(W test, W yes, W no) {
    return no ^ ((0 - test) & (yes ^ no));
}

// Vela guards the zero divisor. Avoid the x86 IDIV overflow trap for MIN/-1.
static inline W sdiv(W a, W b) { return b == UINT64_MAX ? 0-a : (W)((S)a / (S)b); }
static inline W srem(W a, W b) { return b == UINT64_MAX ? 0 : (W)((S)a % (S)b); }

// Word reads in byte views can be unaligned, including the final eight bytes.
static inline W load(W p) { W v; memcpy(&v, (void *)p, 8); return v; }
static inline void store(W p, W v) { memcpy((void *)p, &v, 8); }

static __attribute__((cold,noreturn)) void fault(const char *msg, int form, W a, W b) {
    fprintf(stderr, "runtime error: %s", msg);
    if (form == 1) fprintf(stderr, " (index %lu, length %lu)", a, b);
    if (form == 2) fprintf(stderr, " (value %lu)", a);
    if (form == 3) fprintf(stderr, " (length %lu)", a);
    fputc('\n', stderr);
    exit(70);
}

extern void vx_vector_reserve(W, W, W);
static inline void push(W p, W value, W stride) {
    W count = load(p+8);
    if (count >= load(p+16)) vx_vector_reserve(p, stride, 1);
    W dest = load(p) + count*stride;
    if (stride == 1) *(uint8_t *)dest = value;
    else store(dest, value);
    store(p+8, count+1);
}
