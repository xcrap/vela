#include "../input.h"

int main(int argc, char **argv) {
    size_t n;
    char *data = read_text(argc, argv, &n);
    if (!data) return 1;
    size_t lines = 0, words = 0;
    bool inside = false;
    for (size_t i = 0; i < n; ++i) {
        unsigned char b = data[i];
        lines += b == '\n';
        bool word = !(b == ' ' || (b >= 9 && b <= 13));
        words += word && !inside;
        inside = word;
    }
    printf("lines %zu\nwords %zu\nbytes %zu\n", lines, words, n);
    free(data);
    return 0;
}
