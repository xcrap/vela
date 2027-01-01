// Differential checks for the native float conversion adapter.
#include "native/decimal.hpp"
#include <cassert>
#include <limits>
#include <random>
#include <string>

static bool check_parse(const char *begin, const char *end) {
    double reference;
    auto read = std::from_chars(begin, end, reference);
    uint64_t bits;
    if (decimal::parse(begin, end, bits)) {
        assert(read.ec == std::errc{} && read.ptr == end);
        assert(bits == std::bit_cast<uint64_t>(reference));
        return true;
    }
    return false;
}

static void roundtrip(uint64_t bits) {
    double value = std::bit_cast<double>(bits);
    if (!std::isfinite(value)) return;
    char buffer[65];
    buffer[64] = '#';
    size_t n = decimal::shortest(value, buffer, 64);
    assert(n > 0 && n <= 64 && buffer[64] == '#');
#ifndef VELA_USE_FMT
    // Keep every byte of the original C++20 formatter, including the
    // existing small-integer choice and the spelling of signed zero.
    char expected[64];
    auto original = value >= -0x1p53 && value <= 0x1p53 && value != 0 &&
                    std::trunc(value) == value
        ? std::to_chars(expected, expected+64, int64_t(value))
        : std::to_chars(expected, expected+64, value);
    assert(original.ec == std::errc{} && original.ptr == expected+n);
    assert(memcmp(expected, buffer, n) == 0);
    for (size_t cap : {n < 18 ? size_t(18) : n, size_t(22), size_t(23)}) {
        if (cap < n || cap > 23) continue;
        char narrow[24];
        narrow[cap] = '#';
        assert(decimal::shortest(value, narrow, cap) == n);
        assert(narrow[cap] == '#' && memcmp(narrow, expected, n) == 0);
    }
#endif
    double result;
    auto read = std::from_chars(buffer, buffer + n, result);
    assert(read.ptr == buffer+n && read.ec == std::errc{});
    assert(std::bit_cast<uint64_t>(result) == bits);
    check_parse(buffer, buffer+n);
}

int main() {
    std::mt19937_64 random(92);
    for (uint64_t e = 0; e < 2047; ++e) {
        auto word = e << 52;
        for (int delta = -4; delta <= 4; ++delta) {
            roundtrip(word+delta);
            roundtrip((word+delta) | (1ULL<<63));
        }
    }
    for (const std::string input : {"", "-", "e", "-e", "0e-", "e123", "123e",
                                    "09.5", "00123 ", "0000123x", "000000000000000001e1",
                                    "-0", "0e17", "9007199254740993", "10000000000000000000",
                                    "9999999999999999999e38", "1e-39", "-1e39"}) {
        check_parse(input.data(), input.data()+input.size());
    }
    for (const std::string input : {"3.14", "-0.00", "12.5e+02", "1.25E-03",
                                    "1234567.890123456", "0.00123456789012345",
                                    "1.2345678901234567e-08", "9876543210.125e+12"}) {
        assert(check_parse(input.data(), input.data()+input.size()));
        for (size_t i = 0; i < input.size(); ++i) {
            std::string mutated = input;
            for (int byte = 0; byte <= 255; ++byte) {
                mutated[i] = char(byte);
                check_parse(mutated.data(), mutated.data()+mutated.size());
            }
        }
    }
    for (const std::string input : {"1..0", ".e0", "-.e+3", "+1", "3.-0", "1.e",
                                    "1.e+", ".1E-", "1.1 +0", "12e1.2", "--1"}) {
        assert(!check_parse(input.data(), input.data()+input.size()));
    }
    // The exact quotient shortcut stops at 2^53 and 10^-22.
    // Test both sides, and spellings around exact rounding ties.
    for (int e : {-23, -22, -1, 1, 38}) {
        for (uint64_t center : {1ULL << 53, 45035996273704965ULL, 45035996273704975ULL}) {
            for (int d = -1; d <= 1; ++d) {
                std::string input = "-" + std::to_string(center+d) + "e" + std::to_string(e);
                bool accepted = check_parse(input.data(), input.data()+input.size());
                if (center+d <= (1ULL<<53) && e < 0 && e >= -22) assert(accepted);
            }
        }
    }
    // Exercise both grids across the permitted exponents, the buffer
    // cutoffs and the transition between fixed and scientific spelling.
    for (int f = 3; f <= 90; ++f) {
        uint64_t base = uint64_t(1075-f) << 52;
        for (int j = 0; j < 256; ++j) {
            uint64_t value = base | (random() & ((1ULL<<52)-1));
            roundtrip(value);
            roundtrip(value | (1ULL<<63));
        }
    }
    for (double d : {1e-3, 1e-4, 1.25e-4, 1e-5, 1.25e-5, 0.125, 0.99999}) {
        for (int offset = -2; offset <= 2; ++offset)
            roundtrip(std::bit_cast<uint64_t>(-d)+offset);
    }
    // Stress decimal boundaries where neighboring binary64s would require
    // more output digits. Include the last exactly representable integers.
    for (uint64_t n = 1; n <= 1000000000000000000ULL; n *= 10) {
        for (int i = -10; i <= 10; ++i) {
            for (double scale : {1., 10., 100., 1000., 10000., 100000.}) {
                double d = (double(n) + i) / scale;
                for (auto v : {d, -d, std::nextafter(d, 0.), std::nextafter(d, 1e100)}) {
                    roundtrip(std::bit_cast<uint64_t>(v));
                }
            }
        }
    }
    std::mt19937_64 extra(319);
    for (int i=0; i<1000000; ++i) {
        roundtrip(random());
        double scale = 1;
        for (int k=0; k<=i%15; ++k) scale *= 10;
        double fraction = double(extra() % (uint64_t(1) << 53)) / scale;
        roundtrip(std::bit_cast<uint64_t>(fraction));
        roundtrip(std::bit_cast<uint64_t>(double(extra())));
        std::string text = std::to_string(random() % 10000000000000000000ULL) +
                           "e" + std::to_string(int(random()%77)-38);
        check_parse(text.data(), text.data()+text.size());
        std::string decimal = text;
        decimal.insert(extra() % (decimal.find('e') + 1), 1, '.');
        check_parse(decimal.data(), decimal.data()+decimal.size());
        decimal[extra()%decimal.size()]=char(extra());
        check_parse(decimal.data(), decimal.data()+decimal.size());
        text[random()%text.size()]=char(random());
        check_parse(text.data(), text.data()+text.size());
    }
}
