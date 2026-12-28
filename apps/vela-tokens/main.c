#include "../input.h"
#include <inttypes.h>
#include <json-c/json.h>
#include <limits.h>

static bool accumulate(struct json_object *row, const char *key, uint64_t *total) {
    struct json_object *n;
    if (!json_object_object_get_ex(row, key, &n) || !json_object_is_type(n, json_type_int) ||
        json_object_get_int64(n) < 0) return false;
    return !__builtin_add_overflow(*total, json_object_get_uint64(n), total);
}

static bool summarize(struct json_object *doc) {
    struct json_object *entries;
    if (!json_object_is_type(doc, json_type_object) ||
        !json_object_object_get_ex(doc, "entries", &entries) ||
        !json_object_is_type(entries, json_type_array)) return false;
    size_t count = json_object_array_length(entries);
    uint64_t messages = 0, tokens = 0, micros = 0;
    for (size_t i = 0; i < count; ++i) {
        struct json_object *row = json_object_array_get_idx(entries, i), *price;
        if (!json_object_is_type(row, json_type_object) ||
            !accumulate(row, "input", &tokens) || !accumulate(row, "output", &tokens) ||
            !accumulate(row, "cacheRead", &tokens) || !accumulate(row, "cacheWrite", &tokens) ||
            !accumulate(row, "messageCount", &messages) ||
            !json_object_object_get_ex(row, "cost", &price) ||
            !(json_object_is_type(price, json_type_double) || json_object_is_type(price, json_type_int)))
            return false;
        double cost = json_object_get_double(price);
        if (!(cost >= 0.0 && cost <= 1000000.0)) return false;
        uint64_t amount = (uint64_t)(cost * 1000000.0 + 0.5);
        if (__builtin_add_overflow(micros, amount, &micros)) return false;
    }
    printf("models %zu\nmessages %" PRIu64 "\ntokens %" PRIu64 "\ncost_usd %" PRIu64 ".%06" PRIu64 "\n",
           count, messages, tokens, micros / 1000000, micros % 1000000);
    return true;
}

int main(int argc, char **argv) {
    size_t n;
    char *data = read_text(argc, argv, &n);
    if (!data) return 1;
    struct json_tokener *parser = json_tokener_new_ex(128);
    if (!parser || n >= INT_MAX) {
        if (parser) json_tokener_free(parser);
        free(data);
        return 1;
    }
    json_tokener_set_flags(parser, JSON_TOKENER_STRICT);
    struct json_object *doc = json_tokener_parse_ex(parser, data, (int)n + 1);
    bool ok = json_tokener_get_error(parser) == json_tokener_success && summarize(doc);
    if (!ok) fputs("invalid token report\n", stderr);
    json_object_put(doc);
    json_tokener_free(parser);
    free(data);
    return !ok;
}
