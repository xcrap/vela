// Append-only dense entries preserve insertion order. The sparse index maps
// hash slots to one-based positions, so growth never changes an interned ID.
typedef struct {
    const char *key;
    uint64_t hash, value;
} vx_entry;
typedef struct {
    size_t count, capacity;
    vx_entry *entries;
    size_t *slots;
} vx_map;

static inline size_t vx_map_size(size_t hint, size_t width) {
    size_t size = 16;
    while (hint > size - size/4) {
        if (size > PTRDIFF_MAX / width / 2) vx_oom();
        size *= 2;
    }
    return size;
}

static void vx_dict_resize(vx_map *m, size_t n) {
    if (n > PTRDIFF_MAX / sizeof(vx_entry)) vx_oom();
    vx_entry *entries = realloc(m->entries, (n - n/4) * sizeof(vx_entry));
    if (!entries) vx_oom();
    free(m->slots);
    size_t *slots = calloc(n, sizeof(*slots));
    if (!slots) vx_oom();
    for (size_t j = 0; j < m->count; ++j) {
        size_t i = entries[j].hash & (n-1);
        while (slots[i]) i = (i+1) & (n-1);
        slots[i] = j+1;
    }
    m->capacity = n;
    m->entries = entries;
    m->slots = slots;
}

vx_map *vx_dict_reserved(size_t hint) {
    vx_map *m = calloc(1, sizeof *m);
    if (!m) vx_oom();
    vx_dict_resize(m, vx_map_size(hint, sizeof(vx_entry)));
    return m;
}

vx_map *vx_dict_new(void) { return vx_dict_reserved(0); }

// A failed JSON projection keeps the selected keys. An ordinary index
// releases its keys and can reuse the allocated slots on the next parse.
void vx_dict_reset(vx_map *m, uint64_t projected) {
    if (projected) {
        for (size_t i = 0; i < m->count; ++i) m->entries[i].value = 0;
        return;
    }
    for (size_t i = 0; i < m->count; ++i) vx_release(m->entries[i].key);
    memset(m->slots, 0, m->capacity * sizeof(*m->slots));
    m->count = 0;
}

void vx_dict_free(vx_map *m) {
    for (size_t i = 0; i < m->count; ++i) vx_release(m->entries[i].key);
    free(m->entries);
    free(m->slots);
    free(m);
}

uint64_t vx_dict_len(const vx_map *m) { return m->count; }

// Short UTF-8 keys need only two overlapping in-range reads. Equality always
// compares all bytes when the pointers differ, including on hash collisions.
static inline uint64_t vx_hash_bytes(const char *key, size_t n) {
    const unsigned char *s = (const unsigned char *)key;
    uint64_t h = 0x9e3779b97f4a7c15ULL ^ n;
    while (n > 8) {
        uint64_t block;
        memcpy(&block, s, 8);
        h = (h ^ block) * 0xa0761d6478bd642fULL;
        h ^= h >> 29;
        s += 8;
        n -= 8;
    }
    if (n >= 4) {
        uint32_t first, last;
        memcpy(&first, s, 4);
        memcpy(&last, s + n - 4, 4);
        h ^= first | ((uint64_t)last << 32);
    } else if (n) {
        h ^= s[0] | ((uint64_t)s[n/2] << 16) | ((uint64_t)s[n-1] << 32);
    }
    h ^= h >> 31;
    h *= 0xe7037ed1a0b428dbULL;
    return h ^ (h >> 32);
}

static inline size_t vx_probe(const vx_map *m, const char *key, size_t n, uint64_t hash) {
    size_t i = hash & (m->capacity - 1);
    while (m->slots[i]) {
        vx_entry *e = m->entries + (m->slots[i] - 1);
        if (e->hash == hash && n == vx_len(e->key) &&
            (e->key == key || memcmp(key, e->key, n) == 0)) break;
        i = (i + 1) & (m->capacity - 1);
    }
    return i;
}

static inline vx_entry *vx_find_bytes(const vx_map *m, const char *key, size_t n, uint64_t hash) {
    size_t found = m->slots[vx_probe(m, key, n, hash)];
    return found ? m->entries + (found-1) : NULL;
}

uint64_t vx_dict_get(const vx_map *m, const char *key) {
    size_t n = vx_len(key);
    vx_entry *e = vx_find_bytes(m, key, n, vx_hash_bytes(key, n));
    return e ? e->value : 0;
}

uint64_t vx_dict_has(const vx_map *m, const char *key) {
    size_t n = vx_len(key);
    return vx_find_bytes(m, key, n, vx_hash_bytes(key, n)) != NULL;
}

static inline __attribute__((always_inline)) vx_entry *vx_ensure(vx_map *m, const char *key, size_t length, uint64_t hash, int owned) {
    size_t i = vx_probe(m, key, length, hash);
    if (m->slots[i]) return m->entries + (m->slots[i]-1);
    if (m->count >= m->capacity - m->capacity / 4) {
        vx_dict_resize(m, m->capacity * 2);
        i = vx_probe(m, key, length, hash);
    }
    // Heap strings are immutable and can be shared. A zero reference count
    // can denote temporary stack formatting. JSON slices have no header.
    if (owned && ((const uint64_t *)key)[-2]) vx_retain(key);
    else key = vx_copy(key, length);
    vx_entry *slot = &m->entries[m->count];
    *slot = (vx_entry){ key, hash, 0 };
    m->slots[i] = ++m->count;
    return slot;
}

static inline vx_entry *vx_ensure_bytes(vx_map *m, const char *key, size_t length) {
    return vx_ensure(m, key, length, vx_hash_bytes(key, length), 0);
}

static inline vx_entry *vx_dict_entry(vx_map *m, const char *key) {
    size_t n = vx_len(key);
    return vx_ensure(m, key, n, vx_hash_bytes(key, n), 1);
}

void vx_dict_set(vx_map *m, const char *key, uint64_t value) {
    vx_dict_entry(m, key)->value = value;
}

uint64_t vx_dict_add(vx_map *m, const char *key, uint64_t delta) {
    return vx_dict_entry(m, key)->value += delta;
}

uint64_t vx_dict_intern(vx_map *m, const char *key) {
    const vx_entry *e = vx_dict_entry(m, key);
    return e - m->entries;
}

static inline vx_entry *vx_dict_at(const vx_map *m, size_t i) {
    if (i >= m->count) {
        fputs("runtime error: dictionary index out of bounds\n", stderr);
        exit(70);
    }
    return &m->entries[i];
}

const char *vx_dict_key(const vx_map *m, uint64_t i) {
    const char *s = vx_dict_at(m, i)->key;
    vx_retain(s);
    return s;
}

uint64_t vx_dict_value(const vx_map *m, uint64_t i) {
    return vx_dict_at(m, i)->value;
}

// Forward an immutable indexed key directly, checking the index before
// touching the target dictionary. Never hold an entry pointer across growth.
static inline __attribute__((always_inline)) vx_entry *vx_forward_key(vx_map *m, const vx_map *source, size_t i) {
    const vx_entry *e = vx_dict_at(source, i);
    // Indexed transfers usually stream through the source table. Prefetch
    // the future sparse slot without assuming subsequent access or locality.
    if (source->count - i > 12) {
        size_t slot = source->entries[i + 12].hash & (m->capacity - 1);
        __builtin_prefetch(m->slots + slot, 1, 1);
    }
    return vx_ensure(m, e->key, vx_len(e->key), e->hash, 1);
}

uint64_t vx_dict_intern_at(vx_map *m, const vx_map *source, size_t i) {
    const vx_entry *e = vx_forward_key(m, source, i);
    return e - m->entries;
}

void vx_dict_set_at(vx_map *m, const vx_map *source, size_t i, uint64_t value) {
    vx_forward_key(m, source, i)->value = value;
}

uint64_t vx_dict_add_at(vx_map *m, const vx_map *source, size_t i, uint64_t delta) {
    return vx_forward_key(m, source, i)->value += delta;
}

// A contiguous run of source entries has distinct keys. In an empty
// destination with enough room, every probe ends in an unoccupied slot.
// Rebuild the index from the source hashes, retaining each key as usual.
void vx_dict_index_range(vx_map *m, const vx_map *source, size_t start, size_t stop) {
    if (stop <= start) return;
    if (m == source || m->count || stop > source->count ||
        stop - start > m->capacity - m->capacity / 4) {
        for (size_t i = start; i < stop; ++i) vx_dict_set_at(m, source, i, i);
        return;
    }
    const size_t mask = m->capacity - 1;
    for (size_t i = start; i < stop; ++i) {
        const vx_entry *e = source->entries + i;
        if (stop - i > 6) __builtin_prefetch(m->slots + (e[6].hash & mask), 1, 1);
        size_t slot = e->hash & mask;
        while (m->slots[slot]) slot = (slot + 1) & mask;
        vx_retain(e->key);
        m->entries[i - start] = (vx_entry){e->key, e->hash, i};
        m->slots[slot] = i - start + 1;
    }
    m->count = stop - start;
}

#include "wordmap.c"
