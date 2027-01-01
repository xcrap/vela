// Independent reference for matrix_test.py. It shares no code with the Vela
// program and never uses float arithmetic: each operation runs in double and is
// then rounded to float. That gives the correctly rounded float result for one
// addition or multiplication, because 53 bits are more than twice 24 plus two.
//
//     oracle PATH ELEMENTS ROWS INNER COLS
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static FILE *file;

static float rounded(double x) { volatile float y = (float)x; return y; }

static uint32_t draw(uint64_t *state) {
    unsigned __int128 wide = (unsigned __int128)*state * 6364136223846793005u;
    *state = (uint64_t)wide + 1442695040888963407u;
    return (uint32_t)(*state >> 32);
}

static float *numbers(uint64_t seed, size_t n) {
    float *p = calloc(n + 1, sizeof *p);
    for (size_t i = 0; i < n; i++) {
        int sixteen = (int)((draw(&seed) >> 8) & 0xffff);
        p[i] = (float)(sixteen - 32768) / 4096.0f;
    }
    return p;
}

static uint32_t *words(uint64_t seed, size_t n) {
    uint32_t *p = calloc(n + 1, sizeof *p);
    for (size_t i = 0; i < n; i++) p[i] = draw(&seed);
    return p;
}

static void put(const void *p, size_t n) {
    if (fwrite(p, 4, n, file) != n) { perror("write"); exit(1); }
}

int main(int argc, char **argv) {
    if (argc != 6) return 2;
    file = fopen(argv[1], "wb");
    if (!file) { perror(argv[1]); return 1; }
    size_t elements = strtoull(argv[2], 0, 10), rows = strtoull(argv[3], 0, 10);
    size_t inner = strtoull(argv[4], 0, 10), cols = strtoull(argv[5], 0, 10);

    float *x = numbers(1, elements), *y = numbers(2, elements);
    float *each = calloc(elements + 1, sizeof *each);
    for (size_t i = 0; i < elements; i++) each[i] = rounded((double)x[i] * y[i]);
    put(each, elements);
    const float k = 1.7f;
    for (size_t i = 0; i < elements; i++)
        y[i] = rounded((double)rounded((double)k * x[i]) + y[i]);
    put(y, elements);
    const uint32_t unusual[] = {0x00000001, 0x807fffff, 0x7fc01234, 0x80000000, 0x7f800000, 0x00800000};
    for (size_t i = 0; i < 6 && i < elements; i++) memcpy(x + i, unusual + i, 4);
    for (size_t i = 0; i < elements; i++) each[i] = rounded((double)x[i] * y[i]);
    put(each, elements);

    float *a = numbers(3, rows * inner), *b = numbers(4, inner * cols), *v = numbers(5, inner);
    float *moved = calloc(rows + 1, sizeof *moved);
    for (size_t j = 0; j < inner; j++) // column by column
        for (size_t i = 0; i < rows; i++)
            moved[i] = rounded((double)moved[i] + rounded((double)a[i * inner + j] * v[j]));
    put(moved, rows);
    float *out = calloc(rows * cols + 1, sizeof *out);
    for (size_t j = 0; j < inner; j++) // one outer product at a time
        for (size_t i = 0; i < rows; i++)
            for (size_t c = 0; c < cols; c++)
                out[i * cols + c] = rounded((double)out[i * cols + c] +
                                            rounded((double)a[i * inner + j] * b[j * cols + c]));
    put(out, rows * cols);
    float *turned = calloc(rows * inner + 1, sizeof *turned);
    for (size_t i = 0; i < rows; i++)
        for (size_t j = 0; j < inner; j++) turned[j * rows + i] = a[i * inner + j];
    put(turned, rows * inner);

    uint32_t *left = words(6, rows * inner), *right = words(7, inner * cols);
    for (size_t i = 0; i < rows; i++)
        for (size_t c = 0; c < cols; c++) {
            uint64_t sum = 0;
            for (size_t j = inner; j-- > 0;) // backwards, reduced at the end
                sum += (uint64_t)left[i * inner + j] * right[j * cols + c] % 4294967296u;
            uint32_t word = (uint32_t)(sum % 4294967296u);
            put(&word, 1);
        }

    // The parts that results.vel passes as views, element by element.
    x = numbers(1, elements);
    y = numbers(2, elements);
    size_t skip = elements < 3 ? elements : 3;
    for (size_t i = 0; i + skip < elements; i++) {
        float one = rounded((double)x[i + skip] * y[i + skip / 2]);
        put(&one, 1);
    }
    put(out + (rows ? cols : 0), rows ? (rows - 1) * cols : 0); // the product without its first row
    v = numbers(5, inner + 1);
    for (size_t i = 1; i < rows; i++) {
        float sum = 0;
        for (size_t j = 0; j < inner; j++) sum = rounded((double)sum + rounded((double)a[i * inner + j] * v[j + 1]));
        put(&sum, 1);
    }
    return fclose(file) != 0;
}
