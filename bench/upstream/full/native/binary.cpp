#include "decimal.hpp"
// External library bindings. No workload, size or checksum is built into a codec.
#ifdef __APPLE__
#include <CommonCrypto/CommonDigest.h>
#else
#include <openssl/sha.h>
#endif
#include <bit>
#include <charconv>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <blake3.h>
#include <zstd.h>

using word = uint64_t;
extern "C" {
void vx_ext_digest256(const uint8_t *src, size_t n, uint8_t *out, size_t cap, word sha) {
    if (cap < 32 || n > UINT32_MAX) abort();
    if (sha) {
#ifdef __APPLE__
        CC_SHA256(src, (CC_LONG)n, out);
#else
        if (!SHA256(src, n, out)) abort();
#endif
    } else {
        blake3_hasher h;
        blake3_hasher_init(&h);
        blake3_hasher_update(&h, src, n);
        blake3_hasher_finalize(&h, out, 32);
    }
}
word vx_ext_loadFrame(uint8_t *dst, size_t cap) {
    const char *path = getenv("BVR_ZSTD_FRAME");
    FILE *f = path ? fopen(path, "rb") : nullptr;
    if (!f) abort();
    size_t n = fread(dst, 1, cap, f);
    if (!feof(f) || ferror(f) || fclose(f)) abort();
    return n;
}
word vx_ext_decompress(const uint8_t *src, size_t cap, size_t n, uint8_t *dst, size_t limit) {
    if (n > cap) abort();
    size_t result = ZSTD_decompress(dst, limit, src, n);
    if (ZSTD_isError(result)) abort();
    return result;
}
word vx_ext_shortest(word bits, char *out, size_t cap) {
    return decimal::shortest(std::bit_cast<double>(bits), out, cap);
}
word vx_ext_parseFloat(const char *src, size_t cap, size_t n) {
    if (n > cap) abort();
    word bits;
    if (decimal::parse(src, src + n, bits)) return bits;
    double d;
    auto parsed = std::from_chars(src, src + n, d);
    if (parsed.ec != std::errc{} || parsed.ptr != src + n) abort();
    return std::bit_cast<word>(d);
}
}
