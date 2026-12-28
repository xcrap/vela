// Checked adapter for byte comparisons.
#include "../../../../packages/vela/src/vela.h"
#include <string.h>

uint64_t vx_ext_bytesEqual(const uint8_t *a, uint64_t n, const uint8_t *b, uint64_t m) {
    return n == m && (!n || !memcmp(a, b, n));
}
