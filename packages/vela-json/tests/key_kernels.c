// Compare the key kernel with a byte-at-a-time reference. The text and the
// name end at, or begin after, a protected page. key_kernels.py links this
// file with the assembly and provides k_keyMatches.
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef uint8_t u8;
typedef uint64_t u64;

u64 k_keyMatches(const u8 *, u64, u64, const u8 *);

enum { ROOM = 1 << 16 };
static u64 delegated;
static u64 state = 0x9e3779b97f4a7c15;
static u64 rnd(u64 n) {
    state ^= state << 13;
    state ^= state >> 7;
    state ^= state << 17;
    return (state >> 11) % n;
}

static u8 *guarded(void) {
    size_t page = sysconf(_SC_PAGESIZE);
    u8 *p = mmap(NULL, ROOM + 2 * page, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
    assert(p != MAP_FAILED && !mprotect(p + page, ROOM, PROT_READ | PROT_WRITE));
    return p + page;
}

// Place a value with its length in the word before it.
static u8 *value(u8 *area, int low, const u8 *bytes, u64 n) {
    u8 *p = low ? area + 8 : area + ROOM - n;
    memcpy(p - 8, &n, 8);
    memcpy(p, bytes, n);
    return p;
}

static u64 length(const u8 *p) {
    u64 n;
    memcpy(&n, p - 8, 8);
    return n;
}

static u64 reference(const u8 *s, u64 start, u64 end, const u8 *key) {
    if (end <= start || end > length(s) || end - start < 2) return 0;
    u64 n = end - start - 2, m = length(key);
    if (n < m) return 0;
    for (u64 i = 0; i < n; ++i)
        // A decoder decides here. Any answer that depends on the arguments
        // shows whether the kernel asked for it.
        if (s[start + 1 + i] == '\\') return n == m ? 0 : (start ^ end ^ m) & 1;
    return n == m && !memcmp(s + start + 1, key, n);
}

u64 body_keyMatches(const u8 *s, u64 start, u64 end, const u8 *key) {
    ++delegated;
    return reference(s, start, end, key);
}

static void check(const u8 *s, u64 start, u64 end, const u8 *key) {
    u64 got = k_keyMatches(s, start, end, key), want = reference(s, start, end, key);
    if (got != want) {
        printf("start %llu end %llu of %llu, name %llu bytes: %llu, expected %llu\n", start, end, length(s),
               length(key), got, want);
        exit(1);
    }
}

int main(void) {
    u8 *texts = guarded(), *names = guarded();
    static u8 bytes[4096], name[4096];
    u64 matches = 0;
    for (u64 n = 0; n <= 130; ++n)
        for (u64 before = 0; before < 18; ++before)
            for (u64 after = 0; after < 18; ++after) {
                for (u64 i = 0; i < sizeof bytes; ++i) do bytes[i] = (u8)(1 + rnd(255)); while (bytes[i] == '\\');
                u64 start = before, end = before + n + 2, total = end + after;
                bytes[start] = bytes[end - 1] = '"';
                memcpy(name, bytes + start + 1, n);
                // The same bytes, one changed byte, a backslash in both or
                // outside the key, and names of other lengths.
                for (int kind = 0; kind < 7; ++kind) {
                    static u8 text[4096];
                    memcpy(text, bytes, total);
                    u64 m = n, at = n ? rnd(n) : 0;
                    if (kind == 1 && n) text[start + 1 + at] ^= 1 << rnd(8);
                    if (kind == 2 && n) text[start + 1 + at] = name[at] = '\\';
                    if (kind == 3) m = n ? rnd(n) : 0;
                    if (kind == 4) m = n + 1 + rnd(20);
                    if (kind == 5 && n) { m = rnd(n); text[start + 1 + at] = '\\'; }
                    if (kind == 6) { if (before) text[start - 1] = '\\'; if (after) text[end] = '\\'; if (n) m = n - 1; }
                    const u8 *s = value(texts, kind & 1, text, total), *key = value(names, after & 1, name, m);
                    check(s, start, end, key);
                    matches += reference(s, start, end, key);
                    memcpy(name, bytes + start + 1, n);
                }
            }
    assert(matches > 1000);
    // Offsets that no token has.
    const u8 *s = value(texts, 0, bytes, 40), *key = value(names, 0, bytes, 0);
    const u64 wild[] = {0, 1, 2, 3, 38, 39, 40, 41, 42, 1ull << 63, ~0ull - 1, ~0ull};
    for (int i = 0; i < 12; ++i)
        for (int j = 0; j < 12; ++j)
            for (u64 m = 0; m < 41; m += 5) check(s, wild[i], wild[j], value(names, 0, bytes, m));
    // A plain longer key away from the end never needs the body.
    delegated = 0;
    for (u64 n = 1; n < 100; ++n) {
        memset(bytes, 'x', 200);
        s = value(texts, 0, bytes, 200);
        check(s, 3, 5 + n, key = value(names, 0, bytes, n / 2));
    }
    assert(delegated == 0);
    puts("ok");
    return 0;
}
