#include "vela.h"

vx_result vx_ext_decode(const uint8_t *data, uint64_t count) {
    return vx_ok((const char *)data, count);
}
