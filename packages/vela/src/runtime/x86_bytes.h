// Linux x86-64 byte reductions and hex codecs. They consume complete
// words with unaligned loads, leaving tails to the common runtime paths.
#ifndef VX_X86_BYTES_H
#define VX_X86_BYTES_H
#if defined(__AVX2__)
#include <immintrin.h>
#elif defined(__SSSE3__)
#include <tmmintrin.h>
#else
#include <emmintrin.h>
#endif

#if defined(__AVX512BW__)
typedef __m512i vx_byte_block;
#define VX_BYTES(op) _mm512_##op
#elif defined(__AVX2__)
typedef __m256i vx_byte_block;
#define VX_BYTES(op) _mm256_##op
#else
typedef __m128i vx_byte_block;
#define VX_BYTES(op) _mm_##op
#endif

static inline vx_byte_block vx_byte_load(const uint8_t *p) {
    vx_byte_block bytes;
    memcpy(&bytes, p, sizeof bytes);
    return bytes;
}

// Sum absolute differences against zero to widen groups of eight
// unsigned bytes directly to u64. No intermediate narrow sum can wrap.
static inline uint64_t vx_byte_sum_blocks(const uint8_t *p, size_t n) {
    vx_byte_block zero = {0}, sums = zero;
    for (; n >= sizeof sums; p += sizeof sums, n -= sizeof sums) {
        sums = VX_BYTES(add_epi64)(sums, VX_BYTES(sad_epu8)(vx_byte_load(p), zero));
    }
    uint64_t lanes[sizeof sums / 8], total = 0;
    memcpy(lanes, &sums, sizeof sums);
    for (size_t i = 0; i < sizeof sums / 8; ++i) total += lanes[i];
    return total;
}

#if defined(__SSSE3__)
static inline vx_byte_block vx_hex_table(__m128i tile) {
#if defined(__AVX512BW__)
    return _mm512_broadcast_i32x4(tile);
#elif defined(__AVX2__)
    return _mm256_broadcastsi128_si256(tile);
#else
    return tile;
#endif
}

#if defined(__AVX2__)
static inline size_t vx_hex_encode_blocks(const uint8_t *src, uint8_t *out, size_t n,
                                         const uint8_t *alphabet) {
    enum { W = sizeof(vx_byte_block) };
    __m128i tile;
    memcpy(&tile, alphabet, sizeof tile);
    vx_byte_block table = vx_hex_table(tile);
    vx_byte_block mask = VX_BYTES(set1_epi8)(15);
    size_t i = 0;
    for (; n - i >= W; i += W) {
        vx_byte_block bytes = vx_byte_load(src + i);
        // Unpack operates within 128-bit lanes. Interleave 8-byte chunks
        // from the two input halves so each store has consecutive digits.
#if defined(__AVX512BW__)
        bytes = _mm512_permutexvar_epi64(_mm512_setr_epi64(0,4,1,5,2,6,3,7), bytes);
#else
        bytes = _mm256_permute4x64_epi64(bytes, _MM_SHUFFLE(3,1,2,0));
#endif
        vx_byte_block hi = VX_BYTES(shuffle_epi8)(table, VX_BYTES(srli_epi16)(bytes, 4) & mask);
        vx_byte_block lo = VX_BYTES(shuffle_epi8)(table, bytes & mask);
        vx_byte_block first = VX_BYTES(unpacklo_epi8)(hi, lo);
        vx_byte_block second = VX_BYTES(unpackhi_epi8)(hi, lo);
        memcpy(out + 2*i, &first, W);
        memcpy(out + 2*i + W, &second, W);
    }
    return i;
}
#endif

static inline vx_byte_block vx_hex_pairs(const uint8_t *src, vx_byte_block *bad) {
    // Use the high nibble to map '0'..'9' to 0..9 and both letter
    // ranges to 10..15. Lift 0x00..0x0f above every valid digit.
    vx_byte_block offset = vx_hex_table(_mm_setr_epi8(
        16, 0, 0, -'0', 10-'A', 0, 10-'a', 0, 0, 0, 0, 0, 0, 0, 0, 0));
    vx_byte_block c = vx_byte_load(src);
    vx_byte_block high = VX_BYTES(srli_epi16)(c, 4) & VX_BYTES(set1_epi8)(15);
    vx_byte_block digit = VX_BYTES(add_epi8)(c, VX_BYTES(shuffle_epi8)(offset, high));
    // For low nibble 0 only '0' is valid. 1..6 admit letters, 7..9
    // allow digits only. A..F and high-bit bytes have no zero result.
    vx_byte_block limit = vx_hex_table(_mm_setr_epi8(
        0, 15, 15, 15, 15, 15, 15, 9, 9, 9, 0, 0, 0, 0, 0, 0));
    *bad |= VX_BYTES(subs_epu8)(digit, VX_BYTES(shuffle_epi8)(limit, c));
    // Little-endian weights [16,1] combine adjacent nibbles.
    return VX_BYTES(maddubs_epi16)(digit, VX_BYTES(set1_epi16)(0x0110));
}

static inline int vx_hex_blocks(const uint8_t *src, uint8_t *out, size_t n) {
    enum { W = sizeof(vx_byte_block) };
    vx_byte_block bad = {0};
    for (size_t i = 0; n - i >= W; i += W) {
        vx_byte_block a = vx_hex_pairs(src + 2*i, &bad);
        vx_byte_block b = vx_hex_pairs(src + 2*i + W, &bad);
        vx_byte_block bytes = VX_BYTES(packus_epi16)(a, b);
        // Packing interleaves 8-byte pieces within 128-bit lanes.
#if defined(__AVX512BW__)
        bytes = _mm512_permutexvar_epi64(_mm512_setr_epi64(0,2,4,6,1,3,5,7), bytes);
#elif defined(__AVX2__)
        bytes = _mm256_permute4x64_epi64(bytes, _MM_SHUFFLE(3,1,2,0));
#endif
        memcpy(out + i, &bytes, W);
    }
#if defined(__AVX512BW__)
    return _mm512_test_epi64_mask(bad, bad) != 0;
#elif defined(__AVX2__)
    return !_mm256_testz_si256(bad, bad);
#else
    return _mm_movemask_epi8(_mm_cmpeq_epi8(bad, _mm_setzero_si128())) != 0xffff;
#endif
}
#endif
#undef VX_BYTES
#endif
