// Immutable binary values reuse the reference and length words of managed
// text. Only length-aware operations may inspect the payload, including NUL.
const char *vx_freeze(const uint8_t *base, size_t length) {
    return vx_copy((const char *)base, length);
}

vx_result vx_snapshot(const uint8_t *base, size_t length, size_t start, size_t count) {
    if (start > length || count > length - start) return vx_error("invalid byte range");
    return (vx_result){count ? vx_freeze(base + start, count) : VX_EMPTY, VX_EMPTY};
}

vx_buffer vx_thaw(const char *blob) {
    size_t n = vx_len(blob);
    uint8_t *data = malloc(n ? n : 1);
    if (!data) vx_oom();
    if (n) memcpy(data, blob, n);
    return (vx_buffer){data, n};
}

// Strings and immutable blobs have the same owner layout. Borrow the text
// as bytes without copying. The reverse conversion always validates UTF-8.
vx_result vx_blob_from_text(const char *text) {
    vx_retain(text);
    return (vx_result){text, VX_EMPTY};
}
vx_result vx_blob_share_text(const char *blob, size_t length) {
    if (!vx_utf8(blob, length)) return vx_error("expected NUL-free UTF-8 text");
    return vx_success(blob);
}
vx_result vx_blob_to_text(const uint8_t *input, size_t length) {
    return vx_ok(length ? (const char *)input : "", length);
}
