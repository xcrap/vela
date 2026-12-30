// A reference for the Particles row, written without looking at the order
// of work in the ports. Particles never interact, so follow one particle
// through all of its steps before starting the next.
//
// Coordinates are kept as unsigned words. Unsigned arithmetic wraps in C,
// so every overflow has a defined result. The sign is the top bit.
#include <stdint.h>

typedef uint64_t u64;
static const u64 SIDE = 1048576, SIGN = UINT64_C(1) << 63;

// Blood and Rust compare the far wall as signed words. Vela compares it as
// unsigned words. The answers differ only for a coordinate that is still
// negative after the first wall, which leaves the single value -2^63.
static void axis(u64 *place, u64 *speed, int unsigned_wall) {
    u64 p = *place + *speed, v = *speed;
    if (p >= SIGN) {
        p = ~p + 1;
        v = ~v + 1;
    }
    if (p >= SIDE && (unsigned_wall || p < SIGN)) {
        p = 2 * SIDE - 2 - p;
        v = ~v + 1;
    }
    *place = p;
    *speed = v;
}

static u64 follow(u64 digest, u64 x, u64 y, u64 vx, u64 vy, u64 steps, int unsigned_wall) {
    for (; steps; steps--) {
        axis(&x, &vx, unsigned_wall);
        vy++;
        axis(&y, &vy, unsigned_wall);
    }
    const u64 fields[] = {x, y, vx, vy};
    for (int k = 0; k < 4; k++) digest = digest * 1000003 + fields[k];
    return digest;
}

static u64 draw(u64 *state) {
    *state = *state * UINT64_C(6364136223846793005) + UINT64_C(1442695040888963407);
    return *state >> 33;
}

u64 particles_reference(u64 n, u64 steps) {
    u64 state = 1, digest = 0;
    while (n--) {
        const u64 x = draw(&state) % SIDE, y = draw(&state) % SIDE;
        const u64 vx = draw(&state) % 2001 - 1000, vy = draw(&state) % 2001 - 1000;
        digest = follow(digest, x, y, vx, vy, steps, 0);
    }
    return digest;
}

// The same steps from a chosen start. Each row moves the four words by a
// different amount, so an exchange between neighbours changes the digest.
u64 motion_reference(u64 x, u64 y, u64 vx, u64 vy, u64 n, u64 steps, int unsigned_wall) {
    u64 digest = 0;
    for (u64 i = 0; i < n; i++)
        digest = follow(digest, x + i, y - i, vx + 3 * i, vy - 5 * i, steps, unsigned_wall);
    return digest;
}
