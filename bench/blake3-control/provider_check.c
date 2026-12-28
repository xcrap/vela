/* Compile twice against the public C API and compare the raw byte streams.
 * The final byte of each input and output abuts an ASan red zone. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "blake3.h"

enum { EXTENDED = 131 };

static void record(const blake3_hasher *hasher) {
    uint8_t *digest = malloc(BLAKE3_OUT_LEN);
    uint8_t *bytes = malloc(EXTENDED);
    uint8_t *part = malloc(68);
    assert(digest && bytes && part);
    blake3_hasher_finalize(hasher, digest, BLAKE3_OUT_LEN);
    blake3_hasher_finalize(hasher, bytes, EXTENDED);
    blake3_hasher_finalize_seek(hasher, 63, part, 68);
    assert(!memcmp(digest, bytes, BLAKE3_OUT_LEN));
    assert(!memcmp(part, bytes + 63, 68));
    assert(fwrite(bytes, 1, EXTENDED, stdout) == EXTENDED);
    free(part);
    free(bytes);
    free(digest);
}

static void vector(const char *text, const char *want) {
    blake3_hasher h;
    uint8_t out[BLAKE3_OUT_LEN];
    char hex[2 * BLAKE3_OUT_LEN + 1];
    blake3_hasher_init(&h);
    blake3_hasher_update(&h, text, strlen(text));
    blake3_hasher_finalize(&h, out, sizeof out);
    for (size_t j = 0; j < sizeof out; ++j)
        snprintf(hex + 2 * j, 3, "%02x", out[j]);
    assert(strcmp(hex, want) == 0);
}

static void exercise(size_t n, size_t offset) {
    uint8_t *base = malloc(n + offset ? n + offset : 1);
    assert(base);
    uint8_t *data = base + offset;
    for (size_t i = 0; i < n; ++i) data[i] = (uint8_t)(i % 251);
    uint8_t key[BLAKE3_KEY_LEN];
    for (size_t i = 0; i < sizeof key; ++i) key[i] = (uint8_t)i;
    for (int mode = 0; mode < 3; ++mode) {
        blake3_hasher h;
        if (mode == 0) blake3_hasher_init(&h);
        if (mode == 1) blake3_hasher_init_keyed(&h, key);
        if (mode == 2) blake3_hasher_init_derive_key(&h, "Vela provider ABI consistency");
        blake3_hasher_update(&h, data, n);
        record(&h);
        uint8_t first[BLAKE3_OUT_LEN], second[BLAKE3_OUT_LEN];
        blake3_hasher_finalize(&h, first, sizeof first);
        blake3_hasher_reset(&h);
        size_t used = 0;
        const size_t pieces[] = {1, 63, 1024, 8191, 8192, 8193, 17017};
        for (size_t j = 0; used < n; ++j) {
            size_t k = pieces[j % (sizeof pieces / sizeof pieces[0])];
            if (k > n - used) k = n - used;
            uint8_t *piece = malloc(k);
            assert(piece);
            memcpy(piece, data + used, k);
            blake3_hasher_update(&h, piece, k);
            free(piece);
            used += k;
        }
        blake3_hasher_finalize(&h, second, sizeof second);
        assert(!memcmp(first, second, sizeof first));
        record(&h);
    }
    free(base);
}

int main(void) {
    assert(!strcmp(blake3_version(), "1.8.9"));
    vector("", "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262");
    vector("abc", "6437b3ac38465133ffb63b75273a8db548c558465d79db03fd359c6cd5bd9d85");
    for (size_t i = 0; i <= 129; ++i) exercise(i, 0);
    for (size_t n = 1; n <= 40; ++n) {
        const int tails[] = {-65, -64, -63, -1, 0, 1, 63, 64, 65};
        for (size_t j = 0; j < sizeof tails / sizeof tails[0]; ++j) {
            const size_t len = (size_t)((int)(n * BLAKE3_CHUNK_LEN) + tails[j]);
            exercise(len, 0);
            exercise(len, 1 + (n % 15));
        }
    }
    const size_t large[] = {65535, 65536, 65537, 131071, 131072, 131073,
                            1048577, 16777216, 16777217};
    for (size_t i = 0; i < sizeof large / sizeof large[0]; ++i) exercise(large[i], 0);
    return fflush(stdout) == 0 ? 0 : 1;
}
