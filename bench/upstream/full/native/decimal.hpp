#pragma once
#include <array>
#include <bit>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>

#ifdef VELA_USE_FMT
#define FMT_HEADER_ONLY
#include <fmt/format.h>
#endif

namespace decimal {
using wide = __uint128_t;

// Normalized interval for 10^e. With -38 <= e <= 38, the integer
// powers and all remainders in the long division fit in 128 bits.
// lower * 2^power <= 10^e < (lower + 1) * 2^power.
struct Scale {
    uint64_t lower;
    int power;
};
constexpr int limit = 38;

constexpr Scale scale(int e) {
    wide factor = 1;
    for (int i = 0; i < (e < 0 ? -e : e); ++i) factor *= 10;
    int bits = 0;
    for (wide t = factor; t; t >>= 1) ++bits;
    if (e >= 0) {
        wide normalized = bits <= 64 ? factor << (64-bits) : factor >> (bits-64);
        return {uint64_t(normalized), bits-64};
    }
    wide rem = (wide(1) << bits) - factor;
    uint64_t frac = 1;
    for (int j = 0; j < 63; ++j) {
        rem *= 2;
        frac = frac * 2 + (rem >= factor);
        if (rem >= factor) rem -= factor;
    }
    return {frac, -bits-63};
}

constexpr auto table = [] {
    std::array<Scale, 2 * limit + 1> a{};
    for (int i = -limit; i <= limit; ++i) a[limit+i] = scale(i);
    return a;
}();

// ARM64 little-endian lanes. Reject the entire group on any nondigit.
inline bool digits(uint64_t block, uint64_t &acc) {
    uint64_t bad = ((block - 0x3030303030303030ULL) |
                    (block + 0x4646464646464646ULL)) & 0x8080808080808080ULL;
    if (bad) return false;
    uint64_t x = block & 0x0f0f0f0f0f0f0f0fULL;
    x = (x*10 + (x>>8)) & 0x00ff00ff00ff00ffULL;
    x = (x*100 + (x>>16)) & 0x0000ffff0000ffffULL;
    acc = acc*100000000 + uint32_t(x)*10000 + (x>>32);
    return true;
}

// Fast path for a signed decimal integer with an optional exponent.
// The caller falls back to std::from_chars for other spellings and ties.
inline bool parse(const char *p, const char *end, uint64_t &bits) {
    if (p == end) return false;
    bool negative = *p == '-';
    p += negative;
    const char *start = p;
    uint64_t x = 0;
    while (end - p >= 8) {
        uint64_t block;
        memcpy(&block, p, 8);
        if (!digits(block, x)) break;
        p += 8;
    }
    if (p == start && end-p >= 4 && end-p < 8) {
        // Overlapping reads cover exactly four to seven bytes. Prefix
        // the unused low lanes with ASCII zeroes before validation.
        uint32_t first, last;
        memcpy(&first, p, 4);
        memcpy(&last, end-4, 4);
        uint64_t block = uint64_t(last)<<32 | (uint64_t(first) << (8*(8-(end-p))));
        block |= UINT64_C(0x3030303030303030) >> (8*(end-p));
        if (digits(block, x)) p=end;
    }
    while (p != end && unsigned(*p-'0') < 10) x = x*10 + (*p++ - '0');
    if (p == start || p-start > 19) return false;
    int e = 0;
    if (p != end) {
        if (*p++ != 'e' || p == end) return false;
        bool neg = *p == '-';
        p += neg;
        if (p == end) return false;
        while (p != end && unsigned(*p-'0') < 10 && e < limit) e=e*10 + (*p++ - '0');
        if (p != end || e > limit) return false;
        if (neg) e = -e;
    }
    if (!x || !e) {
        double d = double(x);
        bits = std::bit_cast<uint64_t>(negative ? -d : d);
        return true;
    }
    // The true product lies in [prod, prod+x). Round to a 53-bit
    // significand only when this interval cannot touch the midpoint.
    // These exponents are always normal. An upward carry increments
    // the encoded exponent along with the significand.
    const auto &s = table[limit+e];
    wide prod = wide(x) * s.lower;
    int len = 128 - std::countl_zero(uint64_t(prod>>64));
    if (len == 64) len = 64 - std::countl_zero(uint64_t(prod));
    int cut = len - 53;
    wide half = wide(1) << (cut-1);
    wide rem = prod & ((half<<1)-1);
    if (rem <= half && rem+x >= half) return false;
    bits = (uint64_t(negative)<<63) + (uint64_t(len+1021+s.power)<<52) +
           uint64_t(prod>>cut) + (rem>half);
    return true;
}

inline size_t shortest(double value, char *out, size_t cap) {
    if (value >= -0x1p53 && value <= 0x1p53 && std::trunc(value) == value &&
        value != 0 && cap >= 18) {
        return std::to_chars(out, out+cap, int64_t(value)).ptr-out;
    }
#ifdef VELA_USE_FMT
    // Dragonbox supplies shortest round-trip digits. Emit a real decimal
    // significand and optional exponent, parsed independently from the bytes.
    if (std::isfinite(value) && value != 0 && cap >= 40) {
        char *p = out;
        if (std::signbit(value)) *p++ = '-';
        auto d = fmt::detail::dragonbox::to_decimal(std::abs(value));
        p = std::to_chars(p, out+cap, d.significand).ptr;
        if (d.exponent) {
            *p++ = 'e';
            p = std::to_chars(p, out+cap, d.exponent).ptr;
        }
        return p-out;
    }
#endif
    auto result = std::to_chars(out, out+cap, value);
    if (result.ec != std::errc{}) abort();
    return result.ptr-out;
}
}
