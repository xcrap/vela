// Standalone correctness checks for the hosted x86-64 ABI. Compile with
// cc -O3 -fno-strict-aliasing -fsanitize=address,undefined on Linux.
#define VX_NO_MAIN
#include "../src/core.c"
#include <assert.h>
#include <inttypes.h>

static void check_numbers(uint64_t word) {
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

static void check_reductions(void) {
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
    check_reductions();
    check_files();
    check_descriptors();
    puts("PASS x86-64 values, unaligned reductions, file and socket adapters");
}
