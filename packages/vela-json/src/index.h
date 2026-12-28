// A full index owns its keys. A projection keeps the caller's key set and
// resets offsets to zero for every record, including failed parses.
static void json_reset(vx_map *fields, int projected) {
    if (!fields->count) return;
    if (projected) {
        for (size_t i = 0; i < fields->count; i++) fields->entries[i].value = 0;
    } else {
        for (size_t i = 0; i < fields->count; i++) vx_release(fields->entries[i].key);
        memset(fields->slots, 0, fields->capacity * sizeof(*fields->slots));
        fields->count = 0;
    }
}

static __attribute__((noinline))
int json_field(vx_map *fields, const char *s, size_t start, size_t end,
               size_t offset, int projected, int escaped) {
    const char *key = s + start + 1, *owned = NULL;
    size_t length = end - start - 2;
    if (escaped) {
        const char *token = vx_copy(s + start, end - start);
        vx_result decoded = vx_unquote(token);
        vx_release(token);
        if (vx_len(decoded.error)) { vx_release(decoded.error); return 0; }
        key = owned = decoded.value;
        length = vx_len(key);
    }
    vx_entry *slot = projected
        ? vx_find_bytes(fields, key, length, vx_hash_bytes(key, length))
        : vx_ensure_bytes(fields, key, length);
    if (slot) slot->value = offset;
    if (owned) vx_release(owned);
    return 1;
}
