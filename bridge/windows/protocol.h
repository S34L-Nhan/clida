/* The voice bridge protocol, version 2, as the Windows bridge speaks it (bridge/PROTOCOL.md; the
 * server's side is clida/voice/protocol.py, and both test against bridge/fixtures/messages.json).
 * Portable C: the tests build it on Linux too. */

#ifndef CLIDA_PROTOCOL_H
#define CLIDA_PROTOCOL_H

#include <stddef.h>

#include "json.h"

#define PROTO_VERSION 2
#define PROTO_MIN 2 /* version 1 sent the token to whoever listened on the port */
#define BRIDGE_VERSION "3.0.0"
#define AUDIO_RATE 16000
#define FRAME_BYTES (AUDIO_RATE * 2 / 10) /* 100 ms of s16le mono */
#define AUDIO_HEADER 8

#define CLOSE_UNSUPPORTED 4001
#define CLOSE_REPLACED 4002
#define CLOSE_PROTOCOL 4003
#define CLOSE_TIMEOUT 4004
#define CLOSE_UNAUTHORIZED 4005 /* the hello's proof was wrong: our token is another server run's */

/* -- the hotkey: the same rules as clida/voice/protocol.py ----------------------------------- */

#define MOD_ALT_ 0x1
#define MOD_CONTROL_ 0x2
#define MOD_SHIFT_ 0x4
#define MOD_WIN_ 0x8

typedef struct {
    char normal[48]; /* "ctrl+alt+space" */
    unsigned mods; /* for RegisterHotKey */
    unsigned vk; /* a virtual-key code */
} hotkey_t;

/* 1 and *out for a hotkey a bridge can register, 0 for anything else. */
int hotkey_parse(const char *text, hotkey_t *out);

/* -- proving the token (PROTOCOL.md#connecting) ---------------------------------------------- */

#define NONCE_BYTES 16
#define NONCE_HEX 32
#define PROOF_HEX 64
#define AUTH_SCHEME "Clida-Bridge"

/* HMAC-SHA256 of msg with key into out; 1 if it worked. The platform's (Windows: BCrypt), so this
 * file stays portable; the self-test gets it as a parameter. */
typedef int (*hmac_sha256_fn)(const unsigned char *key, size_t key_len, const unsigned char *msg, size_t len,
                              unsigned char out[32]);

/* bytes as 2n lower-case hex digits and a NUL. */
void hex_lower(const unsigned char *bytes, size_t n, char *out);
/* Whether text is exactly digits lower-case hex digits. */
int hex_is_lower(const char *text, size_t digits);
/* "Clida-Bridge <nonce>" into out (cap bytes); 0 if the nonce is not 32 lower-case hex digits. */
int auth_value(char *out, size_t cap, const char *nonce);
/* The proof of role ("server" or "bridge"): hex(HMAC-SHA256(key, "clida-voice-<role> <bridge nonce>
 * <server nonce>")). 0 if a nonce is malformed or the HMAC failed. */
int proof_make(hmac_sha256_fn hmac, const unsigned char *key, size_t key_len, const char *role,
               const char *bridge_nonce, const char *server_nonce, char out[PROOF_HEX + 1]);
/* Whether two proofs are the same, in a time that does not depend on where they differ. */
int proof_equal(const char *a, const char *b);

/* -- audio -------------------------------------------------------------------------------- */

/* The frame for len bytes of PCM into out (AUDIO_HEADER + len bytes): kind 1, reserved, the
 * recording's id (u16), the sequence number (u32), little-endian. Returns its length. */
size_t audio_pack(unsigned id, unsigned long seq, const void *pcm, size_t len, unsigned char *out);

/* -- what the server sends ----------------------------------------------------------------- */

typedef enum {
    MSG_UNKNOWN, /* a type this bridge does not know: ignored */
    MSG_WELCOME, MSG_CONFIG, MSG_REC_START, MSG_REC_STOP, MSG_REC_CANCEL, MSG_FOCUS, MSG_BYE, MSG_PING,
    MSG_PONG, MSG_ERROR
} msg_kind;

typedef struct {
    msg_kind kind;
    char type[33];
    long long id; /* -1 if none */
    int protocol;
    int has_config;
    char hotkey[48];
    char device[256];
    int max_seconds;
    char reason[32]; /* bye */
    char code[48]; /* error */
    char message[256];
} server_msg;

/* 1 and *out for a message (an object with a type), 0 for text that is none. */
int server_msg_parse(const char *text, size_t len, server_msg *out);

/* -- what the bridge sends (JSON into b) --------------------------------------------------- */

void msg_hello(sbuf *b, const char *os, const char *proof);
void msg_simple(sbuf *b, const char *type); /* ping, pong */
void msg_hotkey(sbuf *b, int down);
void msg_rec_started(sbuf *b, unsigned id);
void msg_rec_ended(sbuf *b, unsigned id, unsigned long frames, const char *reason);
void msg_status(sbuf *b, const char *mic, const char *hotkey, const char *const *devices, int count, const char *device);
void msg_error(sbuf *b, const char *code, const char *message, unsigned id); /* id: the recording it ended, 0: none */
void msg_device(sbuf *b, const char *device); /* the microphone chosen in the menu; "": the default */

/* -- the self-test: the examples of bridge/fixtures/messages.json ----------------------------- */

/* Writes a line per check into log; returns the number of checks failed. hmac: to check the proofs
 * of the examples (auth) in full; NULL checks only how they are put together. */
int selftest_run(const char *fixtures, size_t len, sbuf *log, hmac_sha256_fn hmac);

#endif
