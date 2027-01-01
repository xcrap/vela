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
    // Division of two exactly represented integers needs just one
    // rounding. Every 10^k through k = 22 is exact (5^22 < 2^53).
    if (x <= (1ULL << 53) && e < 0 && e >= -22) {
        static constexpr auto powers = [] {
            std::array<double, 23> a{1};
            for (int i = 1; i <= 22; ++i) a[i] = a[i-1] * 10;
            return a;
        }();
        bits = (uint64_t(negative)<<63) | std::bit_cast<uint64_t>(double(x) / powers[-e]);
        return true;
    }

    // Normalize before multiplying. The top word is at least 2^62.
    // Dropping the low word and rounding the scale down each cost
    // less than one unit. After a possible one-bit shift the total
    // error is < 4. Defer only intervals that can reach the midpoint.
    const auto &s = table[limit+e];
    int leading = std::countl_zero(x);
    uint64_t high = uint64_t((wide(x << leading) * s.lower) >> 64);
    int adjust = 1 - int(high >> 63);
    high <<= adjust;
    unsigned rem = high & 2047;
    if (1024 - rem < 4) return false;
    int len = 128 - leading - adjust;
    bits = (uint64_t(negative)<<63) + (uint64_t(len+1021+s.power)<<52) +
           (high>>11) + (rem>1024);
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
    // Through f=89, 5^k fits a word and f-k <= 63.
    std::array<Grid, 90> plans{};
    for (unsigned f = 0; f < plans.size(); ++f) {
        wide power = 1;
        unsigned k = 0;
        while (power * 10 < (wide(1) << f)) {
            power *= 10;
            ++k;
        }
        plans[f] = {uint64_t(power >> k), k, f-k};
    }
    return plans;
}();

inline size_t fixed(uint64_t m, Grid g, bool negative, char *out, size_t cap,
                    bool finest = false, bool small = false) {
    // At scale 10^k the bounds are (m +/- 1/2) * 5^k / 2^(f-k).
    // Both endpoints have odd numerators over an even denominator.
    // Test whether the distance down from the upper bound fits the interval.
    wide scaled = wide(m) * g.factor;
    wide upper = scaled + g.factor / 2;
    uint64_t digits = uint64_t(upper >> g.shift);
    if ((uint64_t(upper) & ((uint64_t(1) << g.shift) - 1)) >= g.factor) {
        if (!finest) return 0;
        // The next grid spacing is below one ulp. Its nearest point
        // therefore rounds back, and the previous grid had no candidate.
        // One more factor of five still fits the 128-bit product.
        scaled *= 5;
        ++g.places;
        --g.shift;
        uint64_t half = uint64_t(1) << (g.shift-1);
        uint64_t rem = uint64_t(scaled) & (2*half-1);
        digits = uint64_t(scaled >> g.shift);
        digits += rem > half || (rem == half && (digits & 1));
    }
    char *p = out;
    if (negative) *p++ = '-';
    if (small) {
        // Leave room to insert the point without moving a scientific
        // significand. With magnitude below one the exponent is negative.
        char *end = std::to_chars(p+1, out+cap, digits).ptr;
        int exponent = int(g.places) - int(end-p-1) + 1;
        while (end[-1] == '0') --end;
        int count = int(end-p-1);
        if (exponent <= 0 || count == 1) return 0;
        // For two or more digits fixed and scientific tie at 10^-4.
        if (exponent <= 4) {
            memmove(p+1+exponent, p+1, count);
            p[0] = '0';
            p[1] = '.';
            memset(p+2, '0', exponent-1);
            return p+1+exponent+count-out;
        }
        p[0] = p[1];
        p[1] = '.';
        *end++ = 'e';
        *end++ = '-';
        *end++ = char('0' + exponent / 10);
        *end++ = char('0' + exponent % 10);
        return end-out;
    }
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
    // Powers of two have unequal rounding intervals. Leave them and
    // small buffers to the standard formatter. A sign, 17 digits,
    // a point and a four-byte exponent need at most 23 bytes.
    if (exponent >= 1075-89 && exponent <= 1075-4 && cap >= 23) {
        unsigned f = 1075 - exponent;
        uint64_t m = (bits & ((uint64_t(1) << 52) - 1)) | (uint64_t(1) << 52);
        // 5^4 is the largest power of five whose product with every
        // 53-bit significand fits in 64 bits. Try this cheap grid first.
        if (f >= 14 && f <= 52) {
            if (size_t n = fixed(m, {625, 4, f-4}, bits >> 63, out, cap)) return n;
        }
        if (m != (1ULL << 52)) {
            if (size_t n = fixed(m, grids[f], bits >> 63, out, cap, true, f > 52)) return n;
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
