// Run the JSON stream kernels on a stack at a known address, with the text at
// every byte beside it and 2^32 bytes below and above it. A kernel that
// compares half of an address takes its own frame for the text there. The
// stack holds digits or minus signs, so that such a mistake gives another
// number. probe.c keeps texts and stacks far apart and cannot show it.
// differential.py links this to the objects of its probe.
//
// Without an argument, compare with the Vela bodies. With one, the kernels
// have a trap in stream_number_near: check for each text which of its two
// places is reached.
#include <inttypes.h>
#include <setjmp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef uint64_t u64;
typedef uint8_t u8;
typedef struct { const char *name, *layout; int results, hooked; } Entry;
#include "table.h" // ENTRIES, generated from the table in differential.py
typedef u64 (*Caller)(const void *, const u64 *, u64 *);
u64 k_call(const void *, const u64 *, u64 *);
u64 v_call(const void *, const u64 *, u64 *);
extern const void *const k_table[], *const v_table[];
static const Entry entries[] = { ENTRIES };
u64 call_on(const void *fn, const u64 *args, u64 *result, Caller call, void *top);
__asm__(".text\n"
        ".p2align 2\n"
        ".globl _call_on\n"
        "_call_on:\n"
        "    stp x29, x30, [sp, #-16]!\n"
        "    mov x29, sp\n"
        "    mov sp, x4\n"
        "    blr x3\n"
        "    mov sp, x29\n"
        "    ldp x29, x30, [sp], #16\n"
        "    ret\n");

// The frame of a stream kernel has about 9 KB. FRAME covers it, and AROUND is
// what can be used on either side of each place.
enum { FRAME = 1 << 14, AROUND = 1 << 18, ROOM = 300, TRAP = 1248 };
static const int64_t HALF = (int64_t)1 << 32;
static u8 *top; // of the stack for the kernels
static u8 fill[FRAME];
static u64 calls, accepted;
static const char *nowName, *nowText;
static int64_t nowPlace;
static sigjmp_buf escape;
static volatile int trapped;
static int wanted; // whether a trap is part of the test

static void on_signal(int sig, siginfo_t *info, void *context) {
    uint32_t code = 0;
    if (sig == SIGTRAP) memcpy(&code, (void *)((ucontext_t *)context)->uc_mcontext->__ss.__pc, 4);
    int number = (int)(code >> 5 & 0xffff) - TRAP;
    if (wanted && (code & 0xffe0001f) == 0xd4200000 && (number == 0 || number == 1)) {
        trapped = number;
        siglongjmp(escape, 1);
    }
    printf("signal %d at %p: %s, text at %+" PRId64 " from the stack: %.60s\n", sig, info->si_addr, nowName, nowPlace, nowText);
    fflush(stdout);
    _exit(4);
}
static void fill_with(const char *two) { for (size_t i = 0; i < FRAME; i++) fill[i] = (u8)two[i & 1]; }

// The state, then the three columns, each behind its length.
static u64 words[2][4][ROOM + 2], view[2][3];
static void arguments(int f, int bytes, u8 *at, size_t n, u64 start, u64 checked, u64 more, u64 *args) {
    memset(words[f], 0x5a, sizeof words[f]);
    u64 *first = words[f][0] + 1;
    first[-1] = bytes ? 17 : 16;
    memset(first, 0, 17 * 8);
    first[0] = start;
    first[14] = more;
    if (bytes) first[16] = checked;
    args[0] = (u64)at;
    args[1] = (u64)first;
    for (int k = 0; k < 3; k++) {
        words[f][1 + k][0] = ROOM;
        args[2 + k] = (u64)(words[f][1 + k] + 1);
    }
    if (bytes) {
        u64 set[3] = {n, (u64)at, (u64)at};
        memcpy(view[f], set, sizeof set);
        args[0] = (u64)(view[f] + 1) | 1ull << 63;
    }
}
static void put(u8 *at, const char *text, size_t n) {
    u64 length = n;
    memcpy(at - 8, &length, 8);
    memcpy(at, text, n);
}
// Run one text in both forms. Stop at the first difference.
static void compare(int e, int64_t place, const char *text, u64 checked, u64 more) {
    size_t n = strlen(text);
    u8 *at = top + place;
    int bytes = strstr(entries[e].name, "Bytes") != NULL;
    u64 args[2][8] = {{0}}, result[2][2] = {{0}}, changed = 0;
    nowName = entries[e].name, nowText = text, nowPlace = place;
    memcpy(top - FRAME, fill, FRAME);
    put(at, text, n);
    for (int f = 0; f < 2; f++) arguments(f, bytes, at, n, 0, checked, more, args[f]);
    changed = call_on(k_table[e], args[0], result[0], k_call, top);
    v_call(v_table[e], args[1], result[1]);
    calls++;
    accepted += result[1][0] != 0;
    int same = !changed && result[0][0] == result[1][0] && !memcmp(words[0][0], words[1][0], 18 * 8) && !memcmp(at, text, n);
    for (int k = 0; same && k < 3; k++) {
        // What lies behind the used part of a column is of no interest.
        u64 used = words[1][0][1 + 10 + k];
        same = !memcmp(words[0][1 + k], words[1][1 + k], 8 * ((used < ROOM ? used : ROOM) + 1));
    }
    if (same) return;
    printf("different: %s, text at %+" PRId64 " from the stack, %zu bytes, %" PRIu64 " checked, more %" PRIu64 ": %.60s\n"
           "  kernel %" PRIu64 " at %" PRIu64 ", Vela body %" PRIu64 " at %" PRIu64 ", first number %#" PRIx64 " and %#" PRIx64 ", registers %#" PRIx64 "\n",
           nowName, place, n, checked, more, text, result[0][0], words[0][0][1], result[1][0], words[1][0][1], words[0][3][1], words[1][3][1], changed);
    exit(1);
}

static int places(void) {
    static const char *const texts[] = {"48213", "0.1", "-7", "1e5", " 12", "[48213]", "[0.1]", "[-7,1.5]", "[ 3]", "[[5]]", "[\"a\",1]", "01", "[01]", "1x", "[2"};
    // Above 176 bytes the kernel reads the text itself and makes no copy.
    static char longer[2][700];
    strcpy(longer[0], "[48213");
    while (strlen(longer[0]) < 180) strcat(longer[0], ",1,\"b\",22");
    strcpy(longer[1], "[7.25");
    while (strlen(longer[1]) < 600) strcat(longer[1], ",1,\"b\",22");
    for (int i = 0; i < 2; i++) strcat(longer[i], "]");
    for (size_t e = 0; e < sizeof entries / sizeof *entries; e++) {
        const char *name = entries[e].name;
        if (strcmp(name, "portableStream") && strcmp(name, "portableStreamBytes") && strcmp(name, "streamBytes")) continue;
        int counts = !strcmp(name, "streamBytes");
        // Directly above the stack and far below the frame. A sign that is read
        // from the frame would belong to no number of the text.
        fill_with("--");
        for (int64_t at = 8; at < 1024; at++) for (int below = 0; below < 2; below++) {
            int64_t place = below ? at - 200000 : at;
            for (size_t i = 0; i < sizeof texts / sizeof *texts; i++) {
                compare((int)e, place, texts[i], 0, 0);
                if (counts) compare((int)e, place, texts[i], strlen(texts[i]), 0);
            }
            for (int i = 0; i < 2; i++) compare((int)e, place, longer[i], 0, 0);
        }
        // 2^32 bytes from each byte of the frame, with a digit at even and then
        // at odd addresses.
        for (int odd = 0; odd < 2; odd++) {
            fill_with(odd ? ",7" : "7,");
            for (int64_t at = -FRAME; at < 0; at++) for (int i = 0; i < 2; i++) {
                compare((int)e, at - HALF, longer[i], 0, at % 4 == 0);
                compare((int)e, at + HALF, longer[i], 0, at % 4 == 0);
            }
        }
    }
    printf("calls=%" PRIu64 " accepted=%" PRIu64 "\n", calls, accepted);
    return 0;
}

static int taken(void) {
    // The place in the kernel: 0 for a number that is the whole document, 1
    // for the first item of the outer array, -1 for a text that has neither.
    static const struct { const char *text; u64 start; int place; } rows[] = {
        {"48213", 0, 0}, {"0.1", 0, 0}, {"-7", 0, 0}, {"1e5", 0, 0}, {"\"ab\",48213", 5, 0},
        {"[48213]", 0, 1}, {"[0.1]", 0, 1}, {"[-7,1.5]", 0, 1}, {"[1e5]", 0, 1}, {"\"ab\",[48213]", 5, 1},
        {"true", 0, -1}, {"\"7\"", 0, -1}, {"[\"7\"]", 0, -1}, {"[true,7]", 0, -1}, {"{\"k\":7}", 0, -1},
    };
    int wrong = 0;
    wanted = 1;
    fill_with("--");
    for (size_t e = 0; e < sizeof entries / sizeof *entries; e++) {
        const char *name = entries[e].name;
        if (strcmp(name, "portableStream") && strcmp(name, "portableStreamBytes") && strcmp(name, "streamBytes")) continue;
        for (size_t i = 0; i < sizeof rows / sizeof *rows; i++) {
            size_t n = strlen(rows[i].text);
            u64 args[8] = {0}, result[2] = {0};
            u8 *at = top - 200000;
            nowName = name, nowText = rows[i].text, nowPlace = -200000;
            memcpy(top - FRAME, fill, FRAME);
            put(at, rows[i].text, n);
            arguments(0, strstr(name, "Bytes") != NULL, at, n, rows[i].start, 0, 0, args);
            trapped = -1;
            if (!sigsetjmp(escape, 1)) call_on(k_table[e], args, result, k_call, top);
            calls++;
            if (trapped == rows[i].place) continue;
            printf("shortcut: %s reached %d and not %d with %s\n", name, trapped, rows[i].place, rows[i].text);
            wrong++;
        }
    }
    printf("calls=%" PRIu64 " wrong=%d\n", calls, wrong);
    return wrong != 0 || !calls;
}

int main(int argc, char **argv) {
    (void)argv;
    u8 *all = mmap(NULL, (size_t)(4 * HALF), PROT_NONE, MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, -1, 0);
    if (all == MAP_FAILED) return perror("mmap"), 3;
    top = all + 2 * HALF;
    for (int k = -1; k <= 1; k++) if (mprotect(top + k * HALF - AROUND, 2 * AROUND, PROT_READ | PROT_WRITE)) return perror("mprotect"), 3;
    struct sigaction action = {.sa_sigaction = on_signal, .sa_flags = SA_SIGINFO};
    int list[] = {SIGSEGV, SIGBUS, SIGILL, SIGTRAP};
    for (int i = 0; i < 4; i++) sigaction(list[i], &action, NULL);
    return argc > 1 ? taken() : places();
}
