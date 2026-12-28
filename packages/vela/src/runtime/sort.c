// Numeric sorts use unsigned ordering. Tiny ranges avoid scratch allocations.
void vx_sort_bytes(uint8_t *items, size_t n) {
    if (n < 2) return;
    size_t counts[256] = {0};
    for (size_t i = 0; i < n; ++i) ++counts[items[i]];
    for (size_t i = 0; i < 256; ++i) {
        if (counts[i]) memset(items, (int)i, counts[i]);
        items += counts[i];
    }
}

static void vx_sort_radix(uint64_t *items, size_t n) {
    // All eight histograms share one input pass. A constant digit can
    // be skipped because the other passes preserve equal-digit order.
    size_t bins[8][256] = {{0}};
    uint64_t diff = 0;
    for (size_t i = 0; i < n; ++i) {
        uint64_t x = items[i];
        diff |= x ^ items[0];
        for (size_t k = 0; k < 8; ++k)
            ++bins[k][(uint8_t)(x >> (8*k))];
    }
    if (!diff) return;
    uint64_t *scratch = malloc(n * sizeof(*items));
    if (!scratch) vx_oom();
    uint64_t *src = items, *dst = scratch;
    for (size_t k = 0; k < 8; ++k) {
        if (!(uint8_t)(diff >> (8*k))) continue;
        size_t *at = bins[k];
        size_t start = 0;
        for (size_t b = 0; b < 256; ++b) {
            size_t count = at[b];
            at[b] = start;
            start += count;
        }
        for (size_t i = 0; i < n; ++i) {
            uint64_t x = src[i];
            dst[at[(uint8_t)(x >> (8*k))]++] = x;
        }
        uint64_t *old = src;
        src = dst;
        dst = old;
    }
    if (src != items) memcpy(items, src, n * sizeof(*items));
    free(scratch);
}

static void vx_insert_words(uint64_t *items, size_t i, size_t n) {
    for (; i < n; ++i) {
        uint64_t item = items[i];
        size_t j = i;
        while (j && item < items[j-1]) {
            items[j] = items[j-1];
            --j;
        }
        items[j] = item;
    }
}

// One high-digit pass avoids eight full histograms for medium-sized lists.
// Use full radix sorting if the data would leave a large bucket unsorted.
static void vx_partition_words(uint64_t *items, size_t n) {
    uint64_t diff = 0, scratch[512];
    uint16_t at[256] = {0};
    for (size_t i = 1; i < n; ++i) diff |= items[i] ^ items[0];
    if (!diff) return;
    unsigned bits = 64 - __builtin_clzll(diff);
    unsigned shift = bits > 8 ? bits - 8 : 0;
    for (size_t i = 0; i < n; ++i) ++at[(uint8_t)(items[i] >> shift)];
    uint16_t start = 0;
    for (size_t b = 0; b < 256; ++b) {
        uint16_t count = at[b];
        if (count > 48 && shift) {
            vx_sort_radix(items, n);
            return;
        }
        at[b] = start;
        start += count;
    }
    for (size_t i = 0; i < n; ++i) {
        uint64_t x = items[i];
        scratch[at[(uint8_t)(x >> shift)]++] = x;
    }
    // Previously unused high bits are constant across all elements.
    // Insertion can use the entire ordered prefix as a sentinel.
    if (shift) vx_insert_words(scratch, 1, n);
    memcpy(items, scratch, n * sizeof(*items));
}

void vx_sort_words(uint64_t *items, size_t n) {
    if (n < 2) return;
    size_t i = 1;
    while (i < n && items[i - 1] <= items[i]) ++i;
    if (i == n) return;
    if (n <= 64) vx_insert_words(items, i, n);
    else if (n <= 512) vx_partition_words(items, n);
    else vx_sort_radix(items, n);
}

// Stable merge of immutable string references. There is only one owning
// copy of each slot throughout, so sorting needs no text allocations.
static void vx_merge_strings(const char **items, size_t n, const char **scratch) {
    if (n < 2) return;
    if (n <= 16) {
        for (size_t i = 1; i < n; ++i) {
            const char *item = items[i];
            size_t j = i;
            while (j && strcmp(item, items[j - 1]) < 0) {
                items[j] = items[j - 1];
                --j;
            }
            items[j] = item;
        }
        return;
    }
    const char **src = items, **dst = scratch;
    for (size_t width = 1; width < n; width *= 2) {
        for (size_t lo = 0; lo < n; lo += 2 * width) {
            size_t mid = lo + width < n ? lo + width : n;
            size_t hi = mid + width < n ? mid + width : n;
            size_t i = lo, j = mid, out = lo;
            while (i < mid && j < hi) {
                int left = strcmp(src[i], src[j]) <= 0;
                dst[out++] = left ? src[i] : src[j];
                i += left;
                j += !left;
            }
            if (i < mid) memcpy(dst + out, src + i, (mid-i)*sizeof(*items));
            if (j < hi) memcpy(dst + out, src + j, (hi-j)*sizeof(*items));
        }
        const char **old = src;
        src = dst;
        dst = old;
    }
    if (src != items) memcpy(items, src, n * sizeof(*items));
}

// A big-endian prefix compares in unsigned byte order. Zero padding places a
// shorter key before its extensions, since Vela strings cannot contain NUL.
static inline uint64_t vx_string_prefix(const char *s) {
    size_t n = vx_len(s);
    uint64_t key = 0;
    if (n >= 8) memcpy(&key, s, 8);
    else memcpy(&key, s, n);
    return __builtin_bswap64(key);
}

void vx_sort_strings(const char **items, size_t n) {
    if (n < 2) return;
    // Bound the extra storage for the prefix pass. Large inputs and long
    // common prefixes retain the ordinary stable merge.
    int bucket = n >= 64 && n <= 65536;
    const char **scratch = malloc(n * (sizeof(*items) + (bucket ? sizeof(uint64_t) : 0)));
    if (!scratch) vx_oom();
    if (bucket) {
        uint64_t *keys = (uint64_t *)(scratch + n);
        uint64_t first = vx_string_prefix(items[0]), diff = 0;
        for (size_t i = 0; i < n; ++i) {
            keys[i] = vx_string_prefix(items[i]);
            diff |= keys[i] ^ first;
        }
        if (diff) {
            // Keep the variable bits of the first differing byte. Fill any
            // remaining space with the next significant bits, skipping only
            // bits proven identical in every key. Equal bins use full strings.
            unsigned bits = 64 - __builtin_clzll(diff);
            unsigned shift = (bits - 1) & ~7u;
            unsigned spare = 8 - (bits - shift);
            uint64_t tail = diff & ((UINT64_C(1) << shift) - 1);
            unsigned rest = tail ? 64 - __builtin_clzll(tail) : 0;
            unsigned low = rest > spare ? rest - spare : 0;
            unsigned mask = (1u << spare) - 1;
            size_t at[256] = {0};
            for (size_t i = 0; i < n; ++i) {
                uint64_t key = keys[i];
                uint8_t bin = (uint8_t)(((key >> shift) << spare) | ((key >> low) & mask));
                keys[i] = bin;
                ++at[bin];
            }
            size_t start = 0;
            for (size_t b = 0; b < 256; ++b) {
                size_t count = at[b];
                at[b] = start;
                start += count;
            }
            for (size_t i = 0; i < n; ++i) scratch[at[keys[i]]++] = items[i];
            start = 0;
            for (size_t b = 0; b < 256; ++b) {
                if (at[b] > start + 1)
                    vx_merge_strings(scratch + start, at[b] - start, items + start);
                start = at[b];
            }
            memcpy(items, scratch, n * sizeof(*items));
            free(scratch);
            return;
        }
    }
    vx_merge_strings(items, n, scratch);
    free(scratch);
}
