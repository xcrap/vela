// Compare the kernels for records of any layout and for one whole value with
// C models of the Vela code. The record kernel calls its model where it would
// call the Vela body. Each buffer ends at an unreadable page.
#include "row_model.h"

u64 kernel_rows(const char *, u64, u64, const void *, u64 *, u64 *, u64 *, u64 *);
u64 kernel_scan(const char *, u64, u64);
static u64 row_calls, table_calls;
enum { NAMES = 161, LAYOUT = 201 };

// The name of a key without its escapes, for names of ASCII bytes.
static int decoded(const char *s, u64 i, u64 end, char *name) {
    int n = 0;
    for (++i; i < end - 1; ++n) {
        unsigned char c = s[i++];
        if (c == '\\') {
            c = s[i++];
            const char *from = "bfnrt", *found = strchr(from, c);
            if (c == 'u') {
                u64 v = hex(s, i);
                i += 4;
                c = v < 128 ? v : 255;
            } else if (found) c = "\b\f\n\r\t"[found - from];
        }
        if (n > 99) return -1;
        name[n] = c;
    }
    return n;
}

// portableRecord and portableMixedRow from portable.vel.
u64 body_row(const char *doc, u64 start, u64 count, const void *fields, u64 *layout, u64 *row, u64 *out, u64 *cursor) {
    u64 base = cursor[0], n = LEN(doc), width = LEN(row), i;
    ++row_calls;
    if (base > LEN(out) || width > LEN(out) - base) return 0;
    i = skip(doc, start + 1);
    if (i < n && doc[i] == '}') ++i;
    else for (;;) {
        u64 key = i, column = 0;
        if (i >= n || doc[i] != '"' || !(i = string(doc, i))) return 0;
        char name[100];
        int size = decoded(doc, key, i, name);
        for (u64 j = 0; j < layout[NAMES - 1]; ++j)
            if ((u64)size == layout[NAMES + 5 * j] && !memcmp(name, layout + NAMES + 1 + 5 * j, size)) column = j + 1;
        i = skip(doc, i);
        if (i >= n || doc[i] != ':') return 0;
        i = skip(doc, i + 1);
        if (column) row[column - 1] = i;
        if (!(i = scan(doc, i, 3))) return 0;
        i = skip(doc, i);
        if (i >= n) return 0;
        if (doc[i] == '}') { ++i; break; }
        if (doc[i] != ',') return 0;
        i = skip(doc, i + 1);
    }
    for (u64 j = 0; j < width; ++j) {
        u64 v = row[j], value = v;
        if (j < count) {
            u64 end = v ? digits(doc, v) : 0;
            int whole = end > v && !strchr(".eE", at(doc, end)) && at(doc, end);
            value = 0;
            for (u64 k = v; whole && k < end; ++k) {
                unsigned d = doc[k] - '0';
                if (value > (~0ull - d) / 10) whole = 0;
                else value = value * 10 + d;
            }
            if (!whole) cursor[1] = 1, value = v;
        }
        out[base + j] = value;
        row[j] = 0;
    }
    cursor[0] = base + width;
    return i;
}
static u64 rows(const char *doc, u64 start, u64 count, const void *fields, u64 *layout, u64 *row, u64 *out, u64 *cursor) {
    u64 i = start, done = 0;
    for (u64 n = cursor[2]; n; --n) {
        if (i >= LEN(doc) || doc[i] != '{') return done;
        u64 end = body_row(doc, i, count, fields, layout, row, out, cursor);
        if (!end) return done;
        done = end;
        i = skip(doc, end);
        if (i >= LEN(doc) || doc[i] != ',') return done;
        i = skip(doc, i + 1);
    }
    return done;
}
u64 body_rows(const char *doc, u64 start, u64 count, const void *fields, u64 *layout, u64 *row, u64 *out, u64 *cursor) {
    ++table_calls;
    return rows(doc, start, count, fields, layout, row, out, cursor);
}

enum { TEXT = 24000 };
static char text[TEXT + 60000];
static char *docs, *layouts, *rowend, *outs, *cursors;
static u64 want_out[16384];

// The kernel lists the offsets in 4 blocks of 64 bytes, then in 8, 16 and
// 32. It gets more when fewer than four are left, often within a member.
// Compare the first records of text, from offset 16. With keep, the kernel
// has to read all of them itself. A register that it lost while it got more
// offsets often shows only as a record that it left to the Vela body.
enum use { KEEP, REJECT, EITHER };
static int window(const char *what, u64 place, int n, u64 count, u64 records, enum use use) {
    static const char *names[] = {"id", "b", "a-name-of-24-bytes-total", "a-name-of-32-bytes-with-its-ends"};
    enum { WIDTH = 4 };
    u64 *layout = words(layouts, LAYOUT), want_row[WIDTH], want_cursor[3], want = 0, got = 0;
    memset(layout, 0, LAYOUT * 8);
    layout[NAMES - 1] = WIDTH;
    for (int j = 0; j < WIDTH; ++j) {
        layout[NAMES + 5 * j] = strlen(names[j]);
        memcpy(layout + NAMES + 1 + 5 * j, names[j], strlen(names[j]));
    }
    char *doc = docs - n;
    ((u64 *)doc)[-1] = n;
    memcpy(doc, text, n);
    u64 *row = words(rowend, WIDTH), *out = words(outs, records * WIDTH), *cursor = words(cursors, 3);
    for (int pass = 0; pass < 2; ++pass) {
        kernel = pass;
        memset(row, 0, WIDTH * 8);
        memset(out, 0xff, records * WIDTH * 8);
        cursor[0] = cursor[1] = 0, cursor[2] = records;
        row_calls = table_calls = 0;
        if (!pass) {
            want = rows(doc, 16, count, NULL, layout, row, out, cursor);
            memcpy(want_out, out, records * WIDTH * 8);
            memcpy(want_row, row, WIDTH * 8);
            memcpy(want_cursor, cursor, 24);
        } else got = kernel_rows(doc, 16, count, NULL, layout, row, out, cursor);
    }
    int same = want == got && !memcmp(want_cursor, cursor, 24) && !memcmp(want_out, out, records * WIDTH * 8) && !memcmp(want_row, row, WIDTH * 8);
    int kept = !row_calls && !table_calls && want_cursor[0] == records * WIDTH;
    if (same && (use == EITHER || (use == KEEP ? kept : !want))) return 1;
    fprintf(stderr, "window case %s at %llu: %s, end %llu and %llu, %llu records through the Vela body\n", what, place,
        !same ? "another result" : use == KEEP ? "the kernel gave up" : "not rejected", want, got, row_calls + table_calls);
    fwrite(text, 1, n, stderr);
    return 0;
}

// When the kernel has listed a block, a scratch register holds a bit for each
// of its bytes that belongs to a number. Choose numbers for which that is the
// address of a later string, in case the register should still hold the start
// of this one. Going on behind the later string would lose the member "b".
static u64 addresses(void) {
    enum { CASES = 64, BLOCKS = 24 };
    for (int length = 0; length < CASES; ++length) {
        memset(text, ' ', 16);
        int n = 16 + sprintf(text + 16, "{\"id\":\"\\n\\n\\n%*s\\u0041\",\"b\":7,\"p\":[1,", 200 + length, "");
        while (n % 64 != 16) text[n++] = ' ';
        int last = n + 64 * BLOCKS, size = last;
        size += sprintf(text + last, "0],\"d\":\"x\",\"c\":1}");
        for (int k = 0; k < 40; ++k) size += sprintf(text + size, ",{\"id\":1}");
        u64 address = (u64)docs - size + last + strlen("0],\"d\":");
        for (; n < last; ++n) {
            u64 bits = address >> (n - 16) % 64;
            int after = n % 64 != 16 && text[n - 1] == '1';
            text[n] = bits & 1 ? '1' : n % 64 == 15 || (after && bits) ? ',' : ' ';
        }
        if (!window("of an address", length, size, 0, 1, KEEP)) return 0;
    }
    return CASES;
}

// The kernel holds one bit for each open container in a register, and leaves
// deeper values to the Vela body. Nest objects, arrays and both in turns
// with another member or element between the last closing brackets.
static u64 depths(void) {
    u64 cases = 0;
    for (int levels = 1; levels <= 130; ++levels) for (int kind = 0; kind < 4; ++kind) for (int left = 0; left < levels && left < 9; ++left) {
        memset(text, ' ', 16);
        int n = 16 + sprintf(text + 16, "{\"id\":7,\"p\":");
#define OBJECT(level) (kind < 2 ? kind : ((level) + kind) % 2)
        for (int k = 0; k < levels; ++k) n += sprintf(text + n, "%s", OBJECT(k) ? "{\"b\":" : "[");
        text[n++] = '1';
        for (int k = levels; k--;) {
            text[n++] = OBJECT(k) ? '}' : ']';
            if (k && k == left) n += sprintf(text + n, "%s", OBJECT(k - 1) ? ",\"b\":5" : ",5");
        }
        n += sprintf(text + n, ",\"c\":2},{\"b\":1,\"id\":8}");
        for (int k = 0; k < 40; ++k) n += sprintf(text + n, ",{\"id\":1}");
        if (!window("of containers", levels, n, 1, 2, levels <= 60 ? KEEP : EITHER)) return 0;
        ++cases;
    }
    return cases;
}

// Every byte in place of @, before and across the end of the first window.
static u64 bytes(void) {
    static const char *places[] = {
        "\"b\":\"@\"", "\"b\":\"\\@\"", "\"b\":\"\\n\\@ \"", "\"b\":\"\\n@\\n\"", "\"b\":\"\\u004@\"", "\"b\":1@", "\"b\":@1", "\"b\":@",
        "\"b\":1.5@", "\"b\":true@", "\"b\":\"x\"@", "\"b\"@:1", "@\"b\":1", "\"b@\":1", "\"b\":[1@]", "\"b\":[@1]", "\"b\":[]@", "\"b\":{}@", "\"b\":{@}",
    };
    u64 cases = 0;
    for (int place = 0; place < (int)(sizeof places / sizeof *places); ++place) for (int fill = 180; fill < 244; fill += 5) for (int byte = 0; byte < 256; ++byte) {
        memset(text, ' ', 16);
        int n = 16 + sprintf(text + 16, "{\"id\":7,\"p\":\"%*s\",", fill, "");
        int at = n + (int)(strchr(places[place], '@') - places[place]);
        n += sprintf(text + n, "%s,\"c\":2},{\"b\":1,\"id\":8}", places[place]);
        for (int k = 0; k < 40; ++k) n += sprintf(text + n, ",{\"id\":1}");
        text[at] = byte;
        if (!window(places[place], byte, n, 1, 2, EITHER)) return 0;
        ++cases;
    }
    return cases;
}

// Put each of these at every offset of the first window from 24, and across
// the end of the later ones, after one long string, many short values or
// whitespace.
static u64 windows(void) {
    static const char *kept[] = {
        // names
        "\"b\":5", "\"b\" :  5", "\"a-name-of-24-bytes-total\":5", "\"a-name-of-32-bytes-with-its-ends\" : 5",
        "\"a-name-of-32-bytes-with-its-end.\":5,\"b\":6",
        // strings
        "\"b\":\"\"", "\"b\": \"x\"", "\"b\":\"{\\\"b\\\":[1,2],}:\"", "\"b\"  :  \"a string, with: {all} [of] them\"  ",
        // escapes: after the opening quote, an escaped quote and other text
        "\"b\":\"\\n\"", "\"b\":\"\\n\\t\\r\\f\\b\\/\\\\\\\"\"", "\"b\":\"\\\"  \\\"\\n \\\"\\\\\"", "\"b\":\"one \\n two \\\\ three \\\"\"",
        // escapes that portableScan reads, first or after others
        "\"b\":\"\\u0041\"", "\"b\":\"\\n\\u00e9,\\n\"", "\"b\":\"\\n\\n\\n\\n\\n\\ud83c\\udf0a:\\\"\\n\\n\\n\\n\"", "\"b\":[\"\\\"\\u0041\",\"\\\\\\u0041\"]",
        // numbers and literals
        "\"b\":123", "\"b\":-0.5", "\"b\":12345678901234567890.25e-3", "\"b\": 1234567890123 ", "\"b\":true", "\"b\": null ",
        // nested values
        "\"b\":[]", "\"b\":{}", "\"b\": [ ] , \"c\" : { } ", "\"b\":[[1],{\"b\":2},[]]", "\"b\":{\"b\":[{\"c\":\"\\n\"}],\"id\":{}}", "\"b\":[[[[[[]]]]]]",
        "\"b\":{\"b\":{\"b\":{\"b\":{}}}}", "\"b\" : [ { \"b\" : [ 1 , \"\\\\\" ] } , 2 ]",
    };
    static const char *refused[] = {
        "\"b\":1 2", "\"b\":\"x\"0", "\"b\":\"x\" \"y\"", "\"b\":\"\\n\"0", "\"b\":\"\\n\"\\n", "\"b\":\"\\n\\q\"", "\"b\":\"\\n\\u0000\"",
        "\"b\":\"\\u0041\"0", "\"b\":\"\\u0041\x01\"", "\"b\":\"a\x01\"", "\"b\":[1}",
        "\"b\":{\"b\":1]", "\"b\":[]0", "\"b\":[] \\n", "\"b\":[1 2]", "\"b\"5", "\"b\"0:5", "0\"b\":5", "\"b\":01", "\"b\":1.",
    };
    enum { KEPT = sizeof kept / sizeof *kept, REFUSED = sizeof refused / sizeof *refused };
    u64 first = addresses(), deep = first ? depths() : 0, swept = deep ? bytes() : 0, cases = first + deep + swept;
    if (!swept) return 0;
    for (int token = 0; token < KEPT + REFUSED; ++token) for (int filler = 0; filler < 3; ++filler) {
        const char *put = token < KEPT ? kept[token] : refused[token - KEPT];
        int size = strlen(put), edges[] = {256, 768, 1792, 3840};
        for (int edge = 0; edge < 4; ++edge)
        for (int from = edge ? edges[edge] - size - 24 : 24; from < edges[edge] + 8; ++from) {
            memset(text, ' ', 16);
            int n = 16 + sprintf(text + 16, "{\"id\":7,\"p\":%s", filler == 0 ? "\"" : filler == 1 ? "[" : "");
            int fill = 16 + from - n - 2;
            if (filler == 0) memset(text + n, 'a', fill);
            else if (filler == 2) memset(text + n, ' ', fill);
            else for (int k = 0; k < fill; ++k) text[n + k] = (fill - k) % 2 || k == 0 ? '1' : ',';
            n += fill;
            n += sprintf(text + n, "%s,%s,\"c\":[1,2],\"d\":\"x\"}", filler == 0 ? "\"" : filler == 1 ? "]" : "0", put);
            n += sprintf(text + n, ",{\"b\":{\"id\":1},\"id\":8}, {\"id\":9}");
            // The last records go to the Vela body. Do not ask for those.
            for (int k = 0; k < 40; ++k) n += sprintf(text + n, ",{\"id\":1}");
            if (!window(put, from, n, 1, 3, token < KEPT ? KEEP : REJECT)) return 0;
            ++cases;
        }
    }
    return cases;
}

// Texts that break off in a record and go on with one byte, or two in turns,
// up to the unreadable page. A loop of the kernel that only such a byte can
// end, and not the end of the text, runs into the page. A crash names the
// case: 1000000 * start of the record + 1000 * byte + length, with 999 for
// all lengths from there.
static int tail(int start, int byte, int other, int length, int last) {
    static const char *starts[] = {
        "", "{", "{ ", "{\"b\"", "{\"b\" ", "{\"b\":", "{\"b\": ", "{\"b\":1,", "{\"b\":1, ", "{\"b",
        "{\"b\":1", "{\"b\":-", "{\"b\":1.", "{\"b\":1e", "{\"b\":12345678901", "{\"b\":t", "{\"b\":true",
        "{\"b\":\"", "{\"b\":\"x\"", "{\"b\":\"\\", "{\"b\":\"\\n", "{\"b\":\"\\u00", "{\"b\":\"\\u0041",
        "{\"b\":[", "{\"b\":[1", "{\"b\":[1,", "{\"b\":[]", "{\"b\":{", "{\"b\":{\"b\":", "{\"b\":{\"b\":1,", "{\"b\":{}",
        "{\"b\":1}", "{\"b\":1},", "{\"b\":1} ,",
    };
    if (start == sizeof starts / sizeof *starts) return 0;
    memset(text, ' ', 16);
    // The kernel takes only texts of 192 bytes from the first record on.
    int n = 16;
    for (int k = 0; k < 14; ++k) n += sprintf(text + n, "{\"id\":1,\"b\":2},");
    n += sprintf(text + n, "%s", starts[start]);
    for (int k = 0; k < length; ++k) text[n++] = k % 2 ? other : byte;
    if (last) text[n++] = last;
    current = start * 1000000ull + byte * 1000 + (length < 999 ? length : 999);
    return window("with a tail", current, n, 1, 20, EITHER) ? 1 : -1;
}
static u64 tails(void) {
    static const int others[] = {0, 1, ' ', '\n', '"', '\\', ',', ':', '[', '{', '0', 255}, ends[] = {'}', ']', '"', ',', ':', '0', 'x', '\\'};
    u64 cases = 0;
    for (int start = 0;; ++start) for (int byte = 0; byte < 256; ++byte) {
        int seen = 1;
        for (int length = 0; length <= 300 && seen > 0; ++length) seen = tail(start, byte, byte, length, 0), ++cases;
        if (!seen) return cases - 1;
        for (int length = 1000; length <= 64000 && seen > 0; length *= 8) seen = tail(start, byte, byte, length, 0), ++cases;
        // Every length again for a few values, in turns over the bytes.
        for (int length = byte % 12; length <= 300 && seen > 0; length += 12) {
            for (int k = 0; k < 12 && seen > 0; ++k) seen = tail(start, byte, others[k], length + k, 0), ++cases;
            for (int k = 0; k < 8 && seen > 0; ++k) seen = tail(start, byte, byte, length + k, ends[k]), ++cases;
        }
        if (seen < 0) return 0;
    }
}

int main(int argc, char **argv) {
    catch_crashes();
    u64 rounds = argc > 1 ? strtoull(argv[1], NULL, 10) : 1000, total = 0, slow = 0, refused = 0, scans = 0, whole = 0;
    u64 seed = argc > 2 ? strtoull(argv[2], NULL, 10) : 1;
    docs = region(8), layouts = region(1), rowend = region(1), outs = region(8), cursors = region(1);
    u64 want_row[40], want_cursor[3], crossed = windows(), ended = crossed ? tails() : 0;
    if (!ended) return 1;
    for (u64 round = 0; round < rounds; ++round) {
        current = round;
        kernel = 0;
        state = 0x9e3779b97f4a7c15ull * (round + 1) ^ seed * 0xd6e8feb86659fd93ull;
        rnd(2);
        // Requested names that differ little: in one byte, length or end.
        u64 *layout = words(layouts, LAYOUT);
        memset(layout, 0, LAYOUT * 8);
        u64 width = 1 + rnd(rnd(3) ? 3 : 8), count = rnd(width + 1);
        char names[8][40], alphabet = rnd(3) ? 26 : 2;
        for (u64 j = 0; j < width; ++j) {
            int size, again;
            do {
                size = 1 + rnd(rnd(3) ? 16 : 32);
                for (int i = 0; i < size; ++i) names[j][i] = 'a' + rnd(alphabet);
                names[j][size] = 0;
                if (j && rnd(2)) {
                    strcpy(names[j], names[j - 1]);
                    size = strlen(names[j]);
                    names[j][rnd(size)] = 'A' + rnd(26);
                }
                again = 0;
                for (u64 k = 0; k < j; ++k) again |= !strcmp(names[j], names[k]);
            } while (again);
            layout[NAMES + 5 * j] = size;
            memcpy(layout + NAMES + 1 + 5 * j, names[j], size);
        }
        layout[NAMES - 1] = width;
        // Records with their own members, order and spacing.
        int mode = rnd(4), odd = mode ? 20 + rnd(2000) : 0, records = 1 + rnd(rnd(6) ? 12 : 150), n = 16 + rnd(70);
        const char *gaps[] = {"", "", "", " ", "\n  ", "\r\n\t", "  ", "\n                                        "};
        int spaced = rnd(3);
        u64 start = n;
        int between = 0;
        memset(text, ' ', n);
        for (int r = 0; r < records && n < TEXT; ++r) {
#define GAP n += sprintf(text + n, "%s", spaced == 0 ? "" : spaced == 1 ? " " : gaps[rnd(8)])
            if (r) { if (!between || !rnd(r + 1)) between = n; if (spaced == 2) GAP; text[n++] = ','; GAP; }
            text[n++] = '{';
            int members = rnd(9), order[24], size = 0;
            for (u64 j = 0; j < width; ++j) if (j < count ? odd == 0 || rnd(odd) : rnd(4)) order[size++] = j;
            while (members--) order[size++] = rnd(40) ? 8 + rnd(4) : rnd(width);
            for (int k = size - 1; k > 0; --k) { int o = rnd(k + 1), t = order[k]; order[k] = order[o]; order[o] = t; }
            if (rnd(4) == 0) for (int k = 0; k < size; ++k) for (int l = k + 1; l < size; ++l) if (order[l] < order[k]) { int t = order[k]; order[k] = order[l]; order[l] = t; }
            for (int k = 0; k < size; ++k) {
                if (k) { if (spaced == 2) GAP; text[n++] = ','; }
                if (spaced) GAP;
                char key[80];
                int o = order[k];
                if (o < 8) strcpy(key, names[o]);
                else {
                    // Keys close to a requested name, and others.
                    strcpy(key, names[rnd(width)]);
                    int at = rnd(strlen(key) + 1);
                    if (o == 8) key[at ? at - 1 : 0] ^= 1;
                    else if (o == 9) key[at] = 0;
                    else if (o == 10) sprintf(key + strlen(key), "%c", (int)('a' + rnd(26)));
                    else for (at = rnd(30), key[at] = 0; at--;) key[at] = 'a' + rnd(26);
                }
                if (!rnd(300)) n += sprintf(text + n, "\"\\u%04x%s\"", key[0], key[0] ? key + 1 : "");
                else if (mode == 1 && !rnd(300)) n += sprintf(text + n, "%s", (const char *[]){"1", "true", "x", "", "-", "0\"a\"", "\"a\"0", "'a'", "[]", "\"a\" \"b\""}[rnd(10)]);
                else n += sprintf(text + n, "\"%s\"", key);
                if (spaced == 2) GAP;
                text[n++] = ':';
                if (spaced) GAP;
                int required = (u64)o < count && !(odd && !rnd(odd));
                n += value(text + n, required ? rnd(2) : odd && !rnd(odd) ? 8 : rnd(n < TEXT ? 8 : 7));
            }
            if (spaced == 2) GAP;
            text[n++] = '}';
        }
        n += sprintf(text + n, "%s", (const char *[]){"]", "", ",", "]}", ",{", " , 5"}[rnd(6)]);
        if (rnd(2)) for (int k = rnd(400); k; --k) text[n++] = ' ';
        if (mode == 3) for (int k = rnd(4); k && n > 40; --k) {
            int i = 16 + rnd(n - 16);
            if (rnd(2)) text[i] = "\",:{}[]0-.eE\\ \n\x01\xff"[rnd(18)];
            else n = i;
        }
        // A stray token beside a separator, where the kernel looks least.
        if (mode == 3 && n > 40 && rnd(2)) {
            const char *strays[] = {"0", " 0", "0 ", " 0 ", "\\n", " \\n", "\\\"", "\"x\"", " \"\" ", "true", " null ", "[", "]", "{", "}", "[]", "{}", ",", ":", " , ", "-", "\x01", "\\u0041", ":1"};
            const char *stray = strays[rnd(24)];
            int i = 16 + rnd(n - 16), size = strlen(stray);
            while (i < n && !strchr(",:{}[]", text[i])) ++i;
            i += rnd(2);
            if (i < n) {
                memmove(text + i + size, text + i, n - i);
                memcpy(text + i, stray, size);
                n += size;
            }
        }
        // The same between two records of a text without other faults.
        if (mode == 0 && between && !rnd(4)) {
            const char *strays[] = {"0", " 1", "2 ", "null", "\"x\"", "\\", "\\\"", ",", ":", "]", "}", "{}", "[]", "\x01"};
            const char *stray = strays[rnd(14)];
            int i = between, size = strlen(stray);
            if (rnd(2)) while (text[i] != ',') ++i;
            i += rnd(2) && text[i] == ',';
            memmove(text + i + size, text + i, n - i);
            memcpy(text + i, stray, size);
            n += size;
        }
        // Arguments that portableRecords would never pass.
        u64 outlen = rnd(4) ? records * width : rnd(records * width + 2), base = rnd(4) ? 0 : rnd(outlen + 1);
        u64 limit = rnd(3) ? round % 2 ? 4096 : ~0ull : rnd(6), rowlen = width, dirty = 0, hostile = mode == 2 ? rnd(12) : 99;
        if (hostile == 0) start = rnd(n + 9);
        if (hostile == 1) layout[NAMES - 1] = rnd(3) ? rnd(2) ? 0 : 9 + rnd(~0ull) : (rowlen = 9);
        if (hostile == 2) layout[NAMES + 5 * rnd(width)] = rnd(2) ? 0 : 33 + rnd(rnd(2) ? 8 : 1 << 20);
        if (hostile == 3) base = outlen + 1 + rnd(9);
        if (hostile == 4) rowlen = rnd(width);
        if (hostile == 5) dirty = 1 + rnd(1000);
        if (hostile == 6) start = ~rnd(1000);
        // Hostile names stay inside their words in the model only if short.
        if (hostile == 1 || hostile == 2 || hostile == 4) limit = 0;

        char *doc = docs - n;
        ((u64 *)doc)[-1] = n;
        memcpy(doc, text, n);
        u64 *row = words(rowend, rowlen), *out = words(outs, outlen), *cursor = words(cursors, 3);
        u64 want = 0, got = 0;
        for (int pass = 0; pass < 2; ++pass) {
            kernel = pass;
            for (u64 i = 0; i < rowlen; ++i) row[i] = dirty;
            for (u64 i = 0; i < outlen; ++i) out[i] = ~i;
            cursor[0] = base, cursor[1] = 0, cursor[2] = limit;
            row_calls = table_calls = 0;
            if (!pass) {
                want = rows(doc, start, count, NULL, layout, row, out, cursor);
                memcpy(want_out, out, outlen * 8);
                memcpy(want_row, row, rowlen * 8);
                memcpy(want_cursor, cursor, 24);
            } else {
                got = kernel_rows(doc, start, count, NULL, layout, row, out, cursor);
                refused += table_calls;
                if (!table_calls) slow += row_calls;
            }
        }
        // The Vela body has to get all of these itself.
        int refuse = hostile == 1 || hostile == 2 || hostile == 3 || hostile == 5 || (hostile == 4 && rowlen != width) || (hostile == 6 && start >= (u64)n);
        if (refuse && table_calls != 1) {
            fprintf(stderr, "round %llu: the kernel took hostile arguments of kind %llu\n", round, hostile);
            return 1;
        }
        // A rejected record may leave part of itself in row.
        if (want != got || memcmp(want_cursor, cursor, 24) || memcmp(want_out, out, outlen * 8) || memcmp(want_row, row, rowlen * 8)) {
            fprintf(stderr, "round %llu: end %llu and %llu, cursor %llu %llu and %llu %llu, count %llu, width %llu, limit %llu, hostile %llu\n",
                round, want, got, want_cursor[0], want_cursor[1], cursor[0], cursor[1], count, width, limit, hostile);
            fwrite(text, 1, n, stderr); // may hold a zero byte
            return 1;
        }
        if (rowlen && want) total += (want_cursor[0] - base) / width;

        // One value, from any byte of the same text and some containers.
        for (int k = 0; k < 24; ++k) {
            u64 i = k ? rnd(n + (rnd(20) ? 0 : 40)) : start, depth = rnd(4) ? 1 + rnd(4) : rnd(140);
            if (rnd(3) && i < (u64)n) while (i && !strchr("\"{[", doc[i])) --i;
            kernel = 0;
            u64 want = body_scan(doc, i, depth);
            kernel = 1;
            u64 got = kernel_scan(doc, i, depth);
            if (want != got) {
                fprintf(stderr, "round %llu: value at %llu, depth %llu, ends at %llu and %llu\n", round, i, depth, want, got);
                fwrite(text, 1, n, stderr);
                return 1;
            }
            ++scans;
            whole += want != 0;
        }
    }
    printf("%llu rows, %llu through the single-row body, %llu calls refused, %llu values, %llu of them whole, %llu window cases, %llu tails\n", total, slow, refused, scans, whole, crossed, ended);
}
