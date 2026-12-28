// A string vector owns one reference per live slot. Copies share the
// immutable contents, never the growable table of pointers.
void vx_strings_clear(vx_vector *v) {
    const char **items = v->data;
    for (size_t i = 0; i < v->length; ++i) vx_release(items[i]);
    v->length = 0;
}

void vx_strings_free(vx_vector *v) {
    vx_strings_clear(v);
    free(v->data);
}

void vx_strings_clone(vx_vector *dst, const vx_vector *src) {
    vx_vector_reserve(dst, sizeof(char *), src->length);
    const char **slots = dst->data, **items = src->data;
    for (size_t i = 0; i < src->length; ++i) {
        slots[i] = items[i];
        vx_retain(slots[i]);
    }
    dst->length = src->length;
}

uint64_t vx_text_less(const char *a, const char *b) {
    return strcmp(a, b) < 0;
}

void vx_append_bytes(vx_vector *v, const char *s) {
    size_t n = vx_len(s);
    if (!n) return;
    vx_vector_reserve(v, 1, n);
    memcpy((char *)v->data + v->length, s, n);
    v->length += n;
}

// Copy small slices directly, without calling memcpy for each field.
static inline char *vx_copy_part(char *dst, const char *s, size_t n) {
    if (n >= 8) memcpy(dst, s, n);
    else if (n >= 4) {
        memcpy(dst, s, 4);
        memcpy(dst + n - 4, s + n - 4, 4);
    } else if (n) {
        dst[0] = s[0];
        dst[n >> 1] = s[n >> 1];
        dst[n - 1] = s[n - 1];
    }
    return dst + n;
}

// Short, nonescaping joins may use a compiler-owned scratch slot. Every
// path returns an ordinary string: the caller still releases a long join
// or a retained singleton, while a zero-count stack value needs no cleanup.
const char *vx_strings_join_into(const vx_vector *v, const char *sep, uint64_t *slot, size_t limit) {
    const char **items = v->data;
    if (!v->length) return VX_EMPTY;
    if (v->length == 1) {
        vx_retain(items[0]);
        return items[0];
    }
    size_t n = 0, sep_len = vx_len(sep);
    if (__builtin_mul_overflow(v->length - 1, sep_len, &n)) vx_oom();
    for (size_t i = 0; i < v->length; ++i)
        if (__builtin_add_overflow(n, vx_len(items[i]), &n)) vx_oom();
    char *result;
    if (slot && n <= limit) {
        slot[0] = 0;
        slot[1] = n;
        result = (char *)(slot + 2);
        result[n] = 0;
    } else result = vx_alloc(n);
    char *next = vx_copy_part(result, items[0], vx_len(items[0]));
    for (size_t i = 1; i < v->length; ++i) {
        next = vx_copy_part(next, sep, sep_len);
        next = vx_copy_part(next, items[i], vx_len(items[i]));
    }
    return result;
}

const char *vx_strings_join(const vx_vector *v, const char *sep) {
    return vx_strings_join_into(v, sep, NULL, 0);
}

// Each operand is an immutable, live string. Nulls only pad unused argument
// registers. Combining a chain allocates exactly once for the concatenation.
const char *vx_concat_many(const char *a, const char *b, const char *c, const char *d,
                           const char *e, const char *f, const char *g, const char *h) {
    const char *parts[] = {a, b, c, d, e, f, g, h};
    size_t total = 0, count = 0;
    while (count < 8 && parts[count]) {
        if (__builtin_add_overflow(total, vx_len(parts[count]), &total)) vx_oom();
        ++count;
    }
    char *result = vx_alloc(total), *next = result;
    for (size_t i = 0; i < count; ++i)
        next = vx_copy_part(next, parts[i], vx_len(parts[i]));
    return result;
}
