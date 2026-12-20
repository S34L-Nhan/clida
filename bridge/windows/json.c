/* See json.h. Every read checks the end of the input; every node and string lives in an arena of
 * blocks freed with the document. */

#include "json.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_DEPTH 32
#define BLOCK 16384

typedef struct block {
    struct block *next;
    size_t used, cap;
    /* data follows */
} block;

struct jdoc {
    block *blocks;
    jval root;
};

static void *arena(jdoc *doc, size_t size) {
    size = (size + 15) & ~(size_t)15;
    block *b = doc->blocks;
    if (!b || b->cap - b->used < size) {
        size_t cap = size > BLOCK ? size : BLOCK;
        b = malloc(sizeof(block) + cap);
        if (!b) return NULL;
        b->next = doc->blocks;
        b->used = 0;
        b->cap = cap;
        doc->blocks = b;
    }
    void *p = (char *)(b + 1) + b->used;
    b->used += size;
    return p;
}

typedef struct {
    const char *p, *end;
    jdoc *doc;
    int depth;
} parser;

static void skip_ws(parser *ps) {
    while (ps->p < ps->end && (*ps->p == ' ' || *ps->p == '\t' || *ps->p == '\n' || *ps->p == '\r')) ps->p++;
}

static int literal(parser *ps, const char *word) {
    size_t n = strlen(word);
    if ((size_t)(ps->end - ps->p) < n || memcmp(ps->p, word, n) != 0) return 0;
    ps->p += n;
    return 1;
}

static int hex4(const char *p, unsigned *out) {
    unsigned v = 0;
    for (int i = 0; i < 4; i++) {
        char c = p[i];
        v <<= 4;
        if (c >= '0' && c <= '9') v |= (unsigned)(c - '0');
        else if (c >= 'a' && c <= 'f') v |= (unsigned)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') v |= (unsigned)(c - 'A' + 10);
        else return 0;
    }
    *out = v;
    return 1;
}

static size_t utf8(unsigned cp, char *out) {
    if (cp < 0x80) { out[0] = (char)cp; return 1; }
    if (cp < 0x800) { out[0] = (char)(0xC0 | (cp >> 6)); out[1] = (char)(0x80 | (cp & 0x3F)); return 2; }
    if (cp < 0x10000) {
        out[0] = (char)(0xE0 | (cp >> 12)); out[1] = (char)(0x80 | ((cp >> 6) & 0x3F)); out[2] = (char)(0x80 | (cp & 0x3F));
        return 3;
    }
    out[0] = (char)(0xF0 | (cp >> 18)); out[1] = (char)(0x80 | ((cp >> 12) & 0x3F));
    out[2] = (char)(0x80 | ((cp >> 6) & 0x3F)); out[3] = (char)(0x80 | (cp & 0x3F));
    return 4;
}

/* A string at ps->p (the opening quote): unescaped into the arena. Unescaping never makes it longer. */
static int parse_string(parser *ps, const char **out, size_t *len) {
    if (ps->p >= ps->end || *ps->p != '"') return 0;
    const char *start = ++ps->p;
    const char *q = start;
    while (q < ps->end && *q != '"') {
        if ((unsigned char)*q < 0x20) return 0;
        if (*q == '\\') q++;
        q++;
    }
    if (q >= ps->end) return 0;
    char *buf = arena(ps->doc, (size_t)(q - start) + 1);
    if (!buf) return 0;
    size_t n = 0;
    const char *p = start;
    while (p < q) {
        if (*p != '\\') { buf[n++] = *p++; continue; }
        p++;
        if (p >= q) return 0;
        char c = *p++;
        switch (c) {
            case '"': buf[n++] = '"'; break;
            case '\\': buf[n++] = '\\'; break;
            case '/': buf[n++] = '/'; break;
            case 'b': buf[n++] = '\b'; break;
            case 'f': buf[n++] = '\f'; break;
            case 'n': buf[n++] = '\n'; break;
            case 'r': buf[n++] = '\r'; break;
            case 't': buf[n++] = '\t'; break;
            case 'u': {
                unsigned cp, lo;
                if (q - p < 4 || !hex4(p, &cp)) return 0;
                p += 4;
                if (cp >= 0xD800 && cp <= 0xDBFF) {
                    /* A high surrogate needs its low one: \uD83D\uDE00. */
                    if (q - p < 6 || p[0] != '\\' || p[1] != 'u' || !hex4(p + 2, &lo) || lo < 0xDC00 || lo > 0xDFFF) return 0;
                    p += 6;
                    cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                } else if (cp >= 0xDC00 && cp <= 0xDFFF) {
                    return 0;
                }
                /* \u escapes take 6 bytes and at most 4 in UTF-8 (12 for a pair): the buffer holds them. */
                n += utf8(cp, buf + n);
                break;
            }
            default:
                return 0;
        }
    }
    buf[n] = '\0';
    ps->p = q + 1;
    *out = buf;
    *len = n;
    return 1;
}

static int parse_number(parser *ps, double *out) {
    const char *s = ps->p;
    const char *p = s;
    if (p < ps->end && *p == '-') p++;
    if (p >= ps->end) return 0;
    if (*p == '0') p++;
    else if (*p >= '1' && *p <= '9') while (p < ps->end && *p >= '0' && *p <= '9') p++;
    else return 0;
    if (p < ps->end && *p == '.') {
        p++;
        if (p >= ps->end || *p < '0' || *p > '9') return 0;
        while (p < ps->end && *p >= '0' && *p <= '9') p++;
    }
    if (p < ps->end && (*p == 'e' || *p == 'E')) {
        p++;
        if (p < ps->end && (*p == '+' || *p == '-')) p++;
        if (p >= ps->end || *p < '0' || *p > '9') return 0;
        while (p < ps->end && *p >= '0' && *p <= '9') p++;
    }
    char tmp[64];
    size_t n = (size_t)(p - s);
    if (n >= sizeof tmp) return 0;
    memcpy(tmp, s, n);
    tmp[n] = '\0';
    *out = strtod(tmp, NULL);
    ps->p = p;
    return 1;
}

static int parse_value(parser *ps, jval *v);

/* The members of an array or object, gathered in a growing list, then moved into the arena. */
static int parse_container(parser *ps, jval *v, int object) {
    char close = object ? '}' : ']';
    ps->p++;
    if (++ps->depth > MAX_DEPTH) return 0;
    size_t cap = 8, count = 0;
    jval *items = malloc(cap * sizeof *items);
    const char **keys = object ? malloc(cap * sizeof *keys) : NULL;
    int ok = items && (!object || keys);
    skip_ws(ps);
    if (ok && ps->p < ps->end && *ps->p == close) {
        ps->p++;
    } else {
        while (ok) {
            if (count == cap) {
                cap *= 2;
                jval *more = realloc(items, cap * sizeof *items);
                if (!more) { ok = 0; break; }
                items = more;
                if (object) {
                    const char **morek = realloc(keys, cap * sizeof *keys);
                    if (!morek) { ok = 0; break; }
                    keys = morek;
                }
            }
            skip_ws(ps);
            if (object) {
                size_t klen;
                if (!parse_string(ps, &keys[count], &klen)) { ok = 0; break; }
                skip_ws(ps);
                if (ps->p >= ps->end || *ps->p != ':') { ok = 0; break; }
                ps->p++;
            }
            if (!parse_value(ps, &items[count])) { ok = 0; break; }
            count++;
            skip_ws(ps);
            if (ps->p >= ps->end) { ok = 0; break; }
            if (*ps->p == ',') { ps->p++; continue; }
            if (*ps->p == close) { ps->p++; break; }
            ok = 0;
        }
    }
    if (ok) {
        v->type = object ? J_OBJ : J_ARR;
        v->count = count;
        v->items = count ? arena(ps->doc, count * sizeof *items) : NULL;
        v->keys = object && count ? arena(ps->doc, count * sizeof *keys) : NULL;
        if (count && (!v->items || (object && !v->keys))) ok = 0;
        else if (count) {
            memcpy(v->items, items, count * sizeof *items);
            if (object) memcpy((void *)v->keys, keys, count * sizeof *keys);
        }
    }
    free(items);
    free((void *)keys);
    ps->depth--;
    return ok;
}

static int parse_value(parser *ps, jval *v) {
    memset(v, 0, sizeof *v);
    skip_ws(ps);
    if (ps->p >= ps->end) return 0;
    switch (*ps->p) {
        case '{': return parse_container(ps, v, 1);
        case '[': return parse_container(ps, v, 0);
        case '"': v->type = J_STR; return parse_string(ps, &v->str, &v->len);
        case 't': v->type = J_BOOL; v->boolean = 1; return literal(ps, "true");
        case 'f': v->type = J_BOOL; return literal(ps, "false");
        case 'n': v->type = J_NULL; return literal(ps, "null");
        default: v->type = J_NUM; return parse_number(ps, &v->num);
    }
}

jdoc *json_parse(const char *text, size_t len) {
    if (!text) return NULL;
    jdoc *doc = calloc(1, sizeof *doc);
    if (!doc) return NULL;
    parser ps = { text, text + len, doc, 0 };
    if (!parse_value(&ps, &doc->root)) {
        json_free(doc);
        return NULL;
    }
    skip_ws(&ps);
    if (ps.p != ps.end) {
        json_free(doc);
        return NULL;
    }
    return doc;
}

void json_free(jdoc *doc) {
    if (!doc) return;
    for (block *b = doc->blocks; b;) {
        block *next = b->next;
        free(b);
        b = next;
    }
    free(doc);
}

const jval *json_root(const jdoc *doc) {
    return doc ? &doc->root : NULL;
}

const jval *json_get(const jval *v, const char *key) {
    if (!v || v->type != J_OBJ) return NULL;
    for (size_t i = v->count; i-- > 0;) /* the last of a key said twice counts, as in Python */
        if (strcmp(v->keys[i], key) == 0) return &v->items[i];
    return NULL;
}

const char *json_str(const jval *v) {
    return v && v->type == J_STR ? v->str : NULL;
}

int json_int(const jval *v, long long *out) {
    if (!v || v->type != J_NUM) return 0;
    double d = v->num;
    if (!(d >= -9007199254740992.0 && d <= 9007199254740992.0)) return 0;
    long long n = (long long)d;
    if ((double)n != d) return 0;
    *out = n;
    return 1;
}

/* -- UTF-8 --------------------------------------------------------------------------------- */

size_t utf8_char(const char *p, size_t avail) {
    const unsigned char *s = (const unsigned char *)p;
    if (!avail) return 0;
    if (s[0] < 0x80) return 1;
    /* The second byte's range per lead byte (RFC 3629): no overlong forms, no surrogates, no more than U+10FFFF. */
    unsigned char lo = 0x80, hi = 0xBF;
    size_t n;
    if (s[0] >= 0xC2 && s[0] <= 0xDF) n = 2;
    else if (s[0] >= 0xE0 && s[0] <= 0xEF) {
        n = 3;
        if (s[0] == 0xE0) lo = 0xA0;
        if (s[0] == 0xED) hi = 0x9F;
    } else if (s[0] >= 0xF0 && s[0] <= 0xF4) {
        n = 4;
        if (s[0] == 0xF0) lo = 0x90;
        if (s[0] == 0xF4) hi = 0x8F;
    } else {
        return 0;
    }
    if (avail < n || s[1] < lo || s[1] > hi) return 0;
    for (size_t i = 2; i < n; i++)
        if ((s[i] & 0xC0) != 0x80) return 0;
    return n;
}

size_t utf8_fit(const char *text, size_t max) {
    size_t len = strlen(text), at = 0;
    while (at < len) {
        size_t k = utf8_char(text + at, len - at);
        if (!k) k = 1; /* not UTF-8: one byte, which sb_str replaces */
        if (at + k > max) break;
        at += k;
    }
    return at;
}

/* -- writing ------------------------------------------------------------------------------- */

void sb_init(sbuf *b) {
    b->data = NULL;
    b->len = b->cap = 0;
    b->failed = 0;
}

void sb_free(sbuf *b) {
    free(b->data);
    sb_init(b);
}

void sb_mem(sbuf *b, const char *text, size_t len) {
    if (b->failed) return;
    if (b->cap - b->len <= len) {
        size_t cap = b->cap ? b->cap : 256;
        while (cap - b->len <= len) {
            if (cap > SIZE_MAX / 2) { b->failed = 1; return; }
            cap *= 2;
        }
        char *more = realloc(b->data, cap);
        if (!more) { b->failed = 1; return; }
        b->data = more;
        b->cap = cap;
    }
    memcpy(b->data + b->len, text, len);
    b->len += len;
    b->data[b->len] = '\0';
}

void sb_raw(sbuf *b, const char *text) {
    sb_mem(b, text, strlen(text));
}

void sb_str(sbuf *b, const char *utf8text) {
    size_t len = strlen(utf8text);
    sb_mem(b, "\"", 1);
    for (size_t i = 0; i < len;) {
        unsigned char c = (unsigned char)utf8text[i];
        char esc[8];
        if (c >= 0x80) {
            /* A broken byte would make the receiver refuse the whole message (and close the connection). */
            size_t k = utf8_char(utf8text + i, len - i);
            if (k) sb_mem(b, utf8text + i, k);
            else sb_mem(b, "\\ufffd", 6);
            i += k ? k : 1;
            continue;
        }
        switch (c) {
            case '"': sb_mem(b, "\\\"", 2); break;
            case '\\': sb_mem(b, "\\\\", 2); break;
            case '\n': sb_mem(b, "\\n", 2); break;
            case '\r': sb_mem(b, "\\r", 2); break;
            case '\t': sb_mem(b, "\\t", 2); break;
            default:
                if (c < 0x20) {
                    snprintf(esc, sizeof esc, "\\u%04x", c);
                    sb_mem(b, esc, 6);
                } else {
                    sb_mem(b, (const char *)&utf8text[i], 1);
                }
        }
        i++;
    }
    sb_mem(b, "\"", 1);
}

void sb_int(sbuf *b, long long n) {
    char num[32];
    int len = snprintf(num, sizeof num, "%lld", n);
    sb_mem(b, num, (size_t)len);
}
