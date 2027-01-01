#include <metal_stdlib>
using namespace metal;
#pragma METAL fp contract(off)
// 1 for a subnormal number or a NaN. The device flushes the first and may
// replace the bits of the second. Only integer operations see them reliably.
static inline uint vela_odd(float x) {
    uint m = as_type<uint>(x) & 0x7fffffffu;
    return uint(m - 1u < 0x007fffffu) | uint(m > 0x7f800000u);
}
static inline float vela_add(float x, float y, thread uint &bad) {
    float r = x + y;
    bad |= uint(fabs(r) < 0x1p-126f) & uint(x != -y);
    return r;
}
static inline float vela_sub(float x, float y, thread uint &bad) {
    float r = x - y;
    bad |= uint(fabs(r) < 0x1p-126f) & uint(x != y);
    return r;
}
static inline float vela_mul(float x, float y, thread uint &bad) {
    float r = x * y;
    bad |= uint(fabs(r) < 0x1p-126f) & uint(x != 0.0f) & uint(y != 0.0f);
    return r;
}
static inline float vela_div(float x, float y, thread uint &bad) {
    float r = x / y;
    bad |= uint(fabs(r) < 0x1p-126f) & uint(x != 0.0f) & uint(fabs(y) != INFINITY);
    return r;
}
static inline float vela_u64_f32(ulong n) {
    if (n >> 53 == 0) return float(n);
    // f64(n) rounds to 53 bits first. Repeat that with integers, ties to even.
    uint drop = 11u - uint(clz(n));
    ulong keep = n >> drop, rest = n & ((1ul << drop) - 1ul), half_ = 1ul << (drop - 1u);
    keep += ulong(rest > half_ || (rest == half_ && (keep & 1ul)));
    return float(keep) * float(1ul << drop);
}
static inline float vela_i64_f32(long n) {
    return n < 0 ? -vela_u64_f32(0ul - ulong(n)) : vela_u64_f32(ulong(n));
}
static inline long vela_sdiv(long a, long b) { return b == -1 ? long(0ul - ulong(a)) : a / b; }
static inline long vela_smod(long a, long b) { return b == -1 ? 0 : a % b; }
// fcvtzs saturates at both ends and turns a NaN into zero.
static inline long vela_f32_i64(float x) {
    if (x >= 9223372036854775808.0f) return 0x7fffffffffffffffl;
    if (x < -9223372036854775808.0f) return long(0x8000000000000000ul);
    return x == x ? long(x) : 0l;
}
static inline ulong vela_f32_u64(float x) { return ulong(x); }
// Widening a signaling NaN and rounding it back makes it quiet.
static inline uint vela_f32_quiet(uint bits) { return (bits & 0x7fffffffu) > 0x7f800000u ? bits | 0x00400000u : bits; }
