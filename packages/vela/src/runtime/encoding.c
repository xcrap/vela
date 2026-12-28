// Escaping is byte-oriented. Unicode bytes are copied verbatim.
// The caller reserves at least 6*n + 2 bytes. The end pointer excludes any NUL.
static char *vx_escape_into(char *out, const char *text, size_t n, int html) {
    if (!html) *out++ = '"';
    for (size_t i = 0; i < n; i++) {
        unsigned char c = text[i];
        if (html) {
            const char *rep = NULL;
            switch (c) {
                case '&': rep = "&amp;"; break;
                case '<': rep = "&lt;"; break;
                case '>': rep = "&gt;"; break;
                case '"': rep = "&quot;"; break;
                case 39: rep = "&#39;"; break;
            }
            if (rep) { size_t len = strlen(rep); memcpy(out, rep, len); out += len; }
            else *out++ = c;
        } else if (c < 32) {
            static const char digits[] = "0123456789abcdef";
            memcpy(out, "\\u00", 4);
            out[4] = digits[c >> 4]; out[5] = digits[c & 15];
            out += 6;
        } else {
            if (c == '"' || c == '\\') *out++ = '\\';
            *out++ = c;
        }
    }
    if (!html) *out++ = '"';
    return out;
}

static const char *vx_escape(const char *text, size_t n, int html) {
    if (n > (PTRDIFF_MAX - 20) / 6) vx_oom();
    char *s = vx_alloc(n * 6 + 2);
    char *out = vx_escape_into(s, text, n, html);
    *out = 0;
    ((uint64_t *)s)[-1] = out - s;
    return s;
}
const char *vx_quote(const char *text) { return vx_escape(text, vx_len(text), 0); }
const char *vx_html(const char *text) { return vx_escape(text, vx_len(text), 1); }

static int vx_hex4(const char *s) {
    int v = 0;
    for (int i = 0; i < 4; i++) {
        unsigned char c = s[i];
        if (c >= '0' && c <= '9') v = v * 16 + c - '0';
        else if ((c | 32) >= 'a' && (c | 32) <= 'f') v = v * 16 + (c | 32) - 'a' + 10;
        else return -1;
    }
    return v;
}

// Decode one quoted token. The recursive syntax parser lives in std/json.vel.
vx_result vx_unquote(const char *s) {
    size_t n = vx_len(s);
    if (n < 2 || s[0] != '"' || s[n - 1] != '"') return vx_error("expected a JSON string");
    char *data = vx_alloc(n - 2), *out = data;
    for (size_t i = 1; i < n - 1; i++) {
        unsigned char c = s[i];
        if (c == '"' || c < 32) goto invalid;
        if (c != '\\') { *out++ = c; continue; }
        if (++i >= n - 1) goto invalid;
        switch (s[i]) {
            case '"': case '\\': case '/': *out++ = s[i]; break;
            case 'b': *out++ = '\b'; break;
            case 'f': *out++ = '\f'; break;
            case 'n': *out++ = '\n'; break;
            case 'r': *out++ = '\r'; break;
            case 't': *out++ = '\t'; break;
            case 'u': {
                if (n - i < 6) goto invalid;
                int cp = vx_hex4(s + i + 1);
                i += 4;
                if (cp <= 0) goto invalid;
                if (cp >= 0xd800 && cp <= 0xdbff) {
                    if (n - i < 8 || s[i+1] != '\\' || s[i+2] != 'u') goto invalid;
                    int lo = vx_hex4(s + i + 3);
                    if (lo < 0xdc00 || lo > 0xdfff) goto invalid;
                    cp = 0x10000 + ((cp - 0xd800) << 10) + lo - 0xdc00;
                    i += 6;
                } else if (cp >= 0xdc00 && cp <= 0xdfff) goto invalid;
                if (cp < 128) { *out++ = cp; break; }
                if (cp < 2048) *out++ = 0xc0 | (cp >> 6);
                else {
                    if (cp < 65536) *out++ = 0xe0 | (cp >> 12);
                    else {
                        *out++ = 0xf0 | (cp >> 18);
                        *out++ = 0x80 | ((cp >> 12) & 63);
                    }
                    *out++ = 0x80 | ((cp >> 6) & 63);
                }
                *out++ = 0x80 | (cp & 63);
                break;
            }
            default: goto invalid;
        }
    }
    *out = 0;
    ((uint64_t *)data)[-1] = out - data;
    return (vx_result){ data, VX_EMPTY };
invalid:
    free(data - 16);
    return vx_error("invalid JSON escape or unsupported NUL");
}
