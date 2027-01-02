// Compare the block masks for \uXXXX in stream.s with a byte by byte model.
//
// new_block runs the loop body for text with many codes on 64 bytes, old_block
// the ordinary one for text with escapes. Both have to leave the same state,
// and the same offsets except for the codes that the model says can be left
// out. Each part prints how many blocks it compared and how many codes it
// left out.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// All ones in inside after an unclosed quote, 1 in escaped after a backslash,
// bit 63 of after if the last byte belongs to a value.
struct state { uint64_t inside, escaped, after; };
struct result { uint64_t offsets, left_out, escapes, count; };
extern void new_block(const uint8_t *, struct state *, struct result *);
extern void old_block(const uint8_t *, struct state *, struct result *);

static uint64_t blocks, left_out;

static int hex(uint8_t c) {
    return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;
}

static uint64_t model(const uint8_t *text, struct state state) {
    int inside = state.inside != 0, escaped = state.escaped != 0, first = inside;
    uint64_t good = 0;
    for (int at = 0; at < 64; at++) {
        uint8_t c = text[at];
        int start = c == '\\' || (c < 32 && c != '\t' && c != '\n' && c != '\r');
        if (escaped) { escaped = 0; continue; }
        if (c == '"') first = inside = !inside;
        if (!start) continue;
        escaped = 1;
        if (!inside) continue;
        int was_first = first;
        first = 0;
        if (at == 63 || text[at + 1] != 'u') continue;
        int code = 0, simple = 1;
        for (int k = at + 2; k < at + 6 && k < 64; k++) {
            if (hex(text[k]) < 0) return 0;     // all escapes of this block stay
            code = code * 16 + hex(text[k]);
            simple &= text[k] == '0' || text[k] == '5';
        }
        if (c == '\\' && !was_first && at + 5 < 64 && !simple && (code < 0xd800 || code > 0xdfff)) good |= 1ull << at;
    }
    return good;
}

static void compare(const uint8_t *text, struct state state) {
    struct state new_state = state, old_state = state;
    struct result new, old;
    new_block(text, &new_state, &new);
    old_block(text, &old_state, &old);
    uint64_t good = model(text, state);
    if (new.left_out != good || new.offsets != (old.offsets & ~good) || (good & ~old.offsets) || new.count != (uint64_t)__builtin_popcountll(good)
        || new.escapes != old.escapes || memcmp(&new_state, &old_state, sizeof state)) {
        printf("different: inside %d escaped %d after %d, left out %016llx not %016llx, offsets %016llx from %016llx, ", state.inside != 0, state.escaped != 0,
               state.after != 0, (long long)new.left_out, (long long)good, (long long)new.offsets, (long long)old.offsets);
        for (int at = 0; at < 64; at++) printf(text[at] > 32 && text[at] < 127 ? "%c" : "<%02x>", text[at]);
        printf("\n");
        exit(1);
    }
    blocks++;
    left_out += __builtin_popcountll(good);
}

static void states(const uint8_t *text) {
    for (int k = 0; k < 8; k++) compare(text, (struct state){-(uint64_t)(k & 1), k >> 1 & 1, (uint64_t)(k >> 2) << 63});
}

static void done(const char *part) {
    printf("%s %llu %llu\n", part, (long long)blocks, (long long)left_out);
    blocks = left_out = 0;
}

int main(void) {
    // Every code at every place of a block, as the first escape and behind
    // another one, in small and large digits.
    for (int code = 0; code < 0x10000; code++) {
        char text[2][7];
        snprintf(text[0], 7, "\\u%04x", code);
        snprintf(text[1], 7, "\\u%04X", code);
        for (int at = 0; at < 64; at++)
            for (int k = 0; k < 4; k++) {
                uint8_t block[80];
                memset(block, 'a', sizeof block);
                if (k & 1 && at > 1) memcpy(block + (code & 1 ? 0 : at - 2), "\\n", 2);
                memcpy(block + at, text[k >> 1], 6);
                compare(block, (struct state){-1, 0, 0});
            }
    }
    done("codes");

    // Every byte as the backslash, the u and each digit of a code.
    for (int byte = 0; byte < 256; byte++)
        for (int place = 0; place < 6; place++)
            for (int at = 0; at < 64; at++) {
                uint8_t block[80];
                memset(block, 'a', sizeof block);
                for (int k = at % 6; k < 64; k += 6) memcpy(block + k, "\\u4fA9", 6);
                if (at < 6) memset(block, ' ', at);
                block[at + place] = (uint8_t)byte;
                states(block);
            }
    done("bytes");

    // Any three parts in a row, at every place.
    static const char *parts[] = {"", "a", "\"", "\",\"", "\\n", "\\\"", "\\\\", "\\u0431", "\\uFfFf", "\\ud83d", "\\uDE00", "\\u0000", "\\u12g4", "\\u", "\t", "\x01", "\x1fu0041", "12"};
    enum { PARTS = sizeof parts / sizeof *parts };
    for (int pick = 0; pick < PARTS * PARTS * PARTS; pick++) {
        char row[32] = "";
        for (int k = 0, rest = pick; k < 3; k++, rest /= PARTS) strcat(row, parts[rest % PARTS]);
        for (int at = 0; at < 64; at++) {
            uint8_t block[112];
            memset(block, 'a', sizeof block);
            if (at >= 6) memcpy(block + (at - 6) * (pick & 1), "\\u0431", 6);
            memcpy(block + at, row, strlen(row));
            states(block);
        }
    }
    done("parts");

    // Blocks full of random parts.
    srand48(1);
    for (int round = 0; round < 1000000; round++) {
        uint8_t block[80];
        for (int at = 0; at < 64;) {
            const char *part = parts[round % 3 ? lrand48() % PARTS : lrand48() % 12];
            size_t size = strlen(part);
            memcpy(block + at, part, size);
            at += (int)size;
        }
        states(block);
    }
    done("blocks");
}
