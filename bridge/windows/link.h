/* The connection to the CLIDA server: a WebSocket over WinHTTP to ws://127.0.0.1:<port>/ws/voice/bridge,
 * where both sides prove they know the bridge's token without sending it. See link.c. */

#ifndef CLIDA_LINK_H
#define CLIDA_LINK_H

#include <stddef.h>

#include "protocol.h"

typedef struct {
    void (*welcome)(const server_msg *msg); /* connected: the welcome, with the config (if it has one) */
    void (*message)(const server_msg *msg); /* every other message but ping, pong and bye */
    void (*lost)(const char *why); /* the connection broke; a new attempt follows */
    void (*ended)(const char *why); /* it gives up for good: refused, unsupported, replaced, disabled,
                                       shutdown, unauthorized, unreachable */
} link_callbacks;

/* The port of url (ws://host:port/path) into *port; 0 if url is not one, or its host is not this
 * machine (127.0.0.1, localhost, [::1]). */
int link_parse(const wchar_t *url, unsigned *port);
/* Parses url as link_parse does; 0 if it is not one. Keeps the token (UTF-8) for the proofs, and
 * starts a thread that connects and keeps connecting. */
int link_start(const wchar_t *url, const wchar_t *token, link_callbacks callbacks);
/* Closes the connection (1001: going away) and stops connecting; waits a moment for it. No callback
 * comes after it. */
void link_stop(void);
int link_up(void);
void link_send_text(const char *json, size_t len); /* dropped while not connected */
void link_send_binary(const void *data, size_t len);
/* HMAC-SHA256 with BCrypt (for the self-test too). */
int link_hmac(const unsigned char *key, size_t key_len, const unsigned char *msg, size_t len, unsigned char out[32]);

#endif
