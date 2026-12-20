/* A small JSON reader and writer for the bridge's messages. Portable C (no Windows headers), so the
 * tests build it on Linux with the address and undefined-behaviour sanitizers and feed it broken
 * input (tests/test_voice_platform.py). */

#ifndef CLIDA_JSON_H
#define CLIDA_JSON_H

#include <stddef.h>

typedef enum { J_NULL, J_BOOL, J_NUM, J_STR, J_ARR, J_OBJ } jtype;

typedef struct jval jval;
struct jval {
    jtype type;
    int boolean;
    double num;
    const char *str; /* J_STR: unescaped UTF-8, NUL-terminated (may hold \0 inside: see len) */
    size_t len;
    const char **keys; /* J_OBJ: count keys, parallel to items */
    jval *items; /* J_ARR, J_OBJ */
    size_t count;
};

typedef struct jdoc jdoc;

/* The document in text, or NULL when it is not one JSON value (or nests deeper than 32). */
jdoc *json_parse(const char *text, size_t len);
void json_free(jdoc *doc);
const jval *json_root(const jdoc *doc);

/* The member key of an object; NULL when v is no object or has none. */
const jval *json_get(const jval *v, const char *key);
/* The string, or NULL when v is no string. */
const char *json_str(const jval *v);
/* 1 and *out when v is a number with an integer value in range, else 0. */
int json_int(const jval *v, long long *out);

/* The length of the UTF-8 character at p (avail bytes there), 1 to 4; 0 when the bytes there are
 * none (a stray continuation, an overlong form, a surrogate, a cut sequence). */
size_t utf8_char(const char *p, size_t avail);
/* How many bytes of text (NUL-terminated) fit in max without cutting a character in two. */
size_t utf8_fit(const char *text, size_t max);

/* A growing buffer to write JSON into. failed is set when memory ran out: the text is then invalid. */
typedef struct {
    char *data;
    size_t len, cap;
    int failed;
} sbuf;

void sb_init(sbuf *b);
void sb_free(sbuf *b);
void sb_raw(sbuf *b, const char *text);
void sb_mem(sbuf *b, const char *text, size_t len);
void sb_str(sbuf *b, const char *utf8); /* quoted and escaped; a byte that is not UTF-8 becomes U+FFFD */
void sb_int(sbuf *b, long long n);

#endif
