// Vela's native bridge copies a view to give it a length prefix. Borrow
// the whole buffer and check the requested span before forming a pointer.
#include <stdint.h>
#include <stdlib.h>

extern uint64_t vx_ext_transform(const uint8_t *, uint64_t, uint8_t *, uint64_t);

uint64_t vx_ext_transformPart(const uint8_t *input, uint64_t size, uint64_t start,
                              uint64_t stop, uint8_t *out, uint64_t room) {
    if (start > stop || stop > size) exit(2);
    return vx_ext_transform(input + start, stop - start, out, room);
}
