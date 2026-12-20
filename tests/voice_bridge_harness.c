/* The Windows bridge's portable parts (bridge/windows/json.c, protocol.c) on Linux, built by
 * tests/test_voice_platform.py with the address and undefined-behaviour sanitizers: the self-test
 * against bridge/fixtures/messages.json (the proofs with the HMAC-SHA256 below, which stands in for
 * Windows' BCrypt), then the reader fed broken messages and the writer broken strings (argv[2] rounds). */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "protocol.h"

static char *slurp(const char *path, size_t *len) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
    char *buf = malloc((size_t)n + 1);
    *len = fread(buf, 1, (size_t)n, f);
    fclose(f);
    return buf;
}

/* -- SHA-256 (FIPS 180-4) and HMAC (RFC 2104), for the test only ------------------------------- */

typedef struct { uint32_t h[8]; unsigned char block[64]; size_t used; uint64_t bytes; } sha256;

static const uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01,
    0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
    0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
    0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08,
    0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
};

static uint32_t ror(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }

static void sha_block(sha256 *s, const unsigned char *p) {
    uint32_t w[64], v[8];
    for (int i = 0; i < 16; i++) w[i] = (uint32_t)p[4 * i] << 24 | (uint32_t)p[4 * i + 1] << 16 | (uint32_t)p[4 * i + 2] << 8 | p[4 * i + 3];
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = ror(w[i - 15], 7) ^ ror(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = ror(w[i - 2], 17) ^ ror(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    memcpy(v, s->h, sizeof v);
    for (int i = 0; i < 64; i++) {
        uint32_t t1 = v[7] + (ror(v[4], 6) ^ ror(v[4], 11) ^ ror(v[4], 25)) + ((v[4] & v[5]) ^ (~v[4] & v[6])) + K[i] + w[i];
        uint32_t t2 = (ror(v[0], 2) ^ ror(v[0], 13) ^ ror(v[0], 22)) + ((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
        memmove(v + 1, v, 7 * sizeof *v);
        v[4] += t1;
        v[0] = t1 + t2;
    }
    for (int i = 0; i < 8; i++) s->h[i] += v[i];
}

static void sha_init(sha256 *s) {
    static const uint32_t H[8] = { 0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19 };
    memcpy(s->h, H, sizeof H);
    s->used = 0;
    s->bytes = 0;
}

static void sha_add(sha256 *s, const unsigned char *p, size_t n) {
    s->bytes += n;
    while (n--) {
        s->block[s->used++] = *p++;
        if (s->used == 64) { sha_block(s, s->block); s->used = 0; }
    }
}

static void sha_end(sha256 *s, unsigned char out[32]) {
    uint64_t bits = s->bytes * 8;
    unsigned char pad = 0x80, zero = 0, len[8];
    sha_add(s, &pad, 1);
    while (s->used != 56) sha_add(s, &zero, 1);
    for (int i = 0; i < 8; i++) len[i] = (unsigned char)(bits >> (56 - 8 * i));
    sha_add(s, len, 8);
    for (int i = 0; i < 32; i++) out[i] = (unsigned char)(s->h[i / 4] >> (24 - 8 * (i % 4)));
}

static int hmac_sha256(const unsigned char *key, size_t key_len, const unsigned char *msg, size_t len, unsigned char out[32]) {
    unsigned char k[64] = { 0 }, pad[64], inner[32];
    sha256 s;
    if (key_len > 64) { sha_init(&s); sha_add(&s, key, key_len); sha_end(&s, k); }
    else memcpy(k, key, key_len);
    for (int i = 0; i < 64; i++) pad[i] = k[i] ^ 0x36;
    sha_init(&s); sha_add(&s, pad, 64); sha_add(&s, msg, len); sha_end(&s, inner);
    for (int i = 0; i < 64; i++) pad[i] = k[i] ^ 0x5c;
    sha_init(&s); sha_add(&s, pad, 64); sha_add(&s, inner, 32); sha_end(&s, out);
    return 1;
}

/* -- UTF-8, checked apart from json.c's own reading of it -------------------------------------- */

static int valid_utf8(const unsigned char *p, size_t n) {
    size_t i = 0;
    while (i < n) {
        unsigned c = p[i];
        size_t k;
        unsigned cp, min;
        if (c < 0x80) { i++; continue; }
        if ((c & 0xE0) == 0xC0) { k = 2; cp = c & 0x1F; min = 0x80; }
        else if ((c & 0xF0) == 0xE0) { k = 3; cp = c & 0x0F; min = 0x800; }
        else if ((c & 0xF8) == 0xF0) { k = 4; cp = c & 0x07; min = 0x10000; }
        else return 0;
        if (i + k > n) return 0;
        for (size_t j = 1; j < k; j++) {
            if ((p[i + j] & 0xC0) != 0x80) return 0;
            cp = cp << 6 | (p[i + j] & 0x3F);
        }
        if (cp < min || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) return 0;
        i += k;
    }
    return 1;
}

int main(int argc, char **argv) {
    size_t len;
    char *fixtures = slurp(argv[1], &len);
    if (!fixtures) return 2;
    sbuf log; sb_init(&log);
    int failed = selftest_run(fixtures, len, &log, hmac_sha256);
    fputs(log.data, stdout);
    sb_free(&log);
    long rounds = argc > 2 ? atol(argv[2]) : 0;
    srand(12345);
    const char *seeds[] = {
        "{\"type\":\"welcome\",\"protocol\":2,\"config\":{\"hotkey\":\"ctrl+alt+space\",\"device\":\"Mikr\\u00f6fon\",\"max_seconds\":120}}",
        "{\"type\":\"rec.start\",\"id\":65535}", "{\"type\":\"bye\",\"reason\":\"shutdown\"}",
        "{\"type\":\"error\",\"code\":\"protocol_unsupported\",\"message\":\"\\ud83d\\ude00 x\",\"min\":2,\"protocol\":2}",
        "[1,2.5e-3,-0,true,false,null,\"a\\\\b\",{\"k\":[[],{}]}]",
        "{\"type\":\"config\",\"config\":{\"hotkey\":\"shift+f9\",\"device\":\"\xc3\xa4\xc3\xa4\xe2\x82\xac\xf0\x9f\x8e\x99\",\"max_seconds\":5}}",
    };
    unsigned char buf[512];
    long broken = 0;
    for (long r = 0; r < rounds; r++) {
        const char *seed = seeds[rand() % (sizeof seeds / sizeof *seeds)];
        size_t n = strlen(seed);
        memcpy(buf, seed, n);
        int edits = 1 + rand() % 6;
        for (int e = 0; e < edits; e++) {
            int what = rand() % 4;
            size_t at = n ? (size_t)rand() % n : 0;
            if (what == 0 && n) buf[at] = (unsigned char)rand();                       /* change a byte */
            else if (what == 1 && n) { memmove(buf + at, buf + at + 1, n - at - 1); n--; } /* drop one */
            else if (what == 2 && n < sizeof buf - 1) { memmove(buf + at + 1, buf + at, n - at); buf[at] = "{}[]\",:\\u0123456789e-+."[rand() % 24]; n++; }
            else if (n) n = at;                                                         /* cut it short */
        }
        /* An exact-size copy, so reading one byte too far is caught. */
        char *exact = malloc(n ? n : 1);
        memcpy(exact, buf, n);
        server_msg msg;
        if (server_msg_parse(exact, n, &msg)) {
            /* Whatever came in and was cut to fit goes out again as UTF-8 that parses (status echoes the device). */
            const char *names[] = { msg.device, msg.message, msg.hotkey };
            sbuf out; sb_init(&out);
            msg_status(&out, "ok", "registered", names, 3, msg.device);
            jdoc *again = json_parse(out.data, out.len);
            if (out.failed || !valid_utf8((const unsigned char *)out.data, out.len) || !again) {
                printf("FAIL  written back: %s\n", out.data ? out.data : "(none)");
                broken++;
            }
            json_free(again);
            sb_free(&out);
        }
        jdoc *doc = json_parse(exact, n);
        json_free(doc);
        hotkey_t key;
        char text[64];
        size_t k = n < sizeof text - 1 ? n : sizeof text - 1;
        memcpy(text, exact, k); text[k] = '\0';
        hotkey_parse(text, &key);
        /* Raw bytes, NUL-terminated, straight into the writer. */
        sbuf out; sb_init(&out);
        msg_device(&out, text);
        if (out.failed || !valid_utf8((const unsigned char *)out.data, out.len)) {
            printf("FAIL  not UTF-8: %s\n", out.data ? out.data : "(none)");
            broken++;
        }
        sb_free(&out);
        free(exact);
    }
    if (rounds) printf("fuzzed %ld inputs\n", rounds);
    free(fixtures);
    return failed || broken ? 1 : 0;
}
