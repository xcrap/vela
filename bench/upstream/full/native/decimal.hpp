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

// Little-endian lanes. Reject the entire group on any nondigit.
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

// Scan a contiguous run of decimal digits, never reading past end.
// The caller checks the total width across both sides of the point.
inline const char *scan(const char *p, const char *end, uint64_t &x) {
    while (end - p >= 8) {
        uint64_t block;
        memcpy(&block, p, 8);
        if (!digits(block, x)) break;
        p += 8;
    }
    while (p != end && unsigned(*p-'0') < 10) x = x*10 + (*p++ - '0');
    return p;
}

// Read the actual formatted bytes. Combine the two digit runs before
// applying the decimal exponent. Fall back on other spellings and ties.
inline bool parse(const char *p, const char *end, uint64_t &bits) {
    if (p == end) return false;
    bool negative = *p == '-';
    p += negative;
    const char *start = p;
    uint64_t x = 0;
    if (end-p >= 4 && end-p < 8) {
        // Overlapping reads cover exactly four to seven bytes. Prefix
        // the unused low lanes with ASCII zeroes before validation.
        uint32_t first, last;
        memcpy(&first, p, 4);
        memcpy(&last, end-4, 4);
        uint64_t block = uint64_t(last)<<32 | (uint64_t(first) << (8*(8-(end-p))));
        block |= UINT64_C(0x3030303030303030) >> (8*(end-p));
        if (digits(block, x)) p=end;
    }
    p = scan(p, end, x);
    if (p == start || p-start > 19) return false;
    int places = 0;
    if (p != end && *p == '.') {
        const char *fraction = ++p;
        p = scan(p, end, x);
        if (p == fraction || p-start > 20) return false;
        places = int(p-fraction);
    }
    int e = 0;
    if (p != end) {
        if ((*p != 'e' && *p != 'E') || ++p == end) return false;
        bool neg = *p == '-';
        if (neg || *p == '+') ++p;
        if (p == end) return false;
        while (p != end && unsigned(*p-'0') < 10 && e < limit+places) e=e*10 + (*p++ - '0');
        if (p != end) return false;
        if (neg) e = -e;
    }
    e -= places;
    if (e < -limit || e > limit) return false;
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

#ifndef VELA_USE_FMT
// For d = m / 2^f, choose the finest decimal grid with 10^k < 2^f.
// Its spacing exceeds the width of the rounding interval, so finding
// one grid point proves that no shorter decimal can be a different
// value. The next finer grid would require resolving multiple candidates.
struct Grid {
    uint64_t factor;
    unsigned places;
    unsigned shift;
};
constexpr auto grids = [] {
    std::array<Grid, 53> plans{};
    for (unsigned f = 0; f <= 52; ++f) {
        uint64_t power = 1;
        unsigned k = 0;
        while (power * 10 < (uint64_t(1) << f)) {
            power *= 10;
            ++k;
        }
        plans[f] = {power >> k, k, f-k};
    }
    return plans;
}();

inline size_t fixed(uint64_t m, Grid g, bool negative, char *out, size_t cap) {
    // At scale 10^k the bounds are (m +/- 1/2) * 5^k / 2^(f-k).
    // Both endpoints have odd numerators over an even denominator.
    // Test whether the distance down from the upper bound fits the interval.
    wide upper = wide(m) * g.factor + g.factor / 2;
    if ((uint64_t(upper) & ((uint64_t(1) << g.shift) - 1)) >= g.factor) return 0;
    uint64_t digits = uint64_t(upper >> g.shift);
    // Nonintegral, at least one integer digit, at most 16 digits in
    // total. A point plus exponent cannot be shorter than fixed form.
    char *p = out;
    if (negative) *p++ = '-';
    p = std::to_chars(p, out+cap, digits).ptr;
    memmove(p-g.places+1, p-g.places, g.places);
    p[-int(g.places)] = '.';
    ++p;
    while (p[-1] == '0') --p;
    return p-out;
}
#endif

inline size_t shortest(double value, char *out, size_t cap) {
    if (value >= -0x1p53 && value <= 0x1p53 && std::trunc(value) == value &&
        value != 0 && cap >= 18) {
        return std::to_chars(out, out+cap, int64_t(value)).ptr-out;
    }
#ifndef VELA_USE_FMT
    uint64_t bits = std::bit_cast<uint64_t>(value);
    unsigned exponent = unsigned(bits >> 52) & 2047;
    // With at least four fractional bits, a noninteger >= 1 can have
    // one or more fractional decimal places on a unique grid.
    if (exponent >= 1023 && exponent <= 1075-4 && cap >= 18) {
        unsigned f = 1075 - exponent;
        uint64_t m = (bits & ((uint64_t(1) << 52) - 1)) | (uint64_t(1) << 52);
        // 5^4 is the largest power of five whose product with every
        // 53-bit significand fits in 64 bits. Try this cheap grid first.
        if (f >= 14) {
            if (size_t n = fixed(m, {625, 4, f-4}, bits >> 63, out, cap)) return n;
        }
        if (grids[f].places != 4) {
            if (size_t n = fixed(m, grids[f], bits >> 63, out, cap)) return n;
        }
    }
    // A larger binary64 integer below 2^64 is at most 1024 units from
    // either rounding boundary. Scientific notation could compete with
    // the exact integer only after dropping at least five digits (point,
    // 'e', sign and two exponent digits), so exclude all such intervals.
    if (exponent >= 1076 && exponent < 1087 && cap >= 21) {
        uint64_t n = uint64_t(std::abs(value));
        uint64_t tail = n % 100000;
        if (tail > 1024 && tail < 100000-1024) {
            char *p = out;
            if (bits >> 63) *p++ = '-';
            return std::to_chars(p, out+cap, n).ptr-out;
        }
    }
#endif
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
