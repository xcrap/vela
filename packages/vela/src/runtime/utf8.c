// Vectorized UTF-8 validation using the lookup method of Keiser and
// Lemire, "Validating UTF-8 In Less Than One Instruction Per Byte".
#ifndef VX_STANDALONE_ADAPTER
#include "simd.h"
#endif

// Three four-bit table lookups classify every adjacent byte pair. A set
// bit survives only if all three nibbles satisfy the corresponding rule.
// Consecutive continuation bytes (PAIR) must be covered by an earlier lead.
typedef struct {
    uint8_t high[16], low[16], next[16];
} vx_utf8_tables;

static inline const vx_utf8_tables *vx_utf8_lookup(void) {
    enum { EXTRA=1, SHORT=2, C0_C1=4, E0=8, F0=16, ED=32, F4=64, PAIR=128 };
    enum { ANY=EXTRA|SHORT|PAIR, BIG=ANY|F0|F4, CONT=EXTRA|PAIR|C0_C1 };
    static const vx_utf8_tables tables = {
        .high = {
            EXTRA, EXTRA, EXTRA, EXTRA, EXTRA, EXTRA, EXTRA, EXTRA,
            PAIR, PAIR, PAIR, PAIR, SHORT|C0_C1, SHORT, SHORT|E0|ED, SHORT|F0|F4
        },
        // A lead F5..FF fails for *every* continuation: combine the F0
        // restriction on 80..8F with the F4 restriction on 90..BF.
        .low = {
            ANY|C0_C1|E0|F0, ANY|C0_C1, ANY, ANY, ANY|F4, BIG, BIG, BIG,
            BIG, BIG, BIG, BIG, BIG, BIG|ED, BIG, BIG
        },
        .next = {
            SHORT, SHORT, SHORT, SHORT, SHORT, SHORT, SHORT, SHORT,
            CONT|E0|F0, CONT|E0|F4, CONT|ED|F4, CONT|ED|F4, SHORT, SHORT, SHORT, SHORT
        },
    };
    return &tables;
}

#if defined(VX_PORTABLE) || (defined(__linux__) && defined(__x86_64__) && (defined(__AVX2__) || defined(VX_STANDALONE_ADAPTER)))
// Small inputs need no vector setup or copying. Restrict the first
// continuation to exclude overlong forms, surrogates and values > U+10FFFF.
static inline int vx_utf8_short(const uint8_t *p, size_t n, int reject_nul) {
    while (n) {
        uint8_t lead = *p++;
        --n;
        if (lead < 128) {
            if (reject_nul && !lead) return 0;
            continue;
        }
        if (lead < 0xc2 || lead > 0xf4) return 0;
        size_t rest = 1 + (lead >= 0xe0) + (lead >= 0xf0);
        if (n < rest) return 0;
        if ((lead == 0xe0 && *p < 0xa0) || (lead == 0xed && *p >= 0xa0) ||
            (lead == 0xf0 && *p < 0x90) || (lead == 0xf4 && *p >= 0x90)) return 0;
        n -= rest;
        while (rest--) if ((*p++ & 0xc0) != 0x80) return 0;
    }
    return 1;
}

#if defined(__AVX2__) && !defined(VX_PORTABLE)
#include "x86_utf8.c"
#else
// The standalone C bridge needs only checked text at the ABI boundary.
// Use the scalar validator on machines without AVX2 or the NEON headers.
#define vx_validate_utf8 vx_utf8_short
#endif
#else
static inline uint8x16_t vx_utf8_rules(uint8x16_t first, uint8x16_t second,
                                        uint8x16_t third, uint8x16_t c) {
    const vx_utf8_tables *t = vx_utf8_lookup();
    uint8x16_t high = vld1q_u8(t->high), low = vld1q_u8(t->low), next = vld1q_u8(t->next);
    uint8x16_t lead = vandq_u8(vqtbl1q_u8(high, vshrq_n_u8(first, 4)),
                               vqtbl1q_u8(low, vandq_u8(first, vdupq_n_u8(15))));
    uint8x16_t flags = vandq_u8(lead, vqtbl1q_u8(next, vshrq_n_u8(c, 4)));
    // Saturation keeps bit 7 set exactly for prior bytes >= E0 and F0.
    uint8x16_t covered = vorrq_u8(vqsubq_u8(second, vdupq_n_u8(0x60)),
                                   vqsubq_u8(third, vdupq_n_u8(0x70)));
#if defined(__ARM_FEATURE_SHA3)
    return vbcaxq_u8(flags, covered, vdupq_n_u8(127));
#else
    return veorq_u8(flags, vandq_u8(covered, vdupq_n_u8(128)));
#endif
}

static inline uint8x16_t vx_utf8_chunk(uint8x16_t prev, uint8x16_t c) {
    return vx_utf8_rules(vextq_u8(prev, c, 15), vextq_u8(prev, c, 14),
                         vextq_u8(prev, c, 13), c);
}

// Only used in the interior, at least 16 bytes from the start. Loading
// overlapping windows frees vector shuffle capacity on dense UTF-8.
static inline uint8x16_t vx_utf8_interior(const uint8_t *p) {
    return vx_utf8_rules(vld1q_u8(p - 1), vld1q_u8(p - 2), vld1q_u8(p - 3), vld1q_u8(p));
}

static inline uint8x16_t vx_utf8_block(const uint8_t *p) {
    uint8x16_t lo = vorrq_u8(vx_utf8_interior(p), vx_utf8_interior(p + 16));
    uint8x16_t hi = vorrq_u8(vx_utf8_interior(p + 32), vx_utf8_interior(p + 48));
    return vorrq_u8(lo, hi);
}

static inline uint8x16_t vx_utf8_any(const uint8_t *p) {
    return vorrq_u8(vorrq_u8(vld1q_u8(p), vld1q_u8(p + 16)),
                    vorrq_u8(vld1q_u8(p + 32), vld1q_u8(p + 48)));
}

#include "utf8_pack.c"

static inline __attribute__((always_inline))
int vx_validate_utf8(const uint8_t *p, size_t length, int reject_nul) {
    if (!length) return 1;
    const uint8x16_t space = vdupq_n_u8(' ');
    uint8x16_t prev = space;
    if (length >= 16) {
        prev = vld1q_u8(p);
        if (vmaxvq_u8(vx_utf8_chunk(space, prev)) || (reject_nul && !vminvq_u8(prev))) return 0;
        p += 16;
        length -= 16;
    }
    // A skip to ASCII is unsafe if the preceding vector ends with an
    // incomplete sequence. Only its last three lanes can require more bytes.
    const uint8x16_t end_limit = {
        255,255,255,255,255,255,255,255,255,255,255,255,255,0xef,0xdf,0xbf
    };
    uint8x16_t bad = vdupq_n_u8(0);
    uint8x16_t pending = vcgtq_u8(prev, end_limit);
    while (length >= 64) {
        uint8x16_t a = vld1q_u8(p), b = vld1q_u8(p + 16);
        uint8x16_t c = vld1q_u8(p + 32), d = vld1q_u8(p + 48);
        if (reject_nul && !vminvq_u8(vminq_u8(vminq_u8(a, b), vminq_u8(c, d)))) return 0;
        if (vmaxvq_u8(vx_utf8_any(p)) < 128) {
            // pending can stay set across an ASCII run. Once observed,
            // a missing continuation is an error for the whole input.
            bad = vorrq_u8(bad, pending);
        } else {
            // On regular text, many columns contain only ASCII. Try a
            // packed scan before the general mixed-text loop. Keep the
            // actual trailing bytes, including incomplete sequences.
            if (length >= VX_UTF8_BATCH && vmaxvq_u8(vx_utf8_any(p + 64)) >= 128) {
                int ok = vx_utf8_packed(p, prev, reject_nul);
                if (ok < 0) return 0;
                if (ok) {
                    p += VX_UTF8_BATCH;
                    length -= VX_UTF8_BATCH;
                    prev = vld1q_u8(p - 16);
                    pending = vcgtq_u8(prev, end_limit);
                    continue;
                }
            }
            uint8x16_t err = vx_utf8_block(p);
            // Repeated non-ASCII blocks justify amortizing the classification
            // and horizontal reduction. Return to the ordinary path within 4 KiB.
            enum { BATCH = 4096 };
            if (length >= BATCH && vmaxvq_u8(vx_utf8_any(p + 64)) >= 128) {
                // The first 64 bytes were checked above. A single reduction
                // detects any NUL in the rest of the batch.
                uint8x16_t minimum = vdupq_n_u8(255);
                for (size_t j = 64; j < BATCH; j += 64) {
                    const uint8_t *q = p + j;
                    if (reject_nul) {
                        uint8x16_t x = vminq_u8(vld1q_u8(q), vld1q_u8(q + 16));
                        uint8x16_t y = vminq_u8(vld1q_u8(q + 32), vld1q_u8(q + 48));
                        minimum = vminq_u8(minimum, vminq_u8(x, y));
                    }
                    err = vorrq_u8(err, vx_utf8_block(q));
                }
                if (reject_nul && !vminvq_u8(minimum)) return 0;
                p += BATCH - 64;
                length -= BATCH - 64;
                d = vld1q_u8(p + 48);
            }
            if (vmaxvq_u8(err)) return 0;
            pending = vcgtq_u8(d, end_limit);
        }
        prev = d;
        p += 64;
        length -= 64;
    }
    if (vmaxvq_u8(bad)) return 0;
    while (length >= 16) {
        uint8x16_t c = vld1q_u8(p);
        if (vmaxvq_u8(vx_utf8_chunk(prev, c)) || (reject_nul && !vminvq_u8(c))) return 0;
        prev = c;
        p += 16;
        length -= 16;
    }
    // Padding with ASCII exposes truncated sequences even at a block boundary.
    uint8_t tail[16];
    memset(tail, ' ', sizeof tail);
    memcpy(tail, p, length);
    uint8x16_t last = vld1q_u8(tail);
    return !vmaxvq_u8(vx_utf8_chunk(prev, last)) && (!reject_nul || vminvq_u8(last));
}
#endif
