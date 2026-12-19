/* The connection to the CLIDA server: a WebSocket over WinHTTP to ws://127.0.0.1:<port>/ws/voice/bridge
 * with the bridge's token. See link.c. */

#ifndef CLIDA_LINK_H
#define CLIDA_LINK_H

#include <stddef.h>

#include "protocol.h"

typedef struct {
    void (*welcome)(const server_msg *msg); /* connected: the welcome, with the config */
    void (*message)(const server_msg *msg); /* every other message but ping, pong and bye */
    void (*lost)(const char *why); /* the connection broke; a new attempt follows */
    void (*ended)(const char *why); /* it gives up for good: refused, unsupported, replaced, disabled,
                                       shutdown, unreachable */
} link_callbacks;

/* Parses url (ws://host:port/path); 0 if it is not one. Starts a thread that connects and keeps connecting. */
int link_start(const wchar_t *url, const wchar_t *token, link_callbacks callbacks);
void link_stop(void);
int link_up(void);
void link_send_text(const char *json, size_t len); /* dropped while not connected */
void link_send_binary(const void *data, size_t len);

#endif
