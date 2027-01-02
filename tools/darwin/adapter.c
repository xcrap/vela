// C owns returned strings and byte buffers until the calling Vela thread
// copies one payload into the managed arena. Borrowed arguments stay there.
#include "vela.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define VX_STANDALONE_ADAPTER
#define VX_PORTABLE
#include "runtime/text.c"

extern void *vx_darwin_copy(const void *data, size_t length);

void vx_retain(const char *text) {
    uint64_t *refs = (uint64_t *)text - 2;
    if (*refs == UINT64_MAX) vx_oom();
    if (*refs) ++*refs;
}

void vx_release(const char *text) {
    uint64_t *refs = (uint64_t *)text - 2;
    if (*refs && !--*refs) free(refs);
}

const char *vx_darwin_take_text(const char *text) {
    if (!text) vx_fail("native adapter returned a null string");
    const char *copy = vx_darwin_copy(text, vx_len(text));
    vx_release(text);
    return copy;
}

vx_result vx_darwin_take_result(vx_result result) {
    if (result.error && vx_len(result.error)) {
        if (result.value) vx_release(result.value);
        return (vx_result){NULL, vx_darwin_take_text(result.error)};
    }
    if (result.error) vx_release(result.error);
    return (vx_result){vx_darwin_take_text(result.value), NULL};
}

vx_count vx_darwin_take_count(vx_count result) {
    if (result.error && vx_len(result.error))
        return (vx_count){0, vx_darwin_take_text(result.error)};
    if (result.error) vx_release(result.error);
    return (vx_count){result.value, NULL};
}

uint8_t *vx_darwin_take_buffer(vx_buffer buffer) {
    if (!buffer.data || buffer.length > PTRDIFF_MAX)
        vx_fail("native adapter returned an invalid buffer");
    uint8_t *copy = vx_darwin_copy(buffer.data, buffer.length);
    free(buffer.data);
    return copy;
}
