/* The voice bridge protocol, version 1, as the Windows bridge speaks it (bridge/PROTOCOL.md; the
 * server's side is clida/voice/protocol.py, and both test against bridge/fixtures/messages.json).
 * Portable C: the tests build it on Linux too. */

#ifndef CLIDA_PROTOCOL_H
#define CLIDA_PROTOCOL_H

#include <stddef.h>

#include "json.h"

#define PROTO_VERSION 1
#define PROTO_MIN 1
#define BRIDGE_VERSION "2.1.0"
#define AUDIO_RATE 16000
#define FRAME_BYTES (AUDIO_RATE * 2 / 10) /* 100 ms of s16le mono */
#define AUDIO_HEADER 8

#define CLOSE_UNSUPPORTED 4001
#define CLOSE_REPLACED 4002
#define CLOSE_PROTOCOL 4003
#define CLOSE_TIMEOUT 4004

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

void msg_hello(sbuf *b, const char *os);
void msg_simple(sbuf *b, const char *type); /* ping, pong */
void msg_hotkey(sbuf *b, int down);
void msg_rec_started(sbuf *b, unsigned id);
void msg_rec_ended(sbuf *b, unsigned id, unsigned long frames, const char *reason);
void msg_status(sbuf *b, const char *mic, const char *hotkey, const char *const *devices, int count, const char *device);
void msg_error(sbuf *b, const char *code, const char *message);
void msg_device(sbuf *b, const char *device); /* the microphone chosen in the menu; "": the default */

/* -- the self-test: the examples of bridge/fixtures/messages.json ----------------------------- */

/* Writes a line per check into log; returns the number of checks failed. */
int selftest_run(const char *fixtures, size_t len, sbuf *log);

#endif
