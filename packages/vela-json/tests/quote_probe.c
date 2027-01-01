// Drive the Apple Silicon JSON output kernels with the Vela ABI. Every source
// and destination ends at an inaccessible page. A delegated call lands in
// the functions below, which stand for the ordinary Vela bodies.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef struct { uint64_t count, capacity; uint8_t *data; } Vector;

uint64_t json_size(const uint8_t *s);
const uint8_t *json_encode(const uint8_t *s, uint64_t size, uint8_t *out);
uint64_t json_run(Vector *out, const uint8_t *s, uint64_t start);
uint64_t json_append(Vector *out, const uint8_t *s);
uint64_t json_range(Vector *out, const uint8_t *s, uint64_t start, uint64_t end);
uint64_t json_compact(Vector *out, const uint8_t *s, uint64_t start, uint64_t end);

static const void *delegated[3];
static int delegations;

uint64_t body_append(Vector *out, const uint8_t *s) {
    delegated[0] = out;
    delegated[1] = s;
    delegations++;
    return 0;
}

const uint8_t *body_encode(const uint8_t *s, uint64_t size, uint8_t *out) {
    delegated[0] = s;
    delegated[1] = (const void *)size;
    delegated[2] = out;
    delegations++;
    return NULL;
}

enum { DELEGATED = 12345 };
uint64_t body_range(Vector *out, const uint8_t *s, uint64_t start, uint64_t end) {
    (void)out, (void)s, (void)start, (void)end;
    delegations++;
    return DELEGATED;
}

#define CHECK(ok) do { if (!(ok)) { \
    fprintf(stderr, "line %d: %s (length %llu, align %llu, case %llu)\n", __LINE__, #ok, \
            (unsigned long long)length, (unsigned long long)align, (unsigned long long)tests); \
    exit(1); } } while (0)

enum { AREA = 1 << 22 };
static uint64_t length, align, tests;
static uint8_t *source_start, *source_end, *target_end;
// Put the string against the page before it instead of the one after it.
static int leading;
static uint8_t text[AREA], want[6 * AREA + 2];

static uint8_t *guarded(size_t n) {
    size_t page = (size_t)getpagesize();
    n = (n + page - 1) / page * page;
    uint8_t *p = mmap(NULL, n + 2 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (p == MAP_FAILED || mprotect(p, page, PROT_NONE) || mprotect(p + page + n, page, PROT_NONE)) exit(2);
    return p + page + n;
}

// A plain byte loop, independent of the kernel's tables.
static uint64_t encode(const uint8_t *s, uint64_t n, uint8_t *out) {
    uint8_t *p = out;
    *p++ = '"';
    for (uint64_t i = 0; i < n; i++) {
        if (s[i] < 32) {
            memcpy(p, "\\u00", 4);
            p[4] = (uint8_t)('0' + s[i] / 16);
            p[5] = (uint8_t)"0123456789abcdef"[s[i] % 16];
            p += 6;
        } else {
            if (s[i] == '"' || s[i] == '\\') *p++ = '\\';
            *p++ = s[i];
        }
    }
    *p++ = '"';
    return (uint64_t)(p - out);
}

// Leave align bytes between the last byte and the inaccessible page. Only
// the length word separates a leading string from the other one.
static const uint8_t *place(uint64_t n) {
    uint8_t *s = leading ? source_start + 8 : source_end - align - n;
    memcpy(s - 8, &n, 8);
    memcpy(s, text, n);
    memset(s + n, '"', align);
    return s;
}

static void vector(Vector *v, uint64_t count, uint64_t spare) {
    *v = (Vector){count, count + spare, target_end - count - spare};
    memset(v->data, 0xa5, count + spare);
}

static void kept(const Vector *v, uint64_t count) {
    for (uint64_t i = 0; i < count; i++) CHECK(v->data[i] == 0xa5);
}

static void check(void) {
    tests++;
    leading = tests & 1;
    const uint8_t *s = place(length);
    uint64_t size = encode(text, length, want);
    CHECK(json_size(s) == size);

    // The exact encoder. Its buffer has 16 spare bytes.
    uint64_t room = size + 16;
    uint8_t *out = target_end - room;
    memcpy(out - 8, &room, 8);
    delegations = 0;
    CHECK(json_encode(s, size, out) == out && delegations == 0);
    memcpy(&room, out - 8, 8);
    CHECK(room == size && !memcmp(out, want, size) && out[size] == 0);
    // A smaller buffer is never touched.
    for (uint64_t spare = 0; spare < 16; spare += 15) {
        room = size + spare;
        out = target_end - room;
        memcpy(out - 8, &room, 8);
        memset(out, 0xa5, room);
        delegations = 0;
        CHECK(json_encode(s, size, out) == NULL && delegations == 1);
        CHECK(delegated[0] == s && delegated[1] == (void *)size && delegated[2] == out);
        for (uint64_t i = 0; i < room; i++) CHECK(out[i] == 0xa5);
    }

    // Any other size is refused, whatever the buffer. The guard page and
    // the bytes before the buffer catch a store outside it.
    for (uint64_t k = 0; k < 24; k++) {
        static const uint64_t rooms[] = {0, 1, 15, 16, 17, 40};
        uint64_t claims[] = {0, size - 1, size + 1, UINT64_MAX, UINT64_MAX - 15, UINT64_MAX - 16 - k};
        room = k < 12 ? rooms[k % 6] : size + rooms[k % 6];
        uint64_t claim = claims[(k * 5 + length) % 6];
        out = target_end - room;
        memset(out - 72, 0xa5, 64 + 8);
        memcpy(out - 8, &room, 8);
        delegations = 0;
        CHECK(json_encode(s, claim, out) == NULL && delegations == 1);
        CHECK(delegated[0] == s && delegated[1] == (void *)claim && delegated[2] == out);
        CHECK(!memcmp(out - 8, &room, 8));
        for (int i = 9; i <= 72; i++) CHECK(out[-i] == 0xa5);
    }
    CHECK(!memcmp(s, text, length));

    Vector v;
    static const uint64_t spares[] = {0, 1, 15, 16, 127, 128, 129, 143, 200, 256};
    for (uint64_t k = 0; k < 20; k++) {
        uint64_t spare = k < 10 ? spares[k] : size + spares[k - 10];
        uint64_t count = k & 1 ? 37 : 0;
        vector(&v, count, spare);
        delegations = 0;
        json_append(&v, s);
        if (delegations) {
            // Allowed only if the text and a last whole vector do not fit.
            CHECK(delegations == 1 && spare < size + 16 && v.count == count);
            CHECK(delegated[0] == &v && delegated[1] == s);
        } else {
            CHECK(v.count == count + size && size <= spare && !memcmp(v.data + count, want, size));
        }
        kept(&v, count);

        // A run may stop anywhere, but only between whole escapes.
        vector(&v, count, spare);
        uint64_t start = k == 19 ? UINT64_MAX : length / 3 * (k % 4);
        uint64_t end = json_run(&v, s, start);
        uint64_t from = start < length ? start : length;
        CHECK(end >= from && end <= length);
        if (end < length) CHECK(v.capacity - v.count < 64);
        uint64_t part = encode(text + from, end - from, want) - 2;
        CHECK(v.count == count + part && v.count <= v.capacity);
        CHECK(!memcmp(v.data + count, want + 1, part));
        kept(&v, count);
        encode(text, length, want);
    }
}

static uint64_t state = 0x9e3779b97f4a7c15;
static uint64_t next(uint64_t n) {
    state ^= state << 13;
    state ^= state >> 7;
    state ^= state << 17;
    return state % n;
}

static const uint64_t INSIDE = 1ull << 63;

// Drop bytes up to the space outside strings, one byte at a time.
static uint64_t compact(uint64_t at, uint64_t end, uint8_t *out) {
    int inside = at >> 63, escaped = 0;
    uint64_t n = 0;
    for (uint64_t i = at & ~INSIDE; i < end; i++) {
        uint8_t c = text[i];
        if (inside || c > ' ') out[n++] = c;
        if (escaped) escaped = 0;
        else if (c == '\\') escaped = 1;
        else if (c == '"') inside = !inside;
    }
    return n;
}

// Both raw copies for one range and one amount of room. Stop anywhere,
// resume with a fresh vector and compare the concatenation.
static void copies(uint64_t start, uint64_t end, uint64_t inside, uint64_t spare, uint64_t count) {
    tests++;
    leading = next(2);
    const uint8_t *s = place(length);
    Vector v;
    vector(&v, count, spare);
    delegations = 0;
    uint64_t n = end - start, fit = n < spare ? n : spare;
    CHECK(json_range(&v, s, start, end) == start + fit && !delegations);
    CHECK(v.count == count + fit && !memcmp(v.data + count, text + start, fit));
    for (uint64_t i = fit; i < spare; i++) CHECK(v.data[count + i] == 0xa5);
    kept(&v, count);

    uint64_t at = start | inside, size = compact(at, end, want), done = 0;
    for (int turn = 0; ; turn++) {
        vector(&v, count, turn ? spare + 64 : spare);
        uint64_t to = json_compact(&v, s, at, end);
        if (length < 64) {
            CHECK(to == DELEGATED && delegations == 1 && v.count == count);
            return;
        }
        CHECK(!delegations);
        kept(&v, count);
        CHECK(v.count >= count && v.count <= v.capacity && v.count - count <= size - done);
        CHECK(!memcmp(v.data + count, want + done, v.count - count));
        done += v.count - count;
        if (to == end) break;
        // Stop only for lack of room, and make progress with enough of it.
        CHECK(v.capacity - v.count < 65 && (to & ~INSIDE) < end);
        CHECK(!turn || (to & ~INSIDE) > (at & ~INSIDE));
        at = to;
    }
    CHECK(done == size);
    CHECK(!memcmp(s, text, length));
}

// Arguments outside the string go to the Vela bodies, which trap.
static void refused(uint64_t start, uint64_t end) {
    const uint8_t *s = place(length);
    Vector v;
    vector(&v, 3, 100);
    for (int kind = 0; kind < 2; kind++) {
        delegations = 0;
        uint64_t to = kind ? json_range(&v, s, start, end) : json_compact(&v, s, start, end);
        CHECK(to == DELEGATED && delegations == 1 && v.count == 3);
        for (int i = 0; i < 103; i++) CHECK(v.data[i] == 0xa5);
    }
}

int main(void) {
    source_end = guarded(AREA + 64);
    source_start = source_end - (AREA + 64 + (uint64_t)getpagesize() - 1) / (uint64_t)getpagesize() * (uint64_t)getpagesize();
    target_end = guarded(6 * AREA + 1024);

    // Every byte value at every position of every short length.
    for (length = 0; length <= 100; length++) {
        for (align = 0; align < 16; align++) {
            memset(text, 'a', length);
            check();
            for (uint64_t at = 0; at < length; at++) {
                // All 256 values for one alignment, boundary values otherwise.
                static const uint8_t edge[] = {1, 10, 31, 32, 33, 34, 35, 91, 92, 93, 127, 128, 162, 220, 255};
                if (align && at % 7 != align % 7) continue;
                uint64_t values = align ? sizeof edge : 256;
                for (uint64_t k = 0; k < values; k++) {
                    text[at] = align ? edge[k] : (uint8_t)k;
                    check();
                }
                text[at] = 'a';
            }
        }
    }
    // Uniform and mixed densities, including text made only of escapes.
    static const uint8_t special[] = {'"', '\\', 1, 9, 10, 13, 31};
    for (int i = 0; i < 60000; i++) {
        align = next(16);
        length = next(i % 8 ? 200 : 3000);
        uint64_t density = 1 + next(40), kinds = next(3);
        for (uint64_t at = 0; at < length; at++) {
            text[at] = next(density) ? (uint8_t)(32 + next(224)) : special[kinds ? next(kinds == 1 ? 2 : 7) : 2 + next(5)];
        }
        check();
    }
    for (int kind = 0; kind < 4; kind++) {
        align = (uint64_t)kind;
        length = AREA - 77 * (uint64_t)kind;
        for (uint64_t at = 0; at < length; at++) {
            text[at] = kind == 0 ? 'x' : kind == 1 ? 7 : kind == 2 ? '"' : (uint8_t)next(256);
        }
        check();
    }

    // Raw copies. Mostly structure, then mostly text, then only escapes.
    static const char *const alphabets[] = {"  \n\n\t{}[]:,12\"\"a\\", "abcdefgh ijk\"", "\\\\\\\" ", " ", "x"};
    for (length = 0; length <= 200; length++) {
        for (uint64_t start = 0; start <= length; start += 1 + length / 16) {
            align = (length + start) % 16;
            for (uint64_t at = 0; at < length; at++) text[at] = (uint8_t)alphabets[0][next(18)];
            for (uint64_t end = start; end <= length; end += 1 + next(5)) {
                copies(start, end, next(2) ? INSIDE : 0, next(300), next(40));
            }
            refused(start, length + 1 + next(70));
            refused(length + 1, length);
            refused(start, UINT64_MAX - next(70));
            refused(INSIDE - 1 - next(70), length);
            if (length) refused(length, length - 1);
        }
    }
    for (int i = 0; i < 200000; i++) {
        align = next(16);
        length = next(i % 8 ? 300 : 4000);
        const char *alphabet = alphabets[next(5)];
        uint64_t kinds = strlen(alphabet), start = next(length + 1), end = start + next(length - start + 1);
        if (next(2)) start = 0, end = length;
        for (uint64_t at = 0; at < length; at++) text[at] = (uint8_t)alphabet[next(kinds)];
        copies(start, end, next(4) ? 0 : INSIDE, next(2) ? end - start + 64 : next(length + 100), next(40));
    }
    printf("%llu cases\n", (unsigned long long)tests);
    return 0;
}
