#include <stddef.h>
// Three native words shared with lower/vectors.rs and arm/vectors.rs.
// The stack owns this header. Only data can change address during a borrow.
typedef struct {
    void *data;
    size_t length, capacity;
} vx_vector;
_Static_assert(sizeof(vx_vector) == 24, "Vela vector header requires three 64-bit words");

#include "vector_pool.c"

void vx_vector_reserve(vx_vector *v, size_t stride, size_t additional) {
    if (additional <= v->capacity - v->length) return;
    size_t limit = PTRDIFF_MAX / stride;
    if (additional > limit - v->length) {
        fputs("runtime error: vector is too large\n", stderr);
        exit(70);
    }
    size_t needed = v->length + additional;
    size_t capacity = v->capacity ? v->capacity : needed == 1 ? 8 : needed;
    if (capacity < needed) {
        size_t doubled = capacity > limit / 2 ? limit : capacity * 2;
        capacity = needed > doubled ? needed : doubled;
    }
    void *data = v->data ? realloc(v->data, capacity * stride) : vx_vector_alloc(capacity * stride);
    if (!data) vx_oom();
    v->data = data;
    v->capacity = capacity;
}

// A counted, side-effect-free sequence can grow once and fill contiguous
// storage. An incoming mask for a byte vector is statically proven <= 255.
void vx_vector_append_range(vx_vector *v, size_t stride, uint64_t start, uint64_t stop, uint64_t mask) {
    if (start >= stop) return;
    size_t count = stop - start;
    vx_vector_reserve(v, stride, count);
    if (stride == 1) {
        uint8_t *dst = (uint8_t *)v->data + v->length;
        // A byte mask ignores the high bits. Generate sixteen lanes of
        // indices modulo 256 per register instead of narrowing 64-bit lanes.
        const uint8x16_t offsets = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15};
        uint8x16_t seq = vaddq_u8(offsets, vdupq_n_u8((uint8_t)start));
        uint8x16_t bits = vdupq_n_u8((uint8_t)mask);
        size_t i = 0;
        for (; i + 16 <= count; i += 16) {
            vst1q_u8(dst + i, vandq_u8(seq, bits));
            seq = vaddq_u8(seq, vdupq_n_u8(16));
        }
        for (; i < count; ++i) dst[i] = (uint8_t)((start + i) & mask);
    } else {
        uint64_t *dst = (uint64_t *)v->data + v->length;
        if (mask == UINT64_MAX) {
            for (size_t i = 0; i < count; ++i) dst[i] = start + i;
        } else {
            for (size_t i = 0; i < count; ++i) dst[i] = (start + i) & mask;
        }
    }
    v->length += count;
}

uint64_t vx_vector_drain_sum(vx_vector *v, size_t stride, uint64_t start, uint64_t stop, uint64_t sum) {
    if (start >= stop) return sum;
    size_t count = stop - start;
    if (count > v->length) {
        fputs("runtime error: pop from empty vector\n", stderr);
        exit(70);
    }
    v->length -= count;
    if (stride == 1) {
        const uint8_t *src = (const uint8_t *)v->data + v->length;
        for (size_t i = 0; i < count; ++i) sum += src[i];
    } else {
        const uint64_t *src = (const uint64_t *)v->data + v->length;
        for (size_t i = 0; i < count; ++i) sum += src[i];
    }
    return sum;
}

// A fixed row count makes every header address stable for the table lifetime.
// External access is through scoped vector borrows. No payload is shared.
typedef struct {
    size_t count;
    vx_vector row[];
} vx_rows;
_Static_assert(offsetof(vx_rows, row) == 8, "expected one word before rows");

vx_rows *vx_rows_new(size_t count) {
    if (count > (PTRDIFF_MAX - sizeof(vx_rows)) / sizeof(vx_vector)) vx_oom();
    vx_rows *rows = calloc(1, sizeof(vx_rows) + count * sizeof(vx_vector));
    if (!rows) vx_oom();
    ++vx_cache.owners;
    rows->count = count;
    return rows;
}

void vx_rows_swap(vx_vector *row, vx_vector *other) {
    vx_vector old = *row;
    *row = *other;
    *other = old;
}

void vx_rows_free(vx_rows *rows) {
    for (size_t i = 0; i < rows->count; ++i) free(rows->row[i].data);
    free(rows);
    vx_vector_cache_leave();
}

// Only used after lowering proves that the following loop cannot fail,
// inspect the vector or exit before it has initialized the entire suffix.
void *vx_vector_extend(vx_vector *v, size_t stride, size_t count) {
    vx_vector_reserve(v, stride, count);
    uint8_t *suffix = (uint8_t *)v->data + v->length * stride;
    v->length += count;
    return suffix;
}

#include "vector_fill.c"

// Fill only within existing capacity. At a growth boundary, request exactly
// one additional literal as a scalar push would, preserving allocation limits.
// The source is nonempty static text. The caller guarantees first < stop.
uint64_t vx_vector_repeat(vx_vector *v, const char *s, uint64_t first,
                          uint64_t stop, size_t limit) {
    size_t width = vx_len(s), count = stop - first;
    if (limit > v->length) {
        size_t delta = limit - v->length;
        if (delta % width == 0 && delta / width < count) count = delta / width;
    }
    uint64_t last = first + count - 1;
    while (count) {
        vx_vector_reserve(v, 1, width);
        size_t batch = (v->capacity - v->length) / width;
        if (batch > count) batch = count;
        size_t bytes = batch * width;
        char *dst = (char *)v->data + v->length;
        if (width == 1) {
            memset(dst, *s, bytes);
        } else if (width == 8) {
            uint64_t word;
            memcpy(&word, s, sizeof word);
            uint64x2_t pair = vdupq_n_u64(word);
            size_t i = 0;
            for (; i + 8 <= batch; i += 8) {
                for (size_t j = 0; j < 8; j += 2)
                    memcpy(dst + 8*(i + j), &pair, sizeof pair);
            }
            for (; i < batch; ++i)
                memcpy(dst + 8*i, &word, sizeof word);
        } else {
            memcpy(dst, s, width);
            for (size_t done = width; done < bytes; ) {
                size_t size = bytes - done < done ? bytes - done : done;
                memcpy(dst + done, dst, size);
                done += size;
            }
        }
        v->length += bytes;
        count -= batch;
    }
    return last;
}
