#include <arm_neon.h>

// [references, length, bytes...] matches the native ABI in runtime.s.
static const struct { uint64_t refs, len; char data[8]; } empty_text = {0, 0, ""};
#define VX_EMPTY (empty_text.data)

static _Noreturn void vx_oom(void) {
    fputs("runtime error: allocation failed\n", stderr);
    exit(70);
}

static char *vx_alloc(size_t n) {
    if (n > PTRDIFF_MAX - 17) vx_oom();
    uint64_t *p = malloc(17 + n);
    if (!p) vx_oom();
    p[0] = 1;
    p[1] = n;
    char *data = (char *)(p + 2);
    data[n] = 0;
    return data;
}

static const char *vx_copy(const char *data, size_t n) {
    if (!n) return VX_EMPTY;
    return memcpy(vx_alloc(n), data, n);
}

#include "utf8.c"

static __attribute__((noinline)) int vx_utf8(const char *text, size_t length) {
    return vx_validate_utf8((const uint8_t *)text, length, 1);
}

vx_result vx_error(const char *msg) {
    if (!msg || !*msg || !vx_utf8(msg, strlen(msg))) msg = "operation failed";
    return (vx_result){ VX_EMPTY, vx_copy(msg, strlen(msg)) };
}

vx_result vx_ok(const char *bytes, size_t length) {
    if (!vx_utf8(bytes, length)) return vx_error("expected NUL-free UTF-8 text");
    return (vx_result){ vx_copy(bytes, length), VX_EMPTY };
}

vx_result vx_success(const char *text) {
    extern void vx_retain(const char *);
    vx_retain(text);
    return (vx_result){ text, VX_EMPTY };
}

vx_result vx_failure_result(const char *msg) {
    return vx_error(msg);
}

_Noreturn void vx_fail(const char *msg) {
    fprintf(stderr, "%s\n", msg);
    exit(1);
}

// An uncaught ? in main transfers the last error reference after cleanup.
_Noreturn void vx_fail_owned(const char *msg) {
    fprintf(stderr, "%s\n", msg);
    vx_release(msg);
    exit(1);
}

vx_result vx_slice(const char *s, uint64_t start, uint64_t stop) {
    if (start > stop || stop > vx_len(s)) return vx_error("slice index out of bounds");
    if (((unsigned char)s[start] & 0xc0) == 0x80 || ((unsigned char)s[stop] & 0xc0) == 0x80)
        return vx_error("slice splits a UTF-8 character");
    return (vx_result){ vx_copy(s + start, stop - start), VX_EMPTY };
}
