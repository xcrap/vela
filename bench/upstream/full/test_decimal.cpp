// Differential checks for the native float conversion adapter.
#include "native/decimal.hpp"
#include <cassert>
#include <limits>
#include <random>
#include <string>

static void check_parse(const char *begin, const char *end) {
    double reference;
    auto read = std::from_chars(begin, end, reference);
    uint64_t bits;
    if (decimal::parse(begin, end, bits)) {
        assert(read.ec == std::errc{} && read.ptr == end);
        assert(bits == std::bit_cast<uint64_t>(reference));
    }
}

static void roundtrip(uint64_t bits) {
    double value = std::bit_cast<double>(bits);
    if (!std::isfinite(value)) return;
    char buffer[65];
    buffer[64] = '#';
    size_t n = decimal::shortest(value, buffer, 64);
    assert(n > 0 && n <= 64 && buffer[64] == '#');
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
    for (int i=0; i<1000000; ++i) {
        roundtrip(random());
        std::string text = std::to_string(random() % 10000000000000000000ULL) +
                           "e" + std::to_string(int(random()%77)-38);
        check_parse(text.data(), text.data()+text.size());
        text[random()%text.size()]=char(random());
        check_parse(text.data(), text.data()+text.size());
    }
}
