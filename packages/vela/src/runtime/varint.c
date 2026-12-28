#include <arm_neon.h>
#include <stdint.h>
#include <string.h>

// Base-128 unsigned integers. An invalid read cannot advance the cursor.
typedef struct { uint64_t value, end; } vx_varint;
#define VX_MARKS UINT64_C(0x8080808080808080)

vx_varint vx_varint_read(const uint8_t *bytes, size_t n, size_t at, size_t stop) {
    if (stop > n || at >= stop) return (vx_varint){0, 0};
    // On little-endian ARM64 the first clear continuation bit marks
    // the end. Discard all later bytes, then close the gaps in three
    // stages by merging adjacent groups of 7, 14 and 28 payload bits.
    if (stop - at >= 8) {
        uint64_t word;
        memcpy(&word, bytes + at, 8);
        uint64_t ends = ~word & VX_MARKS;
        if (ends) {
            uint64_t x = word & (ends ^ (ends - 1));
            x = (x & 0x007f007f007f007f) | ((x >> 1) & 0x3f803f803f803f80);
            x = (x & 0x00003fff00003fff) | ((x >> 2) & 0x0fffc0000fffc000);
            x = (x & 0x0fffffff) | ((x >> 4) & 0x00fffffff0000000);
            return (vx_varint){x, at + 1 + (__builtin_ctzll(ends) >> 3)};
        }
    }
    // Short tails and nine- or ten-byte values take the scalar path.
    // The tenth byte can hold only the top bit and must terminate.
    uint64_t x = 0;
    for (size_t i = at, shift = 0; i < stop; ++i, shift += 7) {
        uint64_t b = bytes[i];
        if (shift == 63 && b > 1) return (vx_varint){0, 0};
        x |= (b & 127) << shift;
        if (b < 128) return (vx_varint){x, i + 1};
    }
    return (vx_varint){0, 0};
}

uint64_t vx_varint_write(uint8_t *bytes, size_t n, size_t at, uint64_t x) {
    // ceil(bit_length / 7), with one byte for zero. Check the full
    // extent before writing. A failed write never modifies the buffer.
    unsigned size = (70u - __builtin_clzll(x | 1)) / 7;
    if (at > n || size > n - at) return 0;
    if (size <= 8 && n - at >= 8) {
        // Reverse the reader's three merges. Only set continuation
        // bits before the last byte, preserving the rest of the buffer.
        uint64_t p = (x & 0x0fffffff) | ((x & 0x00fffffff0000000) << 4);
        p = (p & 0x00003fff00003fff) | ((p & 0x0fffc0000fffc000) << 2);
        p = (p & 0x007f007f007f007f) | ((p & 0x3f803f803f803f80) << 1);
        uint64_t mask = UINT64_MAX >> (64 - 8*size);
        p |= (mask >> 8) & VX_MARKS;
        uint64_t old;
        memcpy(&old, bytes + at, 8);
        p |= old & ~mask;
        memcpy(bytes + at, &p, 8);
        return at + size;
    }
    while (x >= 128) {
        bytes[at++] = (uint8_t)x | 128;
        x >>= 7;
    }
    bytes[at] = x;
    return at + 1;
}
#undef VX_MARKS

uint64_t vx_byte_copy(uint8_t *dst, size_t dn, size_t to, const uint8_t *src, size_t sn, size_t from, size_t count) {
    if (to > dn || count > dn - to || from > sn || count > sn - from) return 0;
    if (!count) return 1;
    // A masked copy is useful for short, variable-length fields. Both
    // buffers must have a complete vector available. Keep other lanes.
    if (count <= 16 && dn - to >= 16 && sn - from >= 16) {
        const uint8x16_t pos = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15};
        uint8x16_t mask = vcltq_u8(pos, vdupq_n_u8(count));
        vst1q_u8(dst+to, vbslq_u8(mask, vld1q_u8(src+from), vld1q_u8(dst+to)));
        return 1;
    }
    memmove(dst + to, src + from, count);
    return 1;
}
