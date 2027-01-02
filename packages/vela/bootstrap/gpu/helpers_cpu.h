// The little of Metal's language that the helpers of prelude.vel and the
// programs of helpers_test.py use, so that clang++ compiles the same text.
typedef unsigned int uint;
typedef unsigned long ulong;
typedef unsigned char uchar;
typedef uint atomic_uint;
#define device
#define thread
// For numbers outside of functions. helpers_test.py replaces it in parameters.
#define constant static const
#define INFINITY __builtin_inff()
enum { memory_order_relaxed };
#define atomic_store_explicit(at, value, order) (*(at) = (value))

struct uint2 {
    uint x, y;
    uint2(uint a, uint b) : x(a), y(b) {}
};
template <typename T, typename S> static T as_type(S from) {
    T to;
    static_assert(sizeof to == sizeof from, "as_type keeps the size");
    __builtin_memcpy(&to, &from, sizeof to);
    return to;
}
template <typename T> static T min(T a, T b) { return b < a ? b : a; }
template <typename T> static T subsat(T a, T b) { return a < b ? 0 : a - b; }
static uint clz(uint n) { return n ? uint(__builtin_clz(n)) : 32; }
static ulong clz(ulong n) { return n ? ulong(__builtin_clzl(n)) : 64; }
static uint ctz(uint n) { return n ? uint(__builtin_ctz(n)) : 32; }
static float abs(float x) { return __builtin_fabsf(x); }
namespace precise {
static float sqrt(float x) { return __builtin_sqrtf(x); }
}
