// Integer keys and values span all 64 bits. Store the zero key separately
// so ordinary buckets need only a key and value, including for absent reads.
typedef struct { uint64_t key, value; } vx_word_slot;
typedef struct {
    size_t count, capacity;
    vx_word_slot *slots;
    uint64_t zero;
    int has_zero;
} vx_word_map;

static inline vx_word_slot *vx_word_probe(const vx_word_map *m, uint64_t key) {
    size_t mask = m->capacity - 1;
    // Keep dense ranges local, mixing higher bits for sparse and strided keys.
    uint64_t high = key >> __builtin_ctzll(m->capacity);
    high ^= high >> 32;
    size_t i = (key ^ ((high * 0x9e3779b97f4a7c15ULL) >> 32)) & mask;
    while (m->slots[i].key && m->slots[i].key != key) i = (i + 1) & mask;
    return &m->slots[i];
}

static void vx_word_resize(vx_word_map *m, size_t n) {
    if (n > PTRDIFF_MAX / sizeof(vx_word_slot)) vx_oom();
    size_t previous = m->capacity;
    vx_word_slot *old = m->slots;
    m->slots = calloc(n, sizeof(*m->slots));
    if (!m->slots) vx_oom();
    m->capacity = n;
    for (size_t i = 0; i < previous; ++i)
        if (old[i].key) *vx_word_probe(m, old[i].key) = old[i];
    free(old);
}

vx_word_map *vx_word_new(size_t hint) {
    vx_word_map *m = calloc(1, sizeof(*m));
    if (!m) vx_oom();
    vx_word_resize(m, vx_map_size(hint, sizeof(vx_word_slot)));
    return m;
}

void vx_word_free(vx_word_map *m) {
    free(m->slots);
    free(m);
}

uint64_t vx_word_len(const vx_word_map *m) { return m->count; }

uint64_t vx_word_get(const vx_word_map *m, uint64_t key) {
    return key ? vx_word_probe(m, key)->value : m->zero;
}

uint64_t vx_word_has(const vx_word_map *m, uint64_t key) {
    return key ? vx_word_probe(m, key)->key != 0 : m->has_zero;
}

static inline uint64_t *vx_word_entry(vx_word_map *m, uint64_t key) {
    if (!key) {
        if (!m->has_zero) ++m->count;
        m->has_zero = 1;
        return &m->zero;
    }
    vx_word_slot *slot = vx_word_probe(m, key);
    if (!slot->key) {
        if (m->count >= m->capacity - m->capacity / 4) {
            vx_word_resize(m, m->capacity * 2);
            slot = vx_word_probe(m, key);
        }
        ++m->count;
        slot->key = key;
    }
    return &slot->value;
}

void vx_word_set(vx_word_map *m, uint64_t key, uint64_t value) {
    *vx_word_entry(m, key) = value;
}

uint64_t vx_word_add(vx_word_map *m, uint64_t key, uint64_t delta) {
    return *vx_word_entry(m, key) += delta;
}

uint64_t vx_word_sum(const vx_word_map *m, uint64_t start, uint64_t stop, uint64_t sum) {
    // All nonzero keys below capacity start probing at their own index.
    // Colliding and absent keys still take the normal lookup path.
    if (!start && stop) {
        sum += m->zero;
        start++;
    }
    uint64_t end = stop < m->capacity ? stop : m->capacity;
    for (; start < end; ++start) {
        vx_word_slot slot = m->slots[start];
        sum += slot.key == start ? slot.value : vx_word_get(m, start);
    }
    for (; start < stop; ++start) sum += vx_word_get(m, start);
    return sum;
}
