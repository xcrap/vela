// Standalone correctness checks for the hosted x86-64 ABI. Compile with
// cc -O3 -fno-strict-aliasing -fsanitize=address,undefined on Linux.
#define VX_NO_MAIN
#include "../src/core.c"
#include <assert.h>
#include <inttypes.h>
#include <sys/mman.h>

static void check_decimal_slot(uint64_t word) {
    char reference[32];
    int n = snprintf(reference, sizeof reference, "%" PRIu64, word);
    assert(n > 0 && n <= 20);
    uint64_t storage[7], *slot = storage + 1;
    memset(storage, 0xa5, sizeof storage);
    const char *result = vx_format_into(NULL, word, slot);
    assert(result == (const char *)(slot + 2));
    assert(slot[0] == 0 && slot[1] == (uint64_t)n);
    assert(!memcmp(result, reference, n + 1));
    assert(storage[0] == UINT64_C(0xa5a5a5a5a5a5a5a5));
    for (size_t i = 3 * sizeof(uint64_t) + n + 1; i < sizeof storage; ++i)
        assert(((const unsigned char *)storage)[i] == 0xa5);
}

static void check_decimal_slots(void) {
    const uint64_t scale = UINT64_C(10000000000000000);
    // Exercise every possible head and the carry out of all four groups.
    for (uint64_t head = 1; head <= UINT64_MAX / scale; ++head) {
        check_decimal_slot(head * scale - 1);
        check_decimal_slot(head * scale);
        check_decimal_slot(head * scale + 1);
    }
    // Every four-digit group at each position, including leading zeroes.
    for (uint64_t place = 1; place < scale; place *= 10000)
        for (uint64_t group = 0; group < 10000; ++group)
            check_decimal_slot(scale + group * place);
    uint64_t word = 1;
    for (size_t i = 0; i < 10000; ++i) {
        word = word * UINT64_C(6364136223846793005) + 1;
        check_decimal_slot(word);
    }
}

static void check_numbers(uint64_t word) {
    check_decimal_slot(word);
    char reference[32];
    snprintf(reference, sizeof reference, "%" PRIu64, word);
    const char *decimal = vx_text(word);
    assert(vx_len(decimal) == strlen(reference) && !strcmp(decimal, reference));
    const char *prefix = vx_copy("tag:", 4);
    const char *joined = vx_concat(prefix, decimal);
    const char *direct = vx_append_num(prefix, word);
    uint64_t slot[6];
    const char *local = vx_format_into(prefix, word, slot);
    assert(slot[0] == 0 && vx_len(local) == 4 + strlen(reference));
    assert(vx_equal(joined, direct) && vx_equal(local, joined));
    assert(vx_contains(local, decimal) && !vx_contains(decimal, local));
    vx_retain(local);
    vx_release(local);
    assert(slot[0] == 0);
    vx_release(direct);
    vx_release(joined);
    vx_release(prefix);
    vx_release(decimal);

    snprintf(reference, sizeof reference, "%" PRId64, (int64_t)word);
    const char *signed_text = vx_i64_text(word);
    assert(vx_len(signed_text) == strlen(reference) && !strcmp(signed_text, reference));
    vx_release(signed_text);
}

static void check_text(void) {
    for (uint64_t power = 1; ; power *= 10) {
        check_numbers(power - 1);
        check_numbers(power);
        check_numbers(power + 1);
        if (power > UINT64_MAX / 10) break;
    }
    check_numbers(UINT64_MAX);
    check_numbers(INT64_MAX);
    check_numbers(UINT64_C(1) << 63);
    const char *text = vx_f64_text(UINT64_C(0xbff8000000000000));
    assert(vx_len(text) == 4 && !strcmp(text, "-1.5"));
    vx_release(text);

    // A read and a self-assignment of the same cell each retain the value.
    const char *value = vx_copy("a\0b", 3);
    vx_host_osCellStore(65535, value);
    vx_release(value);
    const char *copy = vx_host_osCellBlob(65535);
    vx_host_osCellStore(65535, copy);
    vx_host_osCellStore(65535, VX_EMPTY);
    assert(vx_len(copy) == 3 && !memcmp(copy, "a\0b", 3));
    vx_release(copy);
    vx_host_osCellStore(65536, VX_EMPTY);
    assert(vx_host_osCellBlob(65536) == VX_EMPTY);
    vx_host_osCellSet(262143, UINT64_MAX);
    vx_host_osCellSet(262144, 1);
    assert(vx_host_osCellGet(262143) == UINT64_MAX && !vx_host_osCellGet(262144));
}

static void check_word_sums(void) {
    // Vary the starting alignment, the number of full blocks and every
    // tail. With no padding, even a one-byte over-read faults.
    size_t page = sysconf(_SC_PAGESIZE);
    uint8_t *buf = mmap(NULL, page*3, PROT_NONE, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0);
    assert(buf != MAP_FAILED);
    uint8_t *start = buf + page;
    assert(!mprotect(start, page, PROT_READ|PROT_WRITE));
    for (size_t i = 0; i < page; ++i) start[i] = (uint8_t)(i*127 + i/7);
    assert(vx_sum_words(NULL, 0, UINT64_MAX) == UINT64_MAX);
    for (size_t gap = 0; gap < 64; ++gap) {
        const uint8_t *end = start + page - gap;
        uint64_t seed = UINT64_MAX - gap, expected = seed;
        for (size_t n = 0; n <= (page - gap) / 8; ++n) {
            const uint8_t *p = end - 8*n;
            if (n) {
                uint64_t word;
                memcpy(&word, p, 8);
                expected += word;
            }
            assert(vx_sum_words(p, n, seed) == expected);
        }
    }
    assert(!munmap(buf, page*3));
}

static void check_reductions(void) {
    check_word_sums();
    uint8_t bytes[1 + 8 * 129];
    uint64_t total = UINT64_MAX, bits = UINT64_MAX;
    for (size_t n = 0; n <= 129; ++n) {
        if (n) {
            uint64_t word = UINT64_MAX - n * 79;
            memcpy(bytes + 1 + 8*(n-1), &word, 8);
            total += word;
            for (; word; word &= word - 1) ++bits;
        }
        assert(vx_sum_words(bytes + 1, n, UINT64_MAX) == total);
        assert(vx_sum_bits(bytes + 1, n, UINT64_MAX) == bits);
    }
}

static void check_files(void) {
    char path[] = "vela-file.XXXXXX";
    int fd = mkstemp(path);
    assert(fd >= 0);
    close(fd);
    const char *name = vx_copy(path, strlen(path));
    const char *bad = vx_copy("a\0b", 3);
    assert(vx_host_osOpen(bad, 0) == (uint64_t)-EINVAL);
    vx_release(bad);
    assert(vx_host_osOpen(name, 3) == (uint64_t)-EEXIST);
    uint64_t out = vx_host_osOpen(name, 1);
    assert(out <= INT_MAX);
    uint8_t bytes[65] = { 'a', 'b', 'c' };
    assert(vx_host_osFileWrite(out, bytes, 3, 1, 3) == (uint64_t)-EINVAL);
    assert(vx_host_osFileWrite(out, bytes, 3, 1, 2) == 2);
    vx_host_osClose(out);
    uint64_t in = vx_host_osOpen(name, 0);
    assert(in <= INT_MAX);
    assert(vx_host_osUnlink(name) == 0);
    vx_release(name);
    assert(vx_host_osFileInfo(in, bytes, 63) == (uint64_t)-EINVAL);
    assert(vx_host_osFileInfo(in, bytes + 1, 64) == 0);
    uint64_t size;
    memcpy(&size, bytes + 1, sizeof size);
    assert(size == 2);
    assert(vx_host_osFileRead(in, UINT64_MAX, bytes, 2, 2) == (uint64_t)-EINVAL);
    assert(vx_host_osFileRead(in, 0, bytes, 2, 2) == 2 && !memcmp(bytes, "bc", 2));
    vx_host_osClose(in);
}

static void check_descriptors(void) {
    uint8_t bytes[16] = {0}, timeout[16] = {0};
    assert(vx_host_osSocketPair(bytes, 7) == (uint64_t)-EINVAL);
    assert(!vx_host_osSocketPair(bytes + 1, 8));
    int pair[2];
    memcpy(pair, bytes + 1, sizeof pair);
    assert(vx_host_osWrite(pair[0], bytes, 8, 1, UINT64_MAX) == (uint64_t)-EINVAL);
    assert(vx_host_osWrite(pair[0], bytes, 8, 1, 3) == 3);
    struct pollfd descriptor = {.fd = pair[1], .events = POLLIN};
    memcpy(bytes, &descriptor, sizeof descriptor);
    assert(vx_host_osPollMany(bytes, 8, 2, timeout, 16) == (uint64_t)-EINVAL);
    assert(vx_host_osPoll(bytes, 8, timeout, 16) == 1);
    assert(vx_host_osRead(pair[1], bytes, 8, 0, 3) == 3);
    assert(vx_host_osRead(pair[1], bytes, 8, 0, 3) == (uint64_t)-EAGAIN);
    assert(vx_host_osSetOption(pair[0], 1, UINT64_MAX, bytes, 4) == (uint64_t)-EINVAL);
    assert(vx_host_osSetOption(pair[0], 1, SO_REUSEADDR, bytes, 3) == (uint64_t)-EINVAL);
    assert(vx_host_osSocket(AF_INET, SOCK_DGRAM, IPPROTO_TCP) == (uint64_t)-EINVAL);
    assert(vx_host_osSocket(AF_INET, UINT64_C(1) << 32 | SOCK_STREAM, 0) == (uint64_t)-EINVAL);
    vx_host_osClose(pair[0]);
    vx_host_osClose(pair[1]);
}

int main(void) {
    check_text();
    check_decimal_slots();
    check_reductions();
    check_files();
    check_descriptors();
    puts("PASS x86-64 values, unaligned reductions, file and socket adapters");
}
