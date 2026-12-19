/* The Windows bridge's portable parts (bridge/windows/json.c, protocol.c) on Linux, built by
 * tests/test_voice_platform.py with the address and undefined-behaviour sanitizers: the self-test
 * against bridge/fixtures/messages.json, then the reader fed broken messages (argv[2] rounds). */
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

int main(int argc, char **argv) {
    size_t len;
    char *fixtures = slurp(argv[1], &len);
    if (!fixtures) return 2;
    sbuf log; sb_init(&log);
    int failed = selftest_run(fixtures, len, &log);
    fputs(log.data, stdout);
    sb_free(&log);
    long rounds = argc > 2 ? atol(argv[2]) : 0;
    srand(12345);
    const char *seeds[] = {
        "{\"type\":\"welcome\",\"protocol\":1,\"config\":{\"hotkey\":\"ctrl+alt+space\",\"device\":\"Mikr\\u00f6fon\",\"max_seconds\":120}}",
        "{\"type\":\"rec.start\",\"id\":65535}", "{\"type\":\"bye\",\"reason\":\"shutdown\"}",
        "{\"type\":\"error\",\"code\":\"protocol_unsupported\",\"message\":\"\\ud83d\\ude00 x\",\"min\":1,\"protocol\":1}",
        "[1,2.5e-3,-0,true,false,null,\"a\\\\b\",{\"k\":[[],{}]}]",
    };
    unsigned char buf[512];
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
        server_msg_parse(exact, n, &msg);
        jdoc *doc = json_parse(exact, n);
        json_free(doc);
        hotkey_t key;
        char text[64];
        size_t k = n < sizeof text - 1 ? n : sizeof text - 1;
        memcpy(text, exact, k); text[k] = '\0';
        hotkey_parse(text, &key);
        free(exact);
    }
    if (rounds) printf("fuzzed %ld inputs\n", rounds);
    free(fixtures);
    return failed ? 1 : 0;
}
