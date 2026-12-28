#include "vela.h"
#include <curl/curl.h>
#include <string.h>

typedef struct {
    uint8_t *out;
    size_t capacity, used;
    int overflow;
} sink;

static size_t receive(char *chunk, size_t width, size_t count, void *context) {
    sink *s = context;
    if (width && count > (s->capacity - s->used) / width) {
        s->overflow = 1;
        return CURL_WRITEFUNC_ERROR;
    }
    size_t n = count * width;
    if (n) memcpy(s->out + s->used, chunk, n);
    s->used += n;
    return n;
}

// vx_ok("", 0) and vx_error both leave the unused value word empty.
static vx_count error(const char *msg) {
    return (vx_count){0, vx_error(msg).error};
}

// Each call owns a fresh easy handle. No pooled connection can silently
// override the requested protocol. A failed transfer can leave a partial
// response, so only consume the buffer after a successful checked return.
vx_count vx_ext_fetch(const char *url, const char *version, const char *ca,
                      uint8_t *out, uint64_t capacity) {
    long requested, expected;
    if (!strcmp(version, "1.1")) {
        requested = expected = CURL_HTTP_VERSION_1_1;
    } else if (!strcmp(version, "2")) {
        requested = CURL_HTTP_VERSION_2TLS;
        expected = CURL_HTTP_VERSION_2_0;
    } else if (!strcmp(version, "3")) {
        requested = CURL_HTTP_VERSION_3ONLY;
        expected = CURL_HTTP_VERSION_3;
    } else {
        return error("expected HTTP version 1.1, 2 or 3");
    }
    if (strncmp(url, "https://", 8)) return error("expected an https:// URL");
    CURL *curl = curl_easy_init();
    if (!curl) return error("cannot initialize libcurl");
    sink data = {out, capacity, 0, 0};
    long status = 0, negotiated = 0;
    CURLcode rc;

#define CHECK(call) do { rc = (call); if (rc != CURLE_OK) goto done; } while (0)
    CHECK(curl_easy_setopt(curl, CURLOPT_PROTOCOLS_STR, "https"));
    CHECK(curl_easy_setopt(curl, CURLOPT_URL, url));
    CHECK(curl_easy_setopt(curl, CURLOPT_PROXY, ""));
    CHECK(curl_easy_setopt(curl, CURLOPT_DISALLOW_USERNAME_IN_URL, 1L));
    CHECK(curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 1L));
    CHECK(curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 2L));
    CHECK(curl_easy_setopt(curl, CURLOPT_SSL_ENABLE_ALPN, 1L));
    CHECK(curl_easy_setopt(curl, CURLOPT_HTTP_VERSION, requested));
    if (*ca) CHECK(curl_easy_setopt(curl, CURLOPT_CAINFO, ca));
    CHECK(curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT_MS, 3000L));
    CHECK(curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, 8000L));
    CHECK(curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, receive));
    CHECK(curl_easy_setopt(curl, CURLOPT_WRITEDATA, &data));
    CHECK(curl_easy_perform(curl));
    CHECK(curl_easy_getinfo(curl, CURLINFO_HTTP_VERSION, &negotiated));
    CHECK(curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &status));
#undef CHECK
done:
    curl_easy_cleanup(curl);
    if (data.overflow) return error("response exceeds buffer capacity");
    if (rc != CURLE_OK) return error(curl_easy_strerror(rc));
    if (negotiated != expected) return error("negotiated HTTP version mismatch");
    if (status < 200 || status >= 300) return error("expected successful HTTP status");
    return (vx_count){data.used, vx_ok("", 0).error};
}
