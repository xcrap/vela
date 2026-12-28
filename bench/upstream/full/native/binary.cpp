// External library bindings. No workload, size or checksum is built into a codec.
#include <CommonCrypto/CommonDigest.h>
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
        CC_SHA256(src, (CC_LONG)n, out);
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
word vx_ext_littleWord(const uint8_t *src, size_t n, size_t i) {
    if (i > n || n - i < 8) abort();
    word result;
    memcpy(&result, src + i, 8);
    return result;
}
word vx_ext_shortest(word bits, char *out, size_t cap) {
    auto formatted = std::to_chars(out, out + cap, std::bit_cast<double>(bits));
    if (formatted.ec != std::errc{}) abort();
    return formatted.ptr - out;
}
word vx_ext_parseFloat(const char *src, size_t cap, size_t n) {
    if (n > cap) abort();
    double d;
    auto parsed = std::from_chars(src, src + n, d);
    if (parsed.ec != std::errc{} || parsed.ptr != src + n) abort();
    return std::bit_cast<word>(d);
}
}
