#include <stdint.h>

static inline uint64_t fee(uint64_t amount) {
    return amount < 4000 ? 100 : (3 * amount + 99) / 100;
}
