// Compare Metal arithmetic with this CPU, bit for bit.
//
//   numeric_probe PRELUDE.metal GROUP CASES
//
// GROUP is unary, binary, shape, convert, integer or all. PRELUDE holds the
// helper functions that generated shaders use. Each line reports how many
// results differ, how many differences no helper flagged (missed) and how many
// equal results were flagged without need. A missed difference is an error,
// except in the plain operations, which document what the device does alone.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <math.h>
#include <stdatomic.h>
#include <string.h>

#pragma STDC FP_CONTRACT OFF

enum { Lanes = 1 << 22, Workers = 4 };
enum { Exact, Plain };

static uint32_t bits(float x) { uint32_t u; memcpy(&u, &x, 4); return u; }
static float real(uint64_t u) { float x; memcpy(&x, &u, 4); return x; }
static uint64_t odd(float x) {
    uint32_t m = bits(x) & 0x7fffffffu;
    return (m != 0 && m < 0x00800000u) || m > 0x7f800000u;
}
static uint64_t compared(float x, float y) {
    return (x < y) | (x <= y) << 1 | (x == y) << 2 | (x != y) << 3 | (x > y) << 4 | (x >= y) << 5;
}
// C leaves these undefined out of range. The instructions do not.
static uint32_t to_u32(float x) { uint32_t r; __asm__("fcvtzu %w0, %s1" : "=r"(r) : "w"(x)); return r; }
static uint32_t to_i32(float x) { uint32_t r; __asm__("fcvtzs %w0, %s1" : "=r"(r) : "w"(x)); return r; }
static uint64_t to_u64(float x) { uint64_t r; __asm__("fcvtzu %x0, %s1" : "=r"(r) : "w"(x)); return r; }
static uint64_t to_i64(float x) { uint64_t r; __asm__("fcvtzs %x0, %s1" : "=r"(r) : "w"(x)); return r; }
static uint64_t sdiv(uint64_t a, uint64_t b) { uint64_t r; __asm__("sdiv %x0, %x1, %x2" : "=r"(r) : "r"(a), "r"(b)); return r; }

// Clang removes the pair of conversions, which changes signaling NaNs.
static uint32_t widened(float x) { double d; float r; __asm__("fcvt %d0, %s2\nfcvt %s1, %d0" : "=&w"(d), "=w"(r) : "w"(x)); return bits(r); }

// An operation reads the 64-bit words a and b. Its f32 operands are x and y
// from the low halves and z and w from the high halves. Metal sets r and may
// set bad. C gives the same value with one ARM64 instruction per operation.
#define ONE "float x = as_type<float>(uint(a)); "
#define TWO ONE "float y = as_type<float>(uint(b)); "
#define FOUR TWO "float z = as_type<float>(uint(a >> 32)), w = as_type<float>(uint(b >> 32)); "
#define X ONE "bad |= vela_odd(x); "
#define XY TWO "bad |= vela_odd(x) | vela_odd(y); "
#define XYZW FOUR "bad |= vela_odd(x) | vela_odd(y) | vela_odd(z) | vela_odd(w); "
// Flags only subnormal operands. What a NaN does is left to the device.
#define THIN TWO "bad |= uint((as_type<uint>(x) << 1) - 1u < 0x00ffffffu) | uint((as_type<uint>(y) << 1) - 1u < 0x00ffffffu); "
#define GIVE(v) "float q = " v "; bad |= uint(q != q); r = as_type<uint>(q);"
#define RAW(v) "r = as_type<uint>(" v ");"
#define SIX "r = ulong(x < y) | ulong(x <= y) << 1 | ulong(x == y) << 2 | ulong(x != y) << 3 | ulong(x > y) << 4 | ulong(x >= y) << 5;"
#define TINY "as_type<float>(0x0da24260u)" // 1e-30
#define OPERATIONS(OP) \
    OP(bits_round_trip, unary, Exact, ONE RAW("x"), (uint32_t)a) \
    OP(negate, unary, Exact, ONE RAW("-x"), bits(-x)) \
    OP(odd, unary, Exact, ONE "r = vela_odd(x);", odd(x)) \
    OP(sqrt, unary, Exact, X GIVE("precise::sqrt(x)"), bits(sqrtf(x))) \
    OP(sqrt_through_f64, unary, Exact, X GIVE("precise::sqrt(x)"), bits((float)sqrt((double)x))) \
    OP(sqrt_plain, unary, Plain, ONE RAW("precise::sqrt(x)"), bits(sqrtf(x))) \
    OP(sqrt_default, unary, Plain, X GIVE("sqrt(x)"), bits(sqrtf(x))) \
    OP(u32_to_f32, unary, Exact, RAW("float(uint(a))"), bits((float)(uint32_t)a)) \
    OP(i32_to_f32, unary, Exact, RAW("float(int(uint(a)))"), bits((float)(int32_t)(uint32_t)a)) \
    OP(f32_to_u32, unary, Exact, ONE "r = uint(x);", to_u32(x)) \
    OP(f32_to_i32, unary, Exact, ONE "r = uint(int(x));", to_i32(x)) \
    OP(f32_to_u64, unary, Exact, ONE "r = ulong(x);", to_u64(x)) \
    OP(f32_to_u64_helper, unary, Exact, ONE "r = vela_f32_u64(x);", to_u64(x)) \
    OP(f32_to_f64_to_f32, unary, Exact, ONE "r = vela_f32_quiet(uint(a));", widened(x)) \
    OP(f32_to_i64, unary, Exact, ONE "r = ulong(vela_f32_i64(x));", to_i64(x)) \
    OP(f32_to_i64_plain, unary, Plain, ONE "r = ulong(long(x));", to_i64(x)) \
    \
    OP(add, binary, Exact, XY GIVE("vela_add(x, y, bad)"), bits(x + y)) \
    OP(sub, binary, Exact, XY GIVE("vela_sub(x, y, bad)"), bits(x - y)) \
    OP(mul, binary, Exact, XY GIVE("vela_mul(x, y, bad)"), bits(x * y)) \
    OP(div, binary, Exact, XY GIVE("vela_div(x, y, bad)"), bits(x / y)) \
    OP(add_through_f64, binary, Exact, XY GIVE("vela_add(x, y, bad)"), bits((float)((double)x + (double)y))) \
    OP(sub_through_f64, binary, Exact, XY GIVE("vela_sub(x, y, bad)"), bits((float)((double)x - (double)y))) \
    OP(mul_through_f64, binary, Exact, XY GIVE("vela_mul(x, y, bad)"), bits((float)((double)x * (double)y))) \
    OP(div_through_f64, binary, Exact, XY GIVE("vela_div(x, y, bad)"), bits((float)((double)x / (double)y))) \
    OP(add_plain, binary, Plain, TWO RAW("x + y"), bits(x + y)) \
    OP(mul_plain, binary, Plain, TWO RAW("x * y"), bits(x * y)) \
    OP(div_plain, binary, Plain, TWO RAW("x / y"), bits(x / y)) \
    OP(compare, binary, Exact, XY SIX, compared(x, y)) \
    OP(compare_nan, binary, Exact, THIN SIX, compared(x, y)) \
    OP(nan_from_nan, binary, Exact, THIN "float p = x + y, q = x - y, t = x * y, v = x / y, u = precise::sqrt(x); r = uint(p != p) | uint(q != q) << 1 | uint(t != t) << 2 | uint(v != v) << 3 | uint(u != u) << 4;", \
        (uint64_t)(isnan(x + y) | isnan(x - y) << 1 | isnan(x * y) << 2 | isnan(x / y) << 3 | isnan(sqrtf(x)) << 4)) \
    OP(compare_plain, binary, Plain, TWO SIX, compared(x, y)) \
    \
    OP(product_plus, shape, Exact, XYZW "float p = vela_mul(x, y, bad); " GIVE("vela_add(p, z, bad)"), ({ float p = x * y; bits(p + z); })) \
    OP(product_minus, shape, Exact, XYZW "float p = vela_mul(x, y, bad); " GIVE("vela_sub(p, z, bad)"), ({ float p = x * y; bits(p - z); })) \
    OP(minus_product, shape, Exact, XYZW "float p = vela_mul(x, y, bad); " GIVE("vela_sub(z, p, bad)"), ({ float p = x * y; bits(z - p); })) \
    OP(two_products, shape, Exact, XYZW "float p = vela_mul(x, y, bad), s = vela_mul(z, w, bad); " GIVE("vela_add(p, s, bad)"), ({ float p = x * y, s = z * w; bits(p + s); })) \
    OP(product_plus_at_once, shape, Exact, XYZW "vela_add(vela_mul(x, y, bad), z, bad); " GIVE("x * y + z"), ({ float p = x * y; bits(p + z); })) \
    OP(dot, shape, Exact, XYZW "float s = 0.0f; for (int k = 0; k < 4; k++) s = vela_add(s, vela_mul(k & 1 ? x : z, k & 2 ? y : w, bad), bad); " GIVE("s"), ({ float s = 0; for (int k = 0; k < 4; k++) { float p = (k & 1 ? x : z) * (k & 2 ? y : w); s = s + p; } bits(s); })) \
    OP(add_back, shape, Exact, XYZW GIVE("vela_sub(vela_add(x, y, bad), y, bad)"), ({ float s = x + y; bits(s - y); })) \
    OP(sub_self, shape, Exact, XYZW GIVE("vela_sub(x, x, bad)"), bits(x - x)) \
    OP(add_zero, shape, Exact, XYZW GIVE("vela_add(x, 0.0f, bad)"), bits(x + 0.0f)) \
    OP(zero_minus, shape, Exact, XYZW GIVE("vela_sub(0.0f, x, bad)"), bits(0.0f - x)) \
    OP(times_zero, shape, Exact, XYZW GIVE("vela_mul(x, 0.0f, bad)"), bits(x * 0.0f)) \
    OP(over_self, shape, Exact, XYZW GIVE("vela_div(x, x, bad)"), bits(x / x)) \
    OP(over_three, shape, Exact, XYZW GIVE("vela_div(x, 3.0f, bad)"), bits(x / 3.0f)) \
    OP(over_255, shape, Exact, XYZW GIVE("vela_div(x, 255.0f, bad)"), bits(x / 255.0f)) \
    OP(common_factor, shape, Exact, XYZW GIVE("vela_add(vela_mul(x, y, bad), vela_mul(x, z, bad), bad)"), ({ float p = x * y, s = x * z; bits(p + s); })) \
    OP(over_root, shape, Exact, XYZW "float s = precise::sqrt(y); " GIVE("vela_div(x, s, bad)"), ({ float s = sqrtf(y); bits(x / s); })) \
    OP(root_squared, shape, Exact, XYZW "float s = precise::sqrt(x); " GIVE("vela_mul(s, s, bad)"), ({ float s = sqrtf(x); bits(s * s); })) \
    OP(constant_tiny, shape, Exact, GIVE("vela_mul(" TINY ", 1e-15f, bad)"), bits(1e-30f * 1e-15f)) \
    OP(constant_tiny_then, shape, Exact, XYZW GIVE("vela_mul(vela_mul(" TINY ", 1e-10f, bad), x, bad)"), ({ float p = 1e-30f * 1e-10f; bits(p * x); })) \
    OP(constant_tiny_plus, shape, Exact, XYZW GIVE("vela_add(vela_sub(1.5e-38f, 1.4e-38f, bad), x, bad)"), ({ float p = 1.5e-38f - 1.4e-38f; bits(p + x); })) \
    \
    OP(u64_to_f32, convert, Exact, RAW("float(a)"), bits((float)a)) \
    OP(i64_to_f32, convert, Exact, RAW("float(long(a))"), bits((float)(int64_t)a)) \
    OP(u64_to_f64_to_f32, convert, Exact, RAW("vela_u64_f32(a)"), bits((float)(double)a)) \
    OP(i64_to_f64_to_f32, convert, Exact, RAW("vela_i64_f32(long(a))"), bits((float)(double)(int64_t)a)) \
    OP(u64_to_f32_once, convert, Plain, RAW("float(a)"), bits((float)(double)a)) \
    \
    OP(mul64, integer, Exact, "r = a * b;", a * b) \
    OP(udiv64, integer, Exact, "r = b == 0 ? 0 : a / b;", b ? a / b : 0) \
    OP(umod64, integer, Exact, "r = b == 0 ? 0 : a % b;", b ? a % b : 0) \
    OP(sdiv64, integer, Exact, "r = b == 0 ? 0 : ulong(vela_sdiv(long(a), long(b)));", b ? sdiv(a, b) : 0) \
    OP(smod64, integer, Exact, "r = b == 0 ? 0 : ulong(vela_smod(long(a), long(b)));", b ? a - sdiv(a, b) * b : 0) \
    OP(sdiv64_plain, integer, Plain, "r = b == 0 ? 0 : ulong(long(a) / long(b));", b ? sdiv(a, b) : 0) \
    OP(smod64_plain, integer, Plain, "r = b == 0 ? 0 : ulong(long(a) % long(b));", b ? a - sdiv(a, b) * b : 0) \
    OP(shl64, integer, Exact, "r = a << (b & 63);", a << (b & 63)) \
    OP(shr64, integer, Exact, "r = a >> (b & 63);", a >> (b & 63)) \
    OP(sar64, integer, Exact, "r = ulong(long(a) >> (b & 63));", (uint64_t)((int64_t)a >> (b & 63))) \
    OP(shl64_plain, integer, Plain, "r = a << b;", a << (b & 63)) \
    OP(shr64_plain, integer, Plain, "r = a >> b;", a >> (b & 63)) \
    OP(less, integer, Exact, "r = ulong(a < b) | ulong(long(a) < long(b)) << 1 | ulong(a == b) << 2;", (a < b) | (uint64_t)((int64_t)a < (int64_t)b) << 1 | (uint64_t)(a == b) << 2) \
    OP(mul32, integer, Exact, "r = uint(a) * uint(b);", (uint32_t)a * (uint32_t)b) \
    OP(add32, integer, Exact, "r = uint(a) + uint(b);", (uint32_t)a + (uint32_t)b) \
    OP(sub32, integer, Exact, "r = uint(a) - uint(b);", (uint32_t)a - (uint32_t)b) \
    OP(udiv32, integer, Exact, "r = uint(b) == 0 ? 0 : uint(a) / uint(b);", (uint32_t)b ? (uint32_t)a / (uint32_t)b : 0) \
    OP(umod32, integer, Exact, "r = uint(b) == 0 ? 0 : uint(a) % uint(b);", (uint32_t)b ? (uint32_t)a % (uint32_t)b : 0) \
    OP(shl32, integer, Exact, "r = uint(a) << (uint(b) & 31);", (uint32_t)a << (b & 31)) \
    OP(shr32, integer, Exact, "r = uint(a) >> (uint(b) & 31);", (uint32_t)a >> (b & 31))

#define REFERENCE(name, group, kind, metal, value) \
    static uint64_t cpu_##name(uint64_t a, uint64_t b) { \
        float x = real(a), y = real(b), z = real(a >> 32), w = real(b >> 32); \
        (void)x; (void)y; (void)z; (void)w; \
        return (value); \
    }
OPERATIONS(REFERENCE)

typedef struct { const char *name, *group; int kind; const char *metal; uint64_t (*cpu)(uint64_t, uint64_t); } Operation;
#define ROW(name, group, kind, metal, value) {#name, #group, kind, metal, cpu_##name},
static const Operation operations[] = {OPERATIONS(ROW)};
enum { OperationCount = sizeof operations / sizeof *operations };

typedef struct { _Atomic uint64_t tested, differ, missed, needless; _Atomic int shown; } Count;
static Count counts[OperationCount];
static id<MTLComputePipelineState> pipelines[OperationCount];
static id<MTLDevice> device;
static id<MTLLibrary> library;
static id<MTLCommandQueue> queue;
static id<MTLBuffer> left, right, result, flags;

static void stop(const char *what, NSError *error) {
    fprintf(stderr, "%s: %s\n", what, error.description.UTF8String);
    exit(2);
}

static void dispatch(id<MTLComputePipelineState> state, NSArray<id<MTLBuffer>> *buffers, NSUInteger threads) {
    id<MTLCommandBuffer> command = [queue commandBuffer];
    id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
    [encoder setComputePipelineState:state];
    for (NSUInteger i = 0; i < buffers.count; i++) [encoder setBuffer:buffers[i] offset:0 atIndex:i];
    [encoder dispatchThreads:MTLSizeMake(threads, 1, 1)
        threadsPerThreadgroup:MTLSizeMake(state.maxTotalThreadsPerThreadgroup, 1, 1)];
    [encoder endEncoding];
    [command commit];
    [command waitUntilCompleted];
    if (command.status != MTLCommandBufferStatusCompleted) stop("command", command.error);
}

static id<MTLComputePipelineState> pipeline(NSString *name) {
    NSError *error = nil;
    id<MTLComputePipelineState> state = [device newComputePipelineStateWithFunction:[library newFunctionWithName:name] error:&error];
    if (!state) stop(name.UTF8String, error);
    return state;
}

// Run every operation of the group on the operands now in left and right.
static void batch(const char *group) {
    for (int n = 0; n < OperationCount; n++) {
        const Operation *op = &operations[n];
        if (strcmp(op->group, group)) continue;
        if (!pipelines[n]) pipelines[n] = pipeline([@"test_" stringByAppendingString:@(op->name)]);
        dispatch(pipelines[n], @[left, right, result, flags], Lanes);
        const uint64_t *a = left.contents, *b = right.contents, *r = result.contents;
        const uint32_t *f = flags.contents;
        Count *count = &counts[n];
        dispatch_apply(Workers, DISPATCH_APPLY_AUTO, ^(size_t worker) {
            uint64_t differ = 0, missed = 0, needless = 0;
            for (size_t i = worker * (Lanes / Workers), end = i + Lanes / Workers; i < end; i++) {
                uint64_t want = op->cpu(a[i], b[i]);
                if (r[i] == want) { needless += f[i] != 0; continue; }
                differ++;
                if (f[i]) continue;
                missed++;
                if (op->kind == Exact && count->shown++ < 6)
                    printf("  %s a=%016llx b=%016llx cpu=%016llx gpu=%016llx\n", op->name, a[i], b[i], want, r[i]);
            }
            count->tested += Lanes / Workers;
            count->differ += differ;
            count->missed += missed;
            count->needless += needless;
        });
    }
}

// Copy every f32 pattern through device float memory, not through integers.
static int memory(void) {
    id<MTLComputePipelineState> state = pipeline(@"copy_floats");
    uint32_t *a = left.contents;
    const uint32_t *r = result.contents;
    uint64_t wrong = 0;
    for (uint64_t base = 0; base < 1ull << 32; base += Lanes * 2) @autoreleasepool {
        for (uint64_t i = 0; i < Lanes * 2; i++) a[i] = (uint32_t)(base + i);
        dispatch(state, @[left, result], Lanes * 2);
        for (uint64_t i = 0; i < Lanes * 2; i++) wrong += r[i] != (uint32_t)(base + i);
    }
    printf("%s float_memory tested=%llu differ=%llu missed=%llu needless=0\n", wrong ? "FAIL" : "ok", 1ull << 32, wrong, wrong);
    return wrong != 0;
}

static uint64_t seed = 0x9e3779b97f4a7c15u;
static uint64_t next(void) {
    uint64_t z = seed += 0x9e3779b97f4a7c15u;
    z = (z ^ z >> 30) * 0xbf58476d1ce4e5b9u;
    z = (z ^ z >> 27) * 0x94d049bb133111ebu;
    return z ^ z >> 31;
}

// Values around the limits of each exponent range and of f32 precision.
static size_t float_edges(uint64_t *out) {
    static const uint32_t mantissas[] = {0, 1, 2, 3, 0x200000, 0x3504f3, 0x3fffff, 0x400000, 0x400001, 0x555555, 0x7ffffd, 0x7ffffe, 0x7fffff};
    static const uint32_t exponents[] = {0, 1, 2, 3, 12, 23, 24, 25, 26, 63, 64, 65, 102, 103, 104, 125, 126, 127, 128, 129, 149, 150, 151, 152, 158, 159, 189, 190, 191, 192, 230, 252, 253, 254, 255};
    size_t n = 0;
    for (size_t e = 0; e < sizeof exponents / 4; e++)
        for (size_t m = 0; m < sizeof mantissas / 4; m++)
            for (uint32_t s = 0; s < 2; s++) out[n++] = s << 31 | exponents[e] << 23 | mantissas[m];
    return n;
}
static size_t word_edges(uint64_t *out) {
    static const uint64_t more[] = {3, 5, 6, 7, 10, 100, 1000, 0x5555555555555555u, 0xaaaaaaaaaaaaaaaau, 0xfffffffffffffc00u, 0xfffffffffffffbffu, 0x7ffffffffffffe00u, 0x7ffffffffffffdffu};
    size_t n = 0;
    for (int k = 0; k < 64; k++)
        for (int d = -2; d <= 2; d++) {
            uint64_t v = (1ull << k) + (uint64_t)(int64_t)d;
            out[n++] = v;
            out[n++] = 0 - v;
        }
    for (size_t i = 0; i < sizeof more / 8; i++) out[n++] = more[i];
    return n;
}

// Random floats are usually far apart, which hides rounding and underflow.
// Bring some exponents close to p, and aim some products and quotients with p
// at the smallest and largest normal numbers.
static uint32_t partner(uint32_t p, uint32_t q, uint32_t how) {
    uint32_t e = p >> 23 & 255, near = how >> 3 & 31, f;
    switch (how & 7) {
    case 0: case 1: f = e + (near & 3) - 1; break;
    case 2: f = e + near - 15; break;
    case 3: f = 127 - e + near - 23; break;
    case 4: f = e + 141 - near; break;
    case 5: f = 381 - e - (near & 3); break;
    default: return q;
    }
    return (q & 0x807fffffu) | (f & 255) << 23;
}

static void floats(const char *group, uint64_t total) {
    static uint64_t edge[1024];
    uint64_t edges = float_edges(edge), pairs = edges * edges, at = 0;
    uint64_t *a = left.contents, *b = right.contents;
    for (uint64_t done = 0; done < total || at < pairs; done += Lanes) @autoreleasepool {
        for (size_t i = 0; i < Lanes; i++) {
            uint64_t u = next(), v = next(), how = next();
            uint32_t x = (uint32_t)u, y = partner(x, (uint32_t)v, (uint32_t)how);
            if (at < pairs) { x = (uint32_t)edge[at / edges]; y = (uint32_t)edge[at % edges]; at++; }
            // z follows x * y closely in half of the cases, so sums cancel.
            uint32_t z = partner(x, (uint32_t)(u >> 32), (uint32_t)(how >> 8));
            if (how >> 16 & 1) z = bits(real(x) * real(y)) ^ (uint32_t)(how >> 17 & 7) ^ (uint32_t)(how >> 20 & 1) << 31;
            uint32_t w = partner(z, (uint32_t)(v >> 32), (uint32_t)(how >> 24));
            a[i] = x | (uint64_t)z << 32;
            b[i] = y | (uint64_t)w << 32;
        }
        batch(group);
    }
}

static void words(const char *group, uint64_t total) {
    static uint64_t edge[1024];
    uint64_t edges = word_edges(edge), pairs = edges * edges, at = 0;
    uint64_t *a = left.contents, *b = right.contents;
    for (uint64_t done = 0; done < total || at < pairs; done += Lanes) @autoreleasepool {
        for (size_t i = 0; i < Lanes; i++) {
            if (at < pairs) { a[i] = edge[at / edges]; b[i] = edge[at % edges]; at++; continue; }
            uint64_t how = next(), p = next() >> (how & 63), q = next() >> (how >> 6 & 63);
            a[i] = how >> 12 & 1 ? 0 - p : p;
            b[i] = how >> 13 & 1 ? 0 - q : q;
        }
        batch(group);
    }
}

// Every 32-bit pattern, or one random pattern from each of many equal parts.
static void patterns(uint64_t total) {
    uint64_t stride = total >= 1ull << 32 ? 1 : (1ull << 32) / (total < Lanes ? Lanes : total);
    uint64_t *a = left.contents;
    for (uint64_t base = 0; base < 1ull << 32; base += Lanes * stride) @autoreleasepool {
        for (uint64_t i = 0; i < Lanes; i++) a[i] = (uint32_t)(base + i * stride + next() % stride);
        batch("unary");
    }
}

int main(int argc, char **argv) { @autoreleasepool {
    if (argc != 4) { fprintf(stderr, "usage: numeric_probe PRELUDE.metal GROUP CASES\n"); return 2; }
    const char *group = argv[2];
    uint64_t total = strtoull(argv[3], 0, 10);
    device = MTLCopyAllDevices().firstObject;
    if (!device) { printf("no device\n"); return 3; }
    NSError *error = nil;
    NSMutableString *source = [NSMutableString stringWithContentsOfFile:@(argv[1]) encoding:NSUTF8StringEncoding error:&error];
    if (!source) stop("prelude", error);
    [source appendString:@"\nkernel void copy_floats(device const float *a [[buffer(0)]], device float *r [[buffer(1)]], uint i [[thread_position_in_grid]]) { r[i] = a[i]; }\n"];
    for (int n = 0; n < OperationCount; n++)
        [source appendFormat:@"kernel void test_%s(device const ulong *A [[buffer(0)]], device const ulong *B [[buffer(1)]], device ulong *R [[buffer(2)]], device uint *F [[buffer(3)]], uint i [[thread_position_in_grid]]) { ulong a = A[i], b = B[i], r = 0; uint bad = 0; { %s } R[i] = r; F[i] = bad; }\n", operations[n].name, operations[n].metal];
    MTLCompileOptions *options = [MTLCompileOptions new];
    options.mathMode = MTLMathModeSafe;
    library = [device newLibraryWithSource:source options:options error:&error];
    if (!library) stop("library", error);
    queue = [device newCommandQueue];
    left = [device newBufferWithLength:Lanes * 8 options:MTLResourceStorageModeShared];
    right = [device newBufferWithLength:Lanes * 8 options:MTLResourceStorageModeShared];
    result = [device newBufferWithLength:Lanes * 8 options:MTLResourceStorageModeShared];
    flags = [device newBufferWithLength:Lanes * 4 options:MTLResourceStorageModeShared];
    printf("device %s\n", device.name.UTF8String);
    int failed = 0, all = !strcmp(group, "all");
    if (all || !strcmp(group, "unary")) { failed |= memory(); patterns(total); }
    if (all || !strcmp(group, "binary")) floats("binary", total);
    if (all || !strcmp(group, "shape")) floats("shape", total);
    if (all || !strcmp(group, "convert")) words("convert", total);
    if (all || !strcmp(group, "integer")) words("integer", total);
    for (int n = 0; n < OperationCount; n++) {
        Count *c = &counts[n];
        if (!c->tested) continue;
        int bad = operations[n].kind == Exact && c->missed;
        failed |= bad;
        printf("%s %s tested=%llu differ=%llu missed=%llu needless=%llu\n",
               bad ? "FAIL" : operations[n].kind == Exact ? "ok" : "plain",
               operations[n].name, c->tested, c->differ, c->missed, c->needless);
    }
    return failed;
}}
