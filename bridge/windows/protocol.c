/* See protocol.h. */

#include "protocol.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* -- the hotkey --------------------------------------------------------------------------- */

static const char *const MODIFIERS[] = { "ctrl", "alt", "shift", "win" };
static const unsigned MOD_FLAGS[] = { MOD_CONTROL_, MOD_ALT_, MOD_SHIFT_, MOD_WIN_ };
/* No Pause: Windows reports it pressed and let go at once, so it cannot be held. */
static const struct { const char *name; unsigned vk; } NAMED[] = {
    { "space", 0x20 }, { "insert", 0x2D }, { "delete", 0x2E }, { "home", 0x24 }, { "end", 0x23 },
    { "pageup", 0x21 }, { "pagedown", 0x22 }, { "up", 0x26 }, { "down", 0x28 }, { "left", 0x25 },
    { "right", 0x27 }, { "scrolllock", 0x91 },
};

/* The virtual-key code of a key name, or 0. *alone: it types nothing, so it needs no modifier (or
 * Shift only); any other key needs Ctrl, Alt or Win, or it could not be typed any more. */
static unsigned key_code(const char *key, int *alone) {
    size_t n = strlen(key);
    *alone = 0;
    if (n == 1 && key[0] >= 'a' && key[0] <= 'z') return 'A' + (unsigned)(key[0] - 'a');
    if (n == 1 && key[0] >= '0' && key[0] <= '9') return (unsigned)key[0];
    if (key[0] == 'f' && (n == 2 || n == 3) && key[1] >= '1' && key[1] <= '9') {
        int num = key[1] - '0';
        if (n == 3) {
            if (key[2] < '0' || key[2] > '9' || key[1] > '2') return 0;
            num = num * 10 + (key[2] - '0');
        }
        if (num < 1 || num > 24) return 0;
        *alone = 1;
        return 0x70 + (unsigned)num - 1;
    }
    for (size_t i = 0; i < sizeof NAMED / sizeof *NAMED; i++) {
        if (strcmp(key, NAMED[i].name) == 0) {
            *alone = strcmp(key, "scrolllock") == 0 || strcmp(key, "insert") == 0;
            return NAMED[i].vk;
        }
    }
    return 0;
}

/* What Python's str.strip() takes off, as far as ASCII goes (anything else is no key name anyway). */
static int blank(char c) {
    return c == ' ' || (c >= '\t' && c <= '\r') || (c >= 0x1C && c <= 0x1F);
}

int hotkey_parse(const char *text, hotkey_t *out) {
    if (!text || strlen(text) > 40) return 0;
    char parts[8][16];
    int count = 0;
    const char *p = text;
    for (;;) {
        const char *plus = strchr(p, '+');
        const char *stop = plus ? plus : p + strlen(p);
        while (p < stop && blank(*p)) p++;
        const char *e = stop;
        while (e > p && blank(e[-1])) e--;
        size_t n = (size_t)(e - p);
        if (count == 8 || n >= sizeof parts[0]) return 0;
        for (size_t i = 0; i < n; i++) {
            unsigned char c = (unsigned char)p[i];
            if (c >= 0x80) return 0; /* not a key name: ä and the like */
            parts[count][i] = (char)(c >= 'A' && c <= 'Z' ? c + 32 : c);
        }
        parts[count][n] = '\0';
        count++;
        if (!plus) break;
        p = plus + 1;
    }
    const char *key = parts[count - 1];
    int alone;
    unsigned vk = key[0] ? key_code(key, &alone) : 0;
    if (!vk) return 0;
    unsigned mods = 0;
    for (int i = 0; i < count - 1; i++) {
        int found = -1;
        for (int m = 0; m < 4; m++)
            if (strcmp(parts[i], MODIFIERS[m]) == 0) found = m;
        if (found < 0 || (mods & MOD_FLAGS[found])) return 0; /* unknown, or said twice */
        mods |= MOD_FLAGS[found];
    }
    if (!(mods & (MOD_CONTROL_ | MOD_ALT_ | MOD_WIN_)) && !alone) return 0; /* Shift+A would take every capital A */
    out->normal[0] = '\0';
    for (int m = 0; m < 4; m++) {
        if (mods & MOD_FLAGS[m]) {
            strcat(out->normal, MODIFIERS[m]);
            strcat(out->normal, "+");
        }
    }
    strcat(out->normal, key); /* at most 4 modifiers (21 bytes) and a key of 15: fits in 48 */
    out->mods = mods;
    out->vk = vk;
    return 1;
}

/* -- proving the token -------------------------------------------------------------------- */

void hex_lower(const unsigned char *bytes, size_t n, char *out) {
    static const char DIGITS[] = "0123456789abcdef";
    for (size_t i = 0; i < n; i++) {
        out[2 * i] = DIGITS[bytes[i] >> 4];
        out[2 * i + 1] = DIGITS[bytes[i] & 0xF];
    }
    out[2 * n] = '\0';
}

int hex_is_lower(const char *text, size_t digits) {
    if (!text) return 0;
    for (size_t i = 0; i < digits; i++)
        if (!((text[i] >= '0' && text[i] <= '9') || (text[i] >= 'a' && text[i] <= 'f'))) return 0;
    return text[digits] == '\0';
}

int auth_value(char *out, size_t cap, const char *nonce) {
    if (!hex_is_lower(nonce, NONCE_HEX)) return 0;
    int n = snprintf(out, cap, "%s %s", AUTH_SCHEME, nonce);
    return n > 0 && (size_t)n < cap;
}

int proof_make(hmac_sha256_fn hmac, const unsigned char *key, size_t key_len, const char *role,
               const char *bridge_nonce, const char *server_nonce, char out[PROOF_HEX + 1]) {
    out[0] = '\0';
    if (!hmac || !hex_is_lower(bridge_nonce, NONCE_HEX) || !hex_is_lower(server_nonce, NONCE_HEX) ||
        (strcmp(role, "server") != 0 && strcmp(role, "bridge") != 0))
        return 0;
    char text[96]; /* "clida-voice-server " and two nonces with a space: 84 bytes */
    int n = snprintf(text, sizeof text, "clida-voice-%s %s %s", role, bridge_nonce, server_nonce);
    unsigned char mac[32];
    if (n <= 0 || (size_t)n >= sizeof text || !hmac(key, key_len, (const unsigned char *)text, (size_t)n, mac)) return 0;
    hex_lower(mac, sizeof mac, out);
    memset(mac, 0, sizeof mac);
    return 1;
}

int proof_equal(const char *a, const char *b) {
    if (!hex_is_lower(a, PROOF_HEX) || !hex_is_lower(b, PROOF_HEX)) return 0;
    unsigned diff = 0;
    for (size_t i = 0; i < PROOF_HEX; i++) diff |= (unsigned)(a[i] ^ b[i]);
    return diff == 0;
}

/* -- audio -------------------------------------------------------------------------------- */

size_t audio_pack(unsigned id, unsigned long seq, const void *pcm, size_t len, unsigned char *out) {
    out[0] = 1;
    out[1] = 0;
    out[2] = (unsigned char)(id & 0xFF);
    out[3] = (unsigned char)((id >> 8) & 0xFF);
    out[4] = (unsigned char)(seq & 0xFF);
    out[5] = (unsigned char)((seq >> 8) & 0xFF);
    out[6] = (unsigned char)((seq >> 16) & 0xFF);
    out[7] = (unsigned char)((seq >> 24) & 0xFF);
    if (len) memcpy(out + AUDIO_HEADER, pcm, len);
    return AUDIO_HEADER + len;
}

/* -- what the server sends ----------------------------------------------------------------- */

/* src into dst, cut (if it must be) between two characters: half of one would make the status that
 * echoes it no UTF-8, which the server refuses. */
static void copy(char *dst, size_t size, const char *src) {
    if (!src) src = "";
    size_t n = utf8_fit(src, size - 1);
    memcpy(dst, src, n);
    dst[n] = '\0';
}

static long long get_int(const jval *obj, const char *key, long long fallback) {
    long long n;
    return json_int(json_get(obj, key), &n) ? n : fallback;
}

int server_msg_parse(const char *text, size_t len, server_msg *out) {
    memset(out, 0, sizeof *out);
    out->id = -1;
    jdoc *doc = json_parse(text, len);
    const jval *root = json_root(doc);
    const char *type = json_str(json_get(root, "type"));
    if (!type) {
        json_free(doc);
        return 0;
    }
    copy(out->type, sizeof out->type, type);
    static const struct { const char *name; msg_kind kind; } KINDS[] = {
        { "welcome", MSG_WELCOME }, { "config", MSG_CONFIG }, { "rec.start", MSG_REC_START },
        { "rec.stop", MSG_REC_STOP }, { "rec.cancel", MSG_REC_CANCEL }, { "focus", MSG_FOCUS }, { "bye", MSG_BYE },
        { "ping", MSG_PING }, { "pong", MSG_PONG }, { "error", MSG_ERROR },
    };
    out->kind = MSG_UNKNOWN;
    for (size_t i = 0; i < sizeof KINDS / sizeof *KINDS; i++)
        if (strcmp(type, KINDS[i].name) == 0) out->kind = KINDS[i].kind;
    out->id = get_int(root, "id", -1);
    out->protocol = (int)get_int(root, "protocol", 0);
    const jval *config = json_get(root, "config");
    if (config && config->type == J_OBJ) {
        out->has_config = 1;
        copy(out->hotkey, sizeof out->hotkey, json_str(json_get(config, "hotkey")));
        copy(out->device, sizeof out->device, json_str(json_get(config, "device")));
        long long max = get_int(config, "max_seconds", 120);
        out->max_seconds = max > 0 && max <= 3600 ? (int)max : 120;
    }
    copy(out->reason, sizeof out->reason, json_str(json_get(root, "reason")));
    copy(out->code, sizeof out->code, json_str(json_get(root, "code")));
    copy(out->message, sizeof out->message, json_str(json_get(root, "message")));
    json_free(doc);
    return 1;
}

/* -- what the bridge sends ----------------------------------------------------------------- */

static void head(sbuf *b, const char *type) {
    sb_raw(b, "{\"type\":");
    sb_str(b, type);
}

void msg_hello(sbuf *b, const char *os, const char *proof) {
    head(b, "hello");
    sb_raw(b, ",\"protocol\":");
    sb_int(b, PROTO_VERSION);
    sb_raw(b, ",\"min\":");
    sb_int(b, PROTO_MIN);
    sb_raw(b, ",\"os\":");
    sb_str(b, os);
    sb_raw(b, ",\"version\":");
    sb_str(b, BRIDGE_VERSION);
    sb_raw(b, ",\"caps\":[\"hotkey\",\"mic\"],\"proof\":");
    sb_str(b, proof);
    sb_raw(b, "}");
}

void msg_simple(sbuf *b, const char *type) {
    head(b, type);
    sb_raw(b, "}");
}

void msg_hotkey(sbuf *b, int down) {
    head(b, "hotkey");
    sb_raw(b, down ? ",\"state\":\"down\"}" : ",\"state\":\"up\"}");
}

void msg_rec_started(sbuf *b, unsigned id) {
    head(b, "rec.started");
    sb_raw(b, ",\"id\":");
    sb_int(b, id);
    sb_raw(b, "}");
}

void msg_rec_ended(sbuf *b, unsigned id, unsigned long frames, const char *reason) {
    head(b, "rec.ended");
    sb_raw(b, ",\"id\":");
    sb_int(b, id);
    sb_raw(b, ",\"frames\":");
    sb_int(b, (long long)frames);
    sb_raw(b, ",\"reason\":");
    sb_str(b, reason);
    sb_raw(b, "}");
}

void msg_status(sbuf *b, const char *mic, const char *hotkey, const char *const *devices, int count, const char *device) {
    head(b, "status");
    sb_raw(b, ",\"mic\":");
    sb_str(b, mic);
    sb_raw(b, ",\"hotkey\":");
    sb_str(b, hotkey);
    sb_raw(b, ",\"devices\":[");
    for (int i = 0; i < count; i++) {
        if (i) sb_raw(b, ",");
        sb_str(b, devices[i]);
    }
    sb_raw(b, "],\"device\":");
    sb_str(b, device);
    sb_raw(b, "}");
}

void msg_device(sbuf *b, const char *device) {
    head(b, "device");
    sb_raw(b, ",\"device\":");
    sb_str(b, device);
    sb_raw(b, "}");
}

void msg_error(sbuf *b, const char *code, const char *message, unsigned id) {
    head(b, "error");
    sb_raw(b, ",\"code\":");
    sb_str(b, code);
    sb_raw(b, ",\"message\":");
    sb_str(b, message);
    if (id) {
        sb_raw(b, ",\"id\":");
        sb_int(b, id);
    }
    sb_raw(b, "}");
}

/* -- the self-test ------------------------------------------------------------------------- */

static int check(sbuf *log, int ok, const char *what, const char *detail) {
    sb_raw(log, ok ? "ok    " : "FAIL  ");
    sb_raw(log, what);
    if (detail) {
        sb_raw(log, " ");
        sb_raw(log, detail);
    }
    sb_raw(log, "\n");
    return ok ? 0 : 1;
}

static int unhex(const char *hex, unsigned char *out, size_t cap, size_t *len) {
    size_t n = strlen(hex);
    if (n % 2 || n / 2 > cap) return 0;
    for (size_t i = 0; i < n / 2; i++) {
        unsigned v;
        if (sscanf(hex + 2 * i, "%2x", &v) != 1) return 0;
        out[i] = (unsigned char)v;
    }
    *len = n / 2;
    return 1;
}

/* Whether text is UTF-8 throughout. */
static int all_utf8(const char *text, size_t len) {
    for (size_t i = 0; i < len;) {
        size_t k = utf8_char(text + i, len - i);
        if (!k) return 0;
        i += k;
    }
    return 1;
}

/* The examples of auth: how the bridge says its nonce, and both proofs (in full only with hmac). */
static int selftest_auth(const jval *auth, sbuf *log, hmac_sha256_fn hmac) {
    int failed = 0;
    const char *token = json_str(json_get(auth, "token"));
    const char *bridge_nonce = json_str(json_get(auth, "bridge_nonce"));
    const char *server_nonce = json_str(json_get(auth, "server_nonce"));
    const char *server_proof = json_str(json_get(auth, "server_proof"));
    const char *bridge_proof = json_str(json_get(auth, "bridge_proof"));
    const char *header = json_str(json_get(auth, "header"));
    if (!token || !bridge_nonce || !server_nonce || !server_proof || !bridge_proof || !header)
        return check(log, 0, "fixtures have auth", NULL);
    char value[64];
    failed += check(log, auth_value(value, sizeof value, bridge_nonce) && strcmp(value, header) == 0, "auth header", header);
    const jval *bad = json_get(auth, "bad_headers");
    for (size_t i = 0; bad && bad->type == J_ARR && i < bad->count; i++) {
        const char *one = json_str(&bad->items[i]);
        size_t scheme = strlen(AUTH_SCHEME " ");
        /* The bridge never says one: its nonce has the one form only. */
        int ok = one && strcmp(one, value) != 0 &&
                 (strncmp(one, AUTH_SCHEME " ", scheme) != 0 || !hex_is_lower(one + scheme, NONCE_HEX));
        failed += check(log, ok, "auth header not ours", one ? one : "(not a string)");
    }
    char made[PROOF_HEX + 1];
    if (!hmac) {
        sb_raw(log, "skip  the proofs in full (no HMAC here)\n");
    } else {
        const unsigned char *key = (const unsigned char *)token;
        failed += check(log, proof_make(hmac, key, strlen(token), "server", bridge_nonce, server_nonce, made) &&
                                 proof_equal(made, server_proof),
                        "server proof", server_proof);
        failed += check(log, proof_make(hmac, key, strlen(token), "bridge", bridge_nonce, server_nonce, made) &&
                                 proof_equal(made, bridge_proof) && !proof_equal(made, server_proof),
                        "bridge proof", bridge_proof);
        failed += check(log, !proof_make(hmac, key, strlen(token), "bridge", "0011", server_nonce, made) &&
                                 !proof_make(hmac, key, strlen(token), "bridge", bridge_nonce, "F0E1D2C3B4A5968778695A4B3C2D1E0F", made),
                        "a malformed nonce is refused", NULL);
    }
    char other[PROOF_HEX + 1];
    snprintf(other, sizeof other, "%s", server_proof);
    other[PROOF_HEX - 1] = other[PROOF_HEX - 1] == '0' ? '1' : '0';
    failed += check(log, proof_equal(server_proof, server_proof) && !proof_equal(server_proof, other) &&
                             !proof_equal(server_proof, "") && !proof_equal(server_proof, NULL),
                    "proofs compared", NULL);
    unsigned char bytes[3] = { 0x00, 0xA5, 0xFF };
    hex_lower(bytes, sizeof bytes, made);
    failed += check(log, strcmp(made, "00a5ff") == 0, "hex in lower case", made);
    return failed;
}

int selftest_run(const char *fixtures, size_t len, sbuf *log, hmac_sha256_fn hmac) {
    int failed = 0;
    jdoc *doc = json_parse(fixtures, len);
    const jval *root = json_root(doc);
    if (!doc) return check(log, 0, "fixtures parse", NULL);
    const jval *hotkeys = json_get(root, "hotkeys");
    const jval *valid = json_get(hotkeys, "valid");
    const jval *invalid = json_get(hotkeys, "invalid");
    failed += check(log, valid && valid->type == J_OBJ && invalid && invalid->type == J_ARR, "fixtures have hotkeys", NULL);
    for (size_t i = 0; valid && valid->type == J_OBJ && i < valid->count; i++) {
        hotkey_t key;
        int ok = hotkey_parse(valid->keys[i], &key) && json_str(&valid->items[i]) &&
                 strcmp(key.normal, json_str(&valid->items[i])) == 0;
        failed += check(log, ok, "hotkey", valid->keys[i]);
    }
    for (size_t i = 0; invalid && invalid->type == J_ARR && i < invalid->count; i++) {
        hotkey_t key;
        const char *text = json_str(&invalid->items[i]);
        failed += check(log, text && !hotkey_parse(text, &key), "hotkey refused", text ? text : "(not a string)");
    }
    const jval *audio = json_get(root, "audio");
    for (size_t i = 0; audio && audio->type == J_ARR && i < audio->count; i++) {
        const jval *one = &audio->items[i];
        unsigned char pcm[64], want[80], got[80];
        size_t pcm_len = 0, want_len = 0;
        long long id = 0, seq = 0;
        int ok = json_str(json_get(one, "pcm_hex")) && json_str(json_get(one, "frame_hex")) &&
                 unhex(json_str(json_get(one, "pcm_hex")), pcm, sizeof pcm, &pcm_len) &&
                 unhex(json_str(json_get(one, "frame_hex")), want, sizeof want, &want_len) &&
                 json_int(json_get(one, "id"), &id) && json_int(json_get(one, "seq"), &seq);
        ok = ok && audio_pack((unsigned)id, (unsigned long)seq, pcm, pcm_len, got) == want_len &&
             memcmp(got, want, want_len) == 0;
        failed += check(log, ok, "audio frame", json_str(json_get(one, "frame_hex")));
    }
    const jval *server = json_get(root, "from_server");
    for (size_t i = 0; server && server->type == J_ARR && i < server->count; i++) {
        const jval *one = &server->items[i];
        const char *type = json_str(json_get(one, "type"));
        /* Each example written out again and read back as the bridge reads the server's text. */
        sbuf text;
        sb_init(&text);
        sb_raw(&text, "{\"type\":");
        sb_str(&text, type ? type : "");
        long long n;
        if (json_int(json_get(one, "id"), &n)) {
            sb_raw(&text, ",\"id\":");
            sb_int(&text, n);
        }
        const jval *config = json_get(one, "config");
        if (config) {
            sb_raw(&text, ",\"config\":{\"hotkey\":");
            sb_str(&text, json_str(json_get(config, "hotkey")) ? json_str(json_get(config, "hotkey")) : "");
            sb_raw(&text, ",\"device\":");
            sb_str(&text, json_str(json_get(config, "device")) ? json_str(json_get(config, "device")) : "");
            sb_raw(&text, ",\"max_seconds\":");
            sb_int(&text, json_int(json_get(config, "max_seconds"), &n) ? n : 0);
            sb_raw(&text, "}");
        }
        sb_raw(&text, ",\"unknown_field\":[1,{\"x\":null}]}");
        server_msg msg;
        int ok = type && !text.failed && server_msg_parse(text.data, text.len, &msg) && strcmp(msg.type, type) == 0;
        if (ok && strcmp(type, "something.new") == 0) ok = msg.kind == MSG_UNKNOWN;
        if (ok && config) ok = msg.has_config && strcmp(msg.hotkey, json_str(json_get(config, "hotkey"))) == 0;
        if (ok && json_int(json_get(one, "id"), &n)) ok = msg.id == n;
        failed += check(log, ok, "server message", type ? type : "(no type)");
        sb_free(&text);
    }
    const jval *auth = json_get(root, "auth");
    failed += auth ? selftest_auth(auth, log, hmac) : check(log, 0, "fixtures have auth", NULL);
    /* What the bridge writes, read back. */
    sbuf out;
    sb_init(&out);
    const char *proof = "b173a71b940350d0110b8e9f6a72dad68bce50d5f617c7e921b3ac6a96ea6464";
    msg_hello(&out, "windows 10.0.26300 \"x\"\n", proof);
    jdoc *hello = json_parse(out.data, out.len);
    const jval *h = json_root(hello);
    long long version = 0, oldest = 0;
    failed += check(log, hello && json_int(json_get(h, "protocol"), &version) && version == PROTO_VERSION &&
                             json_int(json_get(h, "min"), &oldest) && oldest == PROTO_MIN && version == 2 &&
                             strcmp(json_str(json_get(h, "os")), "windows 10.0.26300 \"x\"\n") == 0 &&
                             json_str(json_get(h, "proof")) && strcmp(json_str(json_get(h, "proof")), proof) == 0,
                    "hello is JSON, names version 2 and has the proof", NULL);
    json_free(hello);
    sb_free(&out);
    msg_error(&out, "mic_error", "no audio from the device", 7);
    jdoc *error = json_parse(out.data, out.len);
    long long id = 0;
    failed += check(log, error && json_int(json_get(json_root(error), "id"), &id) && id == 7, "error names its recording", NULL);
    json_free(error);
    sb_free(&out);
    msg_error(&out, "mic_denied", "access denied", 0);
    error = json_parse(out.data, out.len);
    failed += check(log, error && !json_get(json_root(error), "id"), "error without a recording", NULL);
    json_free(error);
    sb_free(&out);
    /* A name too long for the bridge is cut between two characters, and what it writes is UTF-8. */
    sbuf text;
    sb_init(&text);
    sb_raw(&text, "{\"type\":\"config\",\"config\":{\"hotkey\":\"f9\",\"device\":\"");
    for (int i = 0; i < 130; i++) sb_raw(&text, "\xc3\xa4");
    sb_raw(&text, "\",\"max_seconds\":120}}");
    server_msg cut;
    int ok = !text.failed && server_msg_parse(text.data, text.len, &cut) && strlen(cut.device) == 254 &&
             all_utf8(cut.device, strlen(cut.device));
    sb_free(&text);
    const char *broken[] = { "ok \xc3", "\xff\xfe x", "\xed\xa0\x80", "\xc0\xaf", "\xf4\x90\x80\x80", "\xe2\x82" };
    msg_status(&out, "ok", "registered", broken, 6, ok ? cut.device : "");
    ok = ok && !out.failed && all_utf8(out.data, out.len);
    jdoc *echo = json_parse(out.data, out.len);
    ok = ok && echo && strcmp(json_str(json_get(json_root(echo), "device")), cut.device) == 0;
    json_free(echo);
    failed += check(log, ok, "long names are cut between characters, and broken ones written as UTF-8", NULL);
    sb_free(&out);
    const char *devices[] = { "Mikrofon (Realtek(R) Audio)", "Ünïcødé \\ \"quoted\"" };
    msg_status(&out, "ok", "registered", devices, 2, "");
    jdoc *status = json_parse(out.data, out.len);
    const jval *list = json_get(json_root(status), "devices");
    failed += check(log, list && list->type == J_ARR && list->count == 2 && strcmp(json_str(&list->items[1]), devices[1]) == 0,
                    "status lists the microphones", NULL);
    json_free(status);
    sb_free(&out);
    msg_device(&out, devices[1]);
    jdoc *device = json_parse(out.data, out.len);
    failed += check(log, device && strcmp(json_str(json_get(json_root(device), "type")), "device") == 0 &&
                             strcmp(json_str(json_get(json_root(device), "device")), devices[1]) == 0,
                    "the chosen microphone is JSON", NULL);
    json_free(device);
    sb_free(&out);
    /* Text that is no message. */
    server_msg msg;
    const char *bad[] = { "", "[]", "{", "{\"type\":5}", "{\"type\":\"x\"", "\"type\"", "{\"type\":\"a\"} x",
                          "{\"type\":\"\\ud800\"}", "[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[1]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]" };
    for (size_t i = 0; i < sizeof bad / sizeof *bad; i++)
        failed += check(log, !server_msg_parse(bad[i], strlen(bad[i]), &msg), "refused", bad[i]);
    json_free(doc);
    sb_raw(log, failed ? "FAILED\n" : "PASSED\n");
    return failed;
}
