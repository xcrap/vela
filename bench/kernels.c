// Optimized C implementations for replay. The correctness oracle in driver.c
// is deliberately separate and never called by these implementations.
#include "rates.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef uint64_t u64;
typedef u64 (*kernel)(u64, u64);
static u64 fib(u64 n, u64 seed) {
    u64 a = seed, b = 1;
    for (u64 i = 0; i < n; i++) {
        u64 next = a + b;
        a = b;
        b = next;
    }
    return a;
}
static u64 lcg(u64 n, u64 seed) {
    for (u64 i = 0; i < n; i++) seed = seed * 1664525 + 1013904223;
    return seed;
}
static u64 remainder_loop(u64 n, u64 seed) {
    for (u64 i = 0; i < n; i++)
        seed = (seed * 1009 + i) % ((i & 4095) + 257);
    return seed;
}
static u64 hailstone(u64 n, u64 seed) {
    u64 x = (seed & 65535) + 1, hits = 0;
    for (u64 i = 0; i < n; i++) {
        if (x == 1) {
            x = (i & 65535) + 2;
            hits++;
        } else {
            x = (x & 1) ? x * 3 + 1 : x >> 1;
        }
    }
    return x + hits;
}
static u64 strings(u64 n, u64 seed) {
    u64 total = 0;
    for (u64 i = 0; i < n; i++) {
        char label[32];
        int len = snprintf(label, sizeof label, "Açores / %" PRIu64, seed + i);
        if (len < 0 || (size_t)len >= sizeof label) abort();
        total += (u64)len + (strstr(label, "17") != NULL);
    }
    return total;
}
typedef struct { u64 position, velocity; } Motion;
static u64 structs(u64 n, u64 seed) {
    Motion state = {seed, seed & 65535};
    for (u64 i = 0; i < n; i++) {
        state.velocity = (state.velocity + 17 + (state.position >> 9)) & 65535;
        state.position += state.velocity;
    }
    return state.position ^ state.velocity;
}
static u64 heap(u64 n, u64 seed) {
    size_t size = 256 << (seed & 7);
    uint8_t *bins = calloc(size, 1);
    if (!bins) abort();
    for (u64 i = 0; i < n; i++) {
        seed = seed * 1103515245 + 12345;
        bins[(seed >> 16) & (size - 1)]++;
    }
    u64 score = 0;
    for (size_t i = 0; i < size; i++) score = score * 257 + bins[i];
    free(bins);
    return score;
}
static u64 modules(u64 n, u64 seed) {
    u64 total = 0;
    for (u64 i = 0; i < n; i++) total += fee((seed + i * 7919) & 32767);
    return total;
}
static u64 signed_motion(u64 n, u64 seed) {
    int64_t position = 0;
    u64 travel = 0;
    for (u64 i = 0; i < n; i++) {
        seed = seed * 1664525 + 1013904223;
        int64_t target = (int64_t)((seed >> 16) & 65535) - 32768;
        int64_t delta = (target - position) / 8;
        position += delta;
        travel += (u64)llabs(delta);
    }
    return travel;
}
static u64 smooth(u64 n, u64 seed) {
    double level = 0;
    u64 score = 0;
    for (u64 i = 0; i < n; i++) {
        seed = seed * 1664525 + 1013904223;
        double sample = (double)((seed >> 16) & 65535);
        level += (sample - level) * 0.125;
        score += (u64)(level * 65536.0);
    }
    return score;
}
static u64 window(u64 n, u64 seed) {
    size_t size = 16 << (seed & 7);
    u64 *ring = calloc(size, sizeof *ring);
    if (!ring) abort();
    u64 sum = 0, score = 0;
    for (u64 i = 0; i < n; i++) {
        seed = seed * 1664525 + 1013904223;
        size_t slot = i & (size - 1);
        sum += seed - ring[slot];
        ring[slot] = seed;
        score += sum;
    }
    free(ring);
    return score;
}

// A growing open-addressed string map. Only new keys need storage.
typedef struct { char *key; u64 hash, count; } Entry;
static Entry *find(Entry *map, size_t capacity, const char *key, u64 hash) {
    size_t slot = hash & (capacity - 1);
    while (map[slot].key && (map[slot].hash != hash || strcmp(map[slot].key, key)))
        slot = (slot + 1) & (capacity - 1);
    return &map[slot];
}
static u64 counts(u64 n, u64 seed) {
    size_t size = 0, capacity = 16;
    Entry *map = calloc(capacity, sizeof *map);
    if (!map) abort();
    u64 score = 0;
    for (u64 i = 0; i < n; i++) {
        seed = seed * 1664525 + 1013904223;
        char key[32];
        int length = snprintf(key, sizeof key, "Açores / %" PRIu64, (seed >> 16) & 511);
        if (length < 0 || (size_t)length >= sizeof key) abort();
        u64 hash = UINT64_C(14695981039346656037);
        for (int j = 0; j < length; j++) hash = (hash ^ (uint8_t)key[j]) * UINT64_C(1099511628211);
        if (size * 4 >= 3 * capacity) {
            Entry *larger = calloc(2 * capacity, sizeof *map);
            if (!larger) abort();
            for (size_t j = 0; j < capacity; j++)
                if (map[j].key)
                    *find(larger, 2 * capacity, map[j].key, map[j].hash) = map[j];
            free(map);
            map = larger;
            capacity *= 2;
        }
        Entry *entry = find(map, capacity, key, hash);
        if (!entry->key) {
            entry->key = malloc((size_t)length + 1);
            if (!entry->key) abort();
            memcpy(entry->key, key, (size_t)length + 1);
            entry->hash = hash;
            size++;
        }
        score = 31 * score + ++entry->count;
    }
    for (size_t j = 0; j < capacity; j++) free(map[j].key);
    free(map);
    return score + size;
}

typedef struct { u64 sensor, total; } Packet;

static int decode_packet(const uint8_t *data, size_t remaining, Packet *packet) {
    if (remaining < 32 || data[0] == 255) return 0;
    packet->sensor = data[0];
    packet->total = 0;
    for (int i = 1; i < 32; i++) packet->total += data[i];
    return 1;
}

static u64 packets(u64 n, u64 seed) {
    uint8_t *data = malloc(n ? n : 1);
    if (!data) abort();
    for (u64 i = 0; i < n; i++) {
        seed = seed * 1664525 + 1013904223;
        data[i] = (uint8_t)(seed >> 16);
    }
    u64 score = 0;
    for (u64 start = 0; start < n; start += 32) {
        Packet packet;
        u64 token = 1;
        if (decode_packet(data + start, n - start, &packet))
            token = 2 + (packet.sensor << 13) + packet.total;
        score = 31 * score + token;
    }
    free(data);
    return score;
}

static struct { const char *name; kernel run; u64 calls; } kernels[] = {
    {"fib", fib, 0}, {"lcg", lcg, 0}, {"remainder", remainder_loop, 0},
    {"hailstone", hailstone, 0}, {"strings", strings, 0}, {"structs", structs, 0},
    {"heap", heap, 0}, {"modules", modules, 0}, {"signed", signed_motion, 0},
    {"smooth", smooth, 0}, {"window", window, 0}, {"counts", counts, 0},
    {"packets", packets, 0}
};

int main(void) {
    char name[32];
    int round;
    u64 n, seed, expected;
    while (scanf("%31s %d %" SCNu64 " %" SCNu64 " %" SCNu64, name, &round, &n, &seed, &expected) == 5) {
        size_t index = 0;
        while (index < sizeof kernels / sizeof *kernels && strcmp(kernels[index].name, name)) index++;
        if (index == sizeof kernels / sizeof *kernels) return 1;
        kernel f = kernels[index].run;
        const u64 calls = kernels[index].calls ? kernels[index].calls : 1;
        u64 wall = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
        u64 cpu = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID);
        for (u64 k = 0; k < calls; k++) {
            u64 actual = f(n, seed);
            if (actual != expected) {
                fprintf(stderr, "C %s returned %" PRIu64 ", expected %" PRIu64 "\n", name, actual, expected);
                return 1;
            }
        }
        cpu = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID) - cpu;
        wall = clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - wall;
        if (round == -1) {
            if (!cpu) return 1;
            u64 target = (10000000 + cpu - 1) / cpu;
            kernels[index].calls = target < 65536 ? target : 65536;
        }
        printf("%s %d %" PRIu64 " %" PRIu64 " %" PRIu64 "\n", name, round, calls, cpu, wall);
        fflush(stdout);
    }
    return feof(stdin) ? 0 : 1;
}
