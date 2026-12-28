#ifndef VELA_H
#define VELA_H
#include <stddef.h>
#include <stdint.h>

// Both words own a Vela string. An empty error means success.
typedef struct { const char *value, *error; } vx_result;
// Checked native counts use the same ABI as Result<u64>.
typedef struct { uint64_t value; const char *error; } vx_count;
// A trusted adapter transfers one free()-compatible allocation, even if length is zero.
typedef struct { uint8_t *data; uint64_t length; } vx_buffer;
static inline size_t vx_len(const char *s) {
    return ((const uint64_t *)s)[-1];
}
vx_result vx_ok(const char *bytes, size_t length);
vx_result vx_error(const char *message);
void vx_retain(const char *value);
void vx_release(const char *value);
#endif
