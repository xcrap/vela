// Each event occupies two words. The tag and size support streaming consumers,
// while the byte offset permits lazy access to the original immutable value.
typedef struct {
    uint64_t *data;
    size_t used, capacity;
} json_events;

static inline int json_emit(json_events *events, char tag, size_t offset, size_t size) {
    if (events->capacity - events->used < 2) return 0;
    events->data[events->used++] = (size << 8) | (unsigned char)tag;
    events->data[events->used++] = offset;
    return 1;
}

// Ordinary UTF-8 bytes are already decoded. Only escaped strings need the
// runtime's unquoter to compute the byte count of the decoded contents.
static inline int json_emit_string(json_events *events, char tag, const char *s,
                                   size_t start, size_t end, int escaped) {
    size_t length = end - start - 2;
    if (escaped) {
        const char *raw = vx_copy(s + start, end - start);
        vx_result decoded = vx_unquote(raw);
        vx_release(raw);
        if (vx_len(decoded.error)) { vx_release(decoded.error); return 0; }
        length = vx_len(decoded.value);
        vx_release(decoded.value);
    }
    return json_emit(events, tag, start, length);
}
