// Scalar oracles for the hosted hex, decimal and read-only byte operations.
#define _GNU_SOURCE
#include "../src/vela.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "../src/runtime/utf8.c"
#include "../src/runtime/scan.c"
#define vx_oom abort
#define vx_alloc malloc
#include "../src/runtime/hex.c"

static int digit(uint8_t c) {
    if ('0' <= c && c <= '9') return c - '0';
    if ('A' <= c && c <= 'F') return c - 'A' + 10;
    if ('a' <= c && c <= 'f') return c - 'a' + 10;
    return -1;
}

static void valid(uint8_t *p, size_t n) {
    for (size_t j = 0; j < n; ++j) p[j] = "0123456789aBcDeFABCDEFabcdef"[(j * 17 + j/3) % 28];
}

static int reference(const uint8_t *src, uint8_t *out, size_t n) {
    for (size_t j = 0; j < n; ++j) {
        int a = digit(src[2*j]), b = digit(src[2*j+1]);
        if (a < 0 || b < 0) {
            memset(out, 0, n);
            return 0;
        }
        out[j] = (uint8_t)(16*a + b);
    }
    return 1;
}

// Every byte value in every position across two full 64-byte outputs
// and a tail. This includes ASCII punctuation and high-bit bytes.
static void exhaustive(void) {
    enum { N = 151 };
    struct { uint64_t refs, len; uint8_t src[2*N]; } s = {0, 2*N};
    uint8_t expected[N], got[N + 64];
    valid(s.src, 2*N);
    for (size_t i = 0; i < 2*N; ++i) {
        uint8_t saved = s.src[i];
        for (int c = 0; c <= 255; ++c) {
            s.src[i] = c;
            memset(got, 0xa5, sizeof got);
            size_t start = 1 + c % 62;
            int ok = reference(s.src, expected, N);
            assert(vx_hex_decode((const char *)s.src, got + start, N) == (unsigned)ok);
            assert(!memcmp(expected, got + start, N));
            assert(got[start-1] == 0xa5 && got[start+N] == 0xa5);
        }
        s.src[i] = saved;
    }
}

// Match the existing 16-byte block read-before-write order for an
// overlapping native call, including stores that cover future input.
static void alias(void) {
    enum { N = 145 };
    // A destination before the source may overwrite its length header.
    // The decoder must finish reading the length before storing bytes.
    for (size_t gap = 1; gap < N; ++gap) {
        uint64_t storage[64];
        uint8_t *p = (uint8_t *)(storage + 20);
        size_t bytes = 2*N;
        memcpy(p-8, &bytes, 8);
        valid(p, bytes);
        uint8_t check[N];
        assert(reference(p, check, N));
        assert(vx_hex_decode((const char *)p, p-gap, N));
        assert(!memcmp(p-gap, check, N));
    }
    struct { uint64_t refs, len; uint8_t src[3*N]; } s = {0, 2*N};
    for (size_t shift = 0; shift <= 2*N; ++shift) {
        uint8_t expected[3*N];
        memset(s.src, 0x5a, sizeof s.src);
        for (size_t j = 0; j < N; ++j) {
            s.src[2*j] = '4';
            s.src[2*j+1] = '1' + (j % 6);
        }
        memcpy(expected, s.src, sizeof expected);
        int ok = 1;
        for (size_t j = 0; j < N;) {
            size_t width = N - j >= 16 ? 16 : 1;
            uint8_t decoded[16];
            if (!reference(expected + 2*j, decoded, width)) {
                memset(expected + shift, 0, N);
                ok = 0;
                break;
            }
            memcpy(expected + shift + j, decoded, width);
            j += width;
        }
        assert(vx_hex_decode((const char *)s.src, s.src + shift, N) == (unsigned)ok);
        assert(!memcmp(expected, s.src, sizeof expected));
    }
}

static void guard(uint8_t *end, uint8_t *limit) {
    for (size_t n = 0; n <= 511; ++n) {
        // The text length word is naturally aligned by the string ABI.
        size_t bytes = 2*n;
        uint8_t *p = end - ((bytes + 7) & ~(size_t)7);
        uint8_t *out = limit - n;
        uint8_t expected[511];
        valid(p, bytes);
        memcpy(p-8, &bytes, 8);
        memset(out-1, 0xa5, n+1);
        assert(!vx_hex_decode((const char *)p, out, n + 1));
        assert(!vx_hex_decode((const char *)p, out, SIZE_MAX));
        size_t odd = bytes + 1;
        memcpy(p-8, &odd, 8);
        assert(!vx_hex_decode((const char *)p, out, n));
        for (size_t i = 0; i <= n; ++i) assert((out-1)[i] == 0xa5);
        memcpy(p-8, &bytes, 8);
        assert(reference(p, expected, n));
        assert(vx_hex_decode((const char *)p, out, n));
        assert(out[-1] == 0xa5 && !memcmp(out, expected, n));
        assert(vx_hex_decode((const char *)p, p, n));
        assert(!memcmp(p, expected, n));
        if (n) {
            valid(p, bytes);
            p[bytes-1] = 'g';
            assert(!vx_hex_decode((const char *)p, out, n));
            assert(out[-1] == 0xa5);
            for (size_t j = 0; j < n; ++j) assert(out[j] == 0);
        }
    }
}

static void encode(uint8_t *end) {
    const char digits[] = "0123456789abcdef";
    for (size_t n = 0; n <= 511; ++n) {
        uint8_t *p = end - n;
        for (size_t j = 0; j < n; ++j) p[j] = (uint8_t)(j*131 + n);
        const char *s = vx_hex_encode(p, n);
        for (size_t j = 0; j < n; ++j) {
            assert(s[2*j] == digits[p[j] >> 4]);
            assert(s[2*j+1] == digits[p[j] & 15]);
        }
        free((void *)s);
    }
}

static void decimals(uint8_t *end) {
    assert(!vx_scan_unsigned(NULL, 0, 0, 0).ok);
    // Each span ends at a guard page or is surrounded by invalid bytes.
    // Probe every byte in each digit position and every group boundary.
    for (size_t n = 1; n <= 19; ++n) {
        for (unsigned padding = 0; padding <= 32; padding += 32) {
            uint8_t *p = end - padding - n;
            memset(p - 1, 0xff, 1 + n + padding);
            for (size_t i = 0; i < n; ++i) p[i] = '0' + (i*7 + n) % 10;
            for (size_t pos = 0; pos < n; ++pos) {
                uint8_t old = p[pos];
                for (int c = 0; c <= 255; ++c) {
                    p[pos] = c;
                    int valid = '0' <= c && c <= '9';
                    uint64_t expected = 0;
                    if (valid) for (size_t j = 0; j < n; ++j)
                        expected = 10*expected + (p[j] - '0');
                    vx_unsigned got = vx_scan_unsigned(p - 1, 1 + n + padding, 1, 1 + n);
                    assert(got.ok == (unsigned)valid && got.value == expected);
                }
                p[pos] = old;
            }
        }
    }
    memcpy(end - 21, "018446744073709551615", 21);
    vx_unsigned max = vx_scan_unsigned(end - 21, 21, 0, 21);
    assert(max.ok && max.value == UINT64_MAX);
    end[-1] = '6';
    assert(!vx_scan_unsigned(end - 21, 21, 1, 21).ok);
    assert(!vx_scan_unsigned(end - 21, 21, 0, 22).ok);
}

static void sums(uint8_t *end) {
    assert(vx_sum_bytes(NULL, 0, 19) == 19);
    for (size_t n = 0; n <= 16641; n += n < 257 ? 1 : 61) {
        uint8_t *p = end - n;
        for (int k = 0; k < 2; ++k) {
            uint64_t want = UINT64_MAX - n;
            for (size_t i = 0; i < n; ++i) {
                p[i] = k ? 255 : (uint8_t)(i*127 + n);
                want += p[i];
            }
            assert(vx_sum_bytes(p, n, UINT64_MAX - n) == want);
        }
    }
}

int main(void) {
    size_t page = sysconf(_SC_PAGESIZE);
    size_t span = (16641 / page + 2) * page;
    uint8_t *buf = mmap(NULL, 2*span, PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0);
    assert(buf != MAP_FAILED);
    uint8_t *end = buf + span - page;
    assert(!mprotect(end, page, PROT_NONE));
    assert(!mprotect(end + span, page, PROT_NONE));
    exhaustive();
    alias();
    guard(end, end + span);
    encode(end);
    decimals(end);
    sums(end);
    assert(!munmap(buf, 2*span));
}
