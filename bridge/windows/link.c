/* The connection to the CLIDA server (bridge/PROTOCOL.md): the upgrade (no proxy: a company proxy
 * must not see localhost), in which both sides prove they know the token without sending it, hello
 * and welcome, pings both ways, a thread that sends what is queued, and a new attempt after the
 * connection breaks (half a second, then doubling up to ten, with a little chance in it; half a second
 * again only after a connection held for 30 s, so one the server closes at once is no loop). It gives
 * up for good when the server refuses the bridge (403; 4005: the token is another server run's), when
 * no version fits (4001), when another bridge took over (4002), on the server's bye or close for
 * stopping or switching voice input off (1001, 1000 "disabled"), or after ten minutes without a
 * connection that held.
 *
 * Each connection is a session: its WebSocket and what is queued for it belong to it, and its threads
 * (the sender, the ticker) get it as their own, so nothing of one reaches the next. The run thread
 * owns it: it closes the WebSocket's handle and frees it once those threads are gone. */

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <winhttp.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#include "link.h"
#include "log.h"

#define GIVE_UP_MS (10 * 60 * 1000)
#define HELD_MS 30000 /* a connection up this long counts as reached: the waits start afresh */
#define PING_EVERY_MS 15000
#define SILENCE_MAX_MS 45000
#define WELCOME_WAIT_MS 10000
#define CLOSE_WAIT_MS 2000 /* for the server's answer to our close */
#define STOP_WAIT_MS 2500 /* link_stop's, for the run thread */
#define THREAD_WAIT_MS 3000 /* a session's, for its threads */
#define MESSAGE_MAX 65536

typedef struct item {
    struct item *next;
    int binary;
    size_t len;
    unsigned char data[];
} item;

typedef struct {
    HINTERNET ws;
    HANDLE wake; /* the sender's: something is queued, or the session ends */
    HANDLE tick; /* the ticker's: the session is over, stop */
    CRITICAL_SECTION close_lock; /* one close at a time */
    volatile LONG over; /* ending: nothing more is sent */
    volatile LONG closed; /* the close handshake is done, or cannot be */
    volatile LONG welcomed;
    USHORT code; /* the close code it ends with (close_lock) */
    ULONGLONG began, up_since;
    volatile ULONGLONG last_heard;
    item *head, *tail; /* link_lock */
} session;

static link_callbacks cb;
static wchar_t host[256], path[256];
static INTERNET_PORT port;
static unsigned char key[512]; /* the token, UTF-8: the HMAC's key */
static size_t key_len;
static HANDLE thread, stop_event;
static volatile LONG stopping, up;
static CRITICAL_SECTION link_lock; /* live, current, and the sessions' queues */
static session *live; /* welcomed: what is sent goes to it */
static session *current; /* has a WebSocket: link_stop closes it */

/* -- proving --------------------------------------------------------------------------------- */

int link_hmac(const unsigned char *secret, size_t secret_len, const unsigned char *msg, size_t len, unsigned char out[32]) {
    BCRYPT_ALG_HANDLE alg = NULL;
    BCRYPT_HASH_HANDLE hash = NULL;
    /* BCrypt keeps its own copy of the key in the hash object, and wipes it when that is destroyed. */
    int ok = BCRYPT_SUCCESS(BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, NULL, BCRYPT_ALG_HANDLE_HMAC_FLAG)) &&
             BCRYPT_SUCCESS(BCryptCreateHash(alg, &hash, NULL, 0, (PUCHAR)secret, (ULONG)secret_len, 0)) &&
             BCRYPT_SUCCESS(BCryptHashData(hash, (PUCHAR)msg, (ULONG)len, 0)) &&
             BCRYPT_SUCCESS(BCryptFinishHash(hash, out, 32, 0));
    if (hash) BCryptDestroyHash(hash);
    if (alg) BCryptCloseAlgorithmProvider(alg, 0);
    return ok;
}

/* The answer's header name, which must be exactly digits lower-case hex digits, into out. */
static int header_hex(HINTERNET req, const wchar_t *name, char *out, size_t digits) {
    wchar_t value[80];
    DWORD size = sizeof value;
    if (!WinHttpQueryHeaders(req, WINHTTP_QUERY_CUSTOM, name, value, &size, WINHTTP_NO_HEADER_INDEX)) return 0;
    if (size / sizeof(wchar_t) != digits) return 0;
    for (size_t i = 0; i < digits; i++) {
        if (value[i] > 0x7F) return 0;
        out[i] = (char)value[i];
    }
    out[digits] = '\0';
    return hex_is_lower(out, digits);
}

/* -- the queue ------------------------------------------------------------------------------- */

static item *make_item(int binary, const void *data, size_t len) {
    item *it = malloc(sizeof *it + len);
    if (!it) return NULL;
    it->next = NULL;
    it->binary = binary;
    it->len = len;
    memcpy(it->data, data, len);
    return it;
}

/* With link_lock held. */
static void append(session *s, item *it) {
    if (s->tail) s->tail->next = it;
    else s->head = it;
    s->tail = it;
    SetEvent(s->wake);
}

static void enqueue(int binary, const void *data, size_t len) {
    item *it = make_item(binary, data, len);
    if (!it) return;
    EnterCriticalSection(&link_lock);
    /* Only into the session that is up, checked under the same lock as it ends under: a message for a
     * connection that is gone means nothing to the next (a stale hotkey down least of all). */
    if (live && !live->over) {
        append(live, it);
        it = NULL;
    }
    LeaveCriticalSection(&link_lock);
    free(it);
}

void link_send_text(const char *json, size_t len) { enqueue(0, json, len); }
void link_send_binary(const void *data, size_t len) { enqueue(1, data, len); }
int link_up(void) { return up != 0; }

/* A message of the session's own (ping, pong), whether or not it is welcomed yet. */
static void send_simple(session *s, const char *type) {
    sbuf b;
    sb_init(&b);
    msg_simple(&b, type);
    item *it = b.failed ? NULL : make_item(0, b.data, b.len);
    sb_free(&b);
    if (!it) return;
    EnterCriticalSection(&link_lock);
    if (!s->over) {
        append(s, it);
        it = NULL;
    }
    LeaveCriticalSection(&link_lock);
    free(it);
}

/* -- the threads of a session ---------------------------------------------------------------- */

/* End the session with code (the first one asked for counts): our close frame, and the server's answer
 * (CLOSE_WAIT_MS at most); a receive waiting on the WebSocket ends with it. Any thread may call it while
 * the WebSocket is open. WinHTTP refuses a close while a send is under way: the ticker tries again. */
static void hang_up(session *s, USHORT code) {
    EnterCriticalSection(&s->close_lock);
    if (!s->over) {
        s->code = code;
        s->over = 1;
    }
    SetEvent(s->wake);
    if (s->ws && !s->closed) {
        DWORD rc = WinHttpWebSocketClose(s->ws, s->code, NULL, 0);
        if (rc != ERROR_INVALID_OPERATION) s->closed = 1; /* done, or the socket is gone: no more tries */
    }
    LeaveCriticalSection(&s->close_lock);
}

static DWORD WINAPI sender(LPVOID param) {
    session *s = param;
    while (!s->over) {
        WaitForSingleObject(s->wake, 500);
        while (!s->over) {
            EnterCriticalSection(&link_lock);
            item *it = s->head;
            if (it) {
                s->head = it->next;
                if (!s->head) s->tail = NULL;
            }
            LeaveCriticalSection(&link_lock);
            if (!it) break;
            DWORD rc = WinHttpWebSocketSend(s->ws, it->binary ? WINHTTP_WEB_SOCKET_BINARY_MESSAGE_BUFFER_TYPE
                                                              : WINHTTP_WEB_SOCKET_UTF8_MESSAGE_BUFFER_TYPE,
                                            it->data, (DWORD)it->len);
            free(it);
            if (rc != NO_ERROR) {
                if (!s->over) log_line("send failed (error %lu)", rc);
                hang_up(s, 1000); /* the receiver ends the session */
                return 0;
            }
        }
    }
    return 0;
}

static DWORD WINAPI ticker(LPVOID param) {
    session *s = param;
    ULONGLONG last_ping = GetTickCount64();
    while (WaitForSingleObject(s->tick, 250) == WAIT_TIMEOUT) {
        ULONGLONG now = GetTickCount64();
        if (s->over) {
            if (!s->closed) hang_up(s, 1000); /* refused while a send was under way: again */
        } else if (!s->welcomed && now - s->began > WELCOME_WAIT_MS) {
            log_line("connect: no welcome in time");
            hang_up(s, 1000);
        } else if (s->welcomed && now - s->last_heard > SILENCE_MAX_MS) {
            log_line("the server went silent");
            hang_up(s, 1000); /* connect anew */
        } else if (s->welcomed && now - last_ping >= PING_EVERY_MS) {
            last_ping = now;
            send_simple(s, "ping");
        }
    }
    return 0;
}

/* The next text message into buf (NUL-terminated); its length, 0 for a binary one (skipped), -1
 * when the socket closed or broke (*closed: the server closed it, with *code and reason). */
static long receive(HINTERNET ws, char *buf, size_t cap, int *closed, USHORT *code, char *reason, size_t reason_cap) {
    size_t len = 0;
    for (;;) {
        DWORD got = 0;
        WINHTTP_WEB_SOCKET_BUFFER_TYPE type;
        if (len >= cap - 1) return -1; /* longer than any message of the protocol */
        DWORD rc = WinHttpWebSocketReceive(ws, buf + len, (DWORD)(cap - 1 - len), &got, &type);
        if (rc != NO_ERROR) return -1;
        if (type == WINHTTP_WEB_SOCKET_CLOSE_BUFFER_TYPE) {
            BYTE text[123]; /* the most a close frame holds */
            DWORD text_len = 0;
            *closed = 1;
            if (WinHttpWebSocketQueryCloseStatus(ws, code, text, sizeof text, &text_len) != NO_ERROR) {
                *code = 0;
                text_len = 0;
            }
            if (text_len >= reason_cap) text_len = (DWORD)reason_cap - 1;
            memcpy(reason, text, text_len);
            reason[text_len] = '\0';
            return -1;
        }
        len += got;
        if (type == WINHTTP_WEB_SOCKET_UTF8_FRAGMENT_BUFFER_TYPE || type == WINHTTP_WEB_SOCKET_BINARY_FRAGMENT_BUFFER_TYPE)
            continue;
        if (type == WINHTTP_WEB_SOCKET_BINARY_MESSAGE_BUFFER_TYPE) return 0; /* the server sends none */
        buf[len] = '\0';
        return (long)len;
    }
}

static const char *close_reason(USHORT code, const char *reason) {
    switch (code) {
        case 1000: return strcmp(reason, "disabled") == 0 ? "end:disabled" : "closed";
        case 1001: return "end:shutdown";
        case CLOSE_UNSUPPORTED: return "end:unsupported";
        case CLOSE_REPLACED: return "end:replaced";
        case CLOSE_UNAUTHORIZED: return "end:unauthorized";
        default: return "closed"; /* 4003, 4004 and the rest: connect again */
    }
}

static void hello_os(char *os, int size) {
    wchar_t version[64] = L"";
    DWORD major = 0, minor = 0, kind, len = sizeof major;
    wchar_t build[32] = L"";
    DWORD blen = sizeof build;
    const wchar_t *where = L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion";
    if (RegGetValueW(HKEY_LOCAL_MACHINE, where, L"CurrentMajorVersionNumber", RRF_RT_REG_DWORD, &kind, &major, &len) == ERROR_SUCCESS &&
        RegGetValueW(HKEY_LOCAL_MACHINE, where, L"CurrentBuildNumber", RRF_RT_REG_SZ, &kind, build, &blen) == ERROR_SUCCESS) {
        len = sizeof minor;
        RegGetValueW(HKEY_LOCAL_MACHINE, where, L"CurrentMinorVersionNumber", RRF_RT_REG_DWORD, &kind, &minor, &len);
        swprintf(version, 64, L"windows %lu.%lu.%ls", major, minor, build);
    } else {
        wcscpy(version, L"windows");
    }
    if (WideCharToMultiByte(CP_UTF8, 0, version, -1, os, size, NULL, NULL) <= 0) snprintf(os, (size_t)size, "windows");
}

/* One connection, from connecting to its end. Returns why it ended ("end:...": for good); *held: how
 * long it was up after the welcome. */
static const char *session_run(ULONGLONG *held) {
    const char *why = "cannot connect";
    HINTERNET http = NULL, conn = NULL, req = NULL;
    HANDLE send_thread = NULL, tick_thread = NULL;
    char *buf = NULL;
    char nonce[NONCE_HEX + 1], server_nonce[NONCE_HEX + 1], server_proof[PROOF_HEX + 1], proof[PROOF_HEX + 1], value[64];
    unsigned char raw[NONCE_BYTES];
    *held = 0;
    session *s = calloc(1, sizeof *s);
    if (!s) return why;
    InitializeCriticalSection(&s->close_lock);
    s->code = 1000;
    s->wake = CreateEventW(NULL, FALSE, FALSE, NULL);
    s->tick = CreateEventW(NULL, TRUE, FALSE, NULL);
    if (!s->wake || !s->tick) goto done;

    if (!BCRYPT_SUCCESS(BCryptGenRandom(NULL, raw, sizeof raw, BCRYPT_USE_SYSTEM_PREFERRED_RNG))) {
        log_line("connect: no random nonce");
        goto done;
    }
    hex_lower(raw, sizeof raw, nonce);
    wchar_t header[96];
    if (!auth_value(value, sizeof value, nonce) || swprintf(header, 96, L"Authorization: %hs", value) < 0) goto done;
    http = WinHttpOpen(L"clida-voice", WINHTTP_ACCESS_TYPE_NO_PROXY, WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
    if (!http) goto done;
    /* Short, for the upgrade: right after the server starts, WSL's relay may take the connection
     * before it knows the port, and never answer. The wait for messages is lifted once the answer is in. */
    WinHttpSetTimeouts(http, 5000, 5000, 5000, 5000);
    conn = WinHttpConnect(http, host, port, 0);
    if (!conn) goto done;
    req = WinHttpOpenRequest(conn, L"GET", path, NULL, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, 0);
    if (!req) goto done;
    if (!WinHttpSetOption(req, WINHTTP_OPTION_UPGRADE_TO_WEB_SOCKET, NULL, 0)) goto done;
    DWORD answer_wait = 5000; /* the headers of the answer have a limit of their own (90 s otherwise) */
    if (!WinHttpSetOption(req, WINHTTP_OPTION_RECEIVE_RESPONSE_TIMEOUT, &answer_wait, sizeof answer_wait))
        log_line("connect: no limit for the answer (error %lu)", GetLastError());
    if (!WinHttpAddRequestHeaders(req, header, (DWORD)-1L, WINHTTP_ADDREQ_FLAG_ADD)) goto done;
    /* Not interrupted from outside (WinHTTP's synchronous calls must not have their handle closed under
     * them): link_stop waits a moment, and nothing goes out once it has come. */
    if (!WinHttpSendRequest(req, WINHTTP_NO_ADDITIONAL_HEADERS, 0, NULL, 0, 0, 0) || !WinHttpReceiveResponse(req, NULL)) {
        log_line("connect: no answer (error %lu)", GetLastError());
        goto done;
    }
    if (stopping) goto done;
    /* No time limit for a message from here on (not before: the answer keeps its 5 s), set where WinHTTP
     * takes it: the WebSocket's handle refuses the option (12018), and its receives wait without a limit
     * anyway (measured: 45 s and more). The server pings every 15 s; the ticker ends a connection silent
     * for 45. */
    DWORD unlimited = 0;
    if (!WinHttpSetOption(req, WINHTTP_OPTION_RECEIVE_TIMEOUT, &unlimited, sizeof unlimited))
        log_line("connect: cannot lift the time limit for messages (error %lu)", GetLastError());
    DWORD status = 0, size = sizeof status;
    WinHttpQueryHeaders(req, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, WINHTTP_HEADER_NAME_BY_INDEX, &status,
                        &size, WINHTTP_NO_HEADER_INDEX);
    if (status == 403) {
        why = "end:refused";
        goto done;
    }
    if (status != 101) {
        log_line("connect: HTTP %lu", status);
        goto done;
    }
    /* The server proves it knows the token before anything is sent: whoever else listens on the port
     * (the server is away) gets no hello, and no audio. */
    if (!header_hex(req, L"X-Clida-Nonce", server_nonce, NONCE_HEX) || !header_hex(req, L"X-Clida-Proof", server_proof, PROOF_HEX)) {
        log_line("connect: the answer has no proof of the token (not CLIDA, or an old one)");
        why = "unproven";
        goto done;
    }
    int proven = proof_make(link_hmac, key, key_len, "server", nonce, server_nonce, proof) && proof_equal(proof, server_proof);
    if (!proven || !proof_make(link_hmac, key, key_len, "bridge", nonce, server_nonce, proof)) {
        log_line(proven ? "connect: no proof of our own" : "connect: the server's proof is wrong (not this run's CLIDA)");
        why = "unproven";
        goto done;
    }
    s->ws = WinHttpWebSocketCompleteUpgrade(req, 0);
    if (!s->ws) {
        log_line("connect: upgrade failed (error %lu)", GetLastError());
        goto done;
    }
    WinHttpCloseHandle(req);
    req = NULL;
    DWORD close_wait = CLOSE_WAIT_MS; /* milliseconds (10 s otherwise) */
    if (!WinHttpSetOption(s->ws, WINHTTP_OPTION_WEB_SOCKET_CLOSE_TIMEOUT, &close_wait, sizeof close_wait))
        log_line("connect: cannot shorten the wait for a close (error %lu)", GetLastError());
    s->began = GetTickCount64();
    EnterCriticalSection(&link_lock);
    int go = !stopping;
    if (go) current = s;
    LeaveCriticalSection(&link_lock);
    if (!go) goto done;
    tick_thread = CreateThread(NULL, 0, ticker, s, 0, NULL);
    buf = malloc(MESSAGE_MAX);
    if (!buf || !tick_thread) goto done;

    sbuf hello;
    sb_init(&hello);
    char os[64];
    hello_os(os, sizeof os);
    msg_hello(&hello, os, proof);
    SecureZeroMemory(proof, sizeof proof);
    DWORD rc = hello.failed ? ERROR_OUTOFMEMORY
                            : WinHttpWebSocketSend(s->ws, WINHTTP_WEB_SOCKET_UTF8_MESSAGE_BUFFER_TYPE, hello.data, (DWORD)hello.len);
    SecureZeroMemory(hello.data, hello.len);
    sb_free(&hello);
    if (rc != NO_ERROR) goto done;

    why = "closed";
    for (;;) {
        int closed = 0;
        USHORT code = 0;
        char reason[124];
        long n = receive(s->ws, buf, MESSAGE_MAX, &closed, &code, reason, sizeof reason);
        if (n < 0) {
            if (closed) {
                why = close_reason(code, reason);
                log_line("closed by the server: %u", code);
            } else if (!s->welcomed) {
                why = "no welcome";
            }
            break; /* a close is answered below */
        }
        if (n == 0) continue;
        server_msg msg;
        if (!server_msg_parse(buf, (size_t)n, &msg)) continue;
        s->last_heard = GetTickCount64();
        if (!s->welcomed) {
            if (msg.kind == MSG_ERROR && strcmp(msg.code, "protocol_unsupported") == 0) {
                why = "end:unsupported";
                break;
            }
            if (msg.kind != MSG_WELCOME) {
                why = "no welcome";
                break;
            }
            s->welcomed = 1;
            s->up_since = GetTickCount64();
            send_thread = CreateThread(NULL, 0, sender, s, 0, NULL);
            if (!send_thread) break;
            EnterCriticalSection(&link_lock);
            if (!s->over) {
                live = s;
                up = 1;
            }
            LeaveCriticalSection(&link_lock);
            log_line("connected, protocol %d", msg.protocol);
            if (cb.welcome) cb.welcome(&msg);
            continue;
        }
        if (msg.kind == MSG_PING) {
            send_simple(s, "pong");
        } else if (msg.kind == MSG_BYE) {
            if (strcmp(msg.reason, "shutdown") == 0 || strcmp(msg.reason, "disabled") == 0) {
                why = strcmp(msg.reason, "shutdown") == 0 ? "end:shutdown" : "end:disabled";
                break;
            }
        } else if (msg.kind != MSG_PONG && cb.message) {
            cb.message(&msg);
        }
        if (stopping) break;
    }
done:
    EnterCriticalSection(&link_lock);
    if (live == s) {
        live = NULL;
        up = 0;
    }
    if (current == s) current = NULL; /* link_stop cannot reach it now: only its own threads use the WebSocket */
    LeaveCriticalSection(&link_lock);
    if (s->welcomed) *held = GetTickCount64() - s->up_since;
    if (s->ws && !s->closed) hang_up(s, 1000); /* our side ends it, or we answer the server's close */
    s->over = 1;
    if (s->wake) SetEvent(s->wake);
    if (s->tick) SetEvent(s->tick);
    int gone = 1;
    if (send_thread) {
        gone &= WaitForSingleObject(send_thread, THREAD_WAIT_MS) == WAIT_OBJECT_0;
        CloseHandle(send_thread);
    }
    if (tick_thread) {
        gone &= WaitForSingleObject(tick_thread, THREAD_WAIT_MS) == WAIT_OBJECT_0;
        CloseHandle(tick_thread);
    }
    free(buf);
    if (!gone) {
        /* A thread still in a call on the WebSocket: its handles stay open and the session is left to it. */
        log_line("a thread of the connection did not end: the connection is left as it is");
        return why;
    }
    if (s->ws && !s->closed) hang_up(s, 1000); /* refused above while a send was under way; none is now */
    if (s->ws) WinHttpCloseHandle(s->ws);
    for (item *it = s->head; it;) {
        item *next = it->next;
        free(it);
        it = next;
    }
    if (s->wake) CloseHandle(s->wake);
    if (s->tick) CloseHandle(s->tick);
    DeleteCriticalSection(&s->close_lock);
    free(s);
    if (req) WinHttpCloseHandle(req);
    if (conn) WinHttpCloseHandle(conn);
    if (http) WinHttpCloseHandle(http);
    return why;
}

static DWORD WINAPI run(LPVOID unused) {
    (void)unused;
    ULONGLONG last_up = GetTickCount64(); /* the start counts: ten minutes from here */
    DWORD delay = 500;
    while (!stopping) {
        ULONGLONG held = 0;
        const char *why = session_run(&held);
        log_line("session ended: %s", why);
        if (stopping) break;
        if (strncmp(why, "end:", 4) == 0) {
            if (cb.ended) cb.ended(why + 4);
            return 0;
        }
        if (held >= HELD_MS) {
            last_up = GetTickCount64();
            delay = 500;
        }
        if (cb.lost) cb.lost(why);
        if (GetTickCount64() - last_up > GIVE_UP_MS) {
            if (cb.ended) cb.ended("unreachable");
            return 0;
        }
        if (WaitForSingleObject(stop_event, delay + (DWORD)(GetTickCount64() % 250)) != WAIT_TIMEOUT) break;
        delay = delay * 2 > 10000 ? 10000 : delay * 2;
    }
    return 0;
}

/* -- starting and stopping ------------------------------------------------------------------- */

static int crack(const wchar_t *url, unsigned *out_port) {
    URL_COMPONENTS parts;
    memset(&parts, 0, sizeof parts);
    parts.dwStructSize = sizeof parts;
    parts.lpszHostName = host;
    parts.dwHostNameLength = sizeof host / sizeof *host;
    parts.lpszUrlPath = path;
    parts.dwUrlPathLength = sizeof path / sizeof *path;
    /* WinHttpCrackUrl knows http and https only: ws is http here, on localhost. */
    wchar_t http_url[512];
    if (!url || wcsncmp(url, L"ws://", 5) != 0 || wcslen(url) >= 500) return 0;
    swprintf(http_url, 512, L"http://%ls", url + 5);
    if (!WinHttpCrackUrl(http_url, 0, 0, &parts) || !parts.nPort) return 0;
    /* This machine only: whoever answers gets the hello and the audio. */
    if (_wcsicmp(host, L"127.0.0.1") != 0 && _wcsicmp(host, L"localhost") != 0 && wcscmp(host, L"[::1]") != 0 &&
        wcscmp(host, L"::1") != 0)
        return 0;
    port = parts.nPort;
    *out_port = port;
    return 1;
}

int link_parse(const wchar_t *url, unsigned *out_port) {
    return crack(url, out_port);
}

int link_start(const wchar_t *url, const wchar_t *token, link_callbacks callbacks) {
    unsigned p;
    if (!crack(url, &p)) return 0;
    int n = token && *token ? WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, token, -1, (char *)key, sizeof key, NULL, NULL) : 0;
    if (n <= 1) return 0;
    key_len = (size_t)n - 1;
    cb = callbacks;
    InitializeCriticalSection(&link_lock);
    stop_event = CreateEventW(NULL, TRUE, FALSE, NULL);
    if (!stop_event) return 0;
    thread = CreateThread(NULL, 0, run, NULL, 0, NULL);
    return thread != NULL;
}

void link_stop(void) {
    if (!thread) return;
    stopping = 1;
    SetEvent(stop_event); /* the wait between two attempts ends */
    EnterCriticalSection(&link_lock);
    if (current) hang_up(current, 1001); /* going away; its receive ends, then the run thread */
    LeaveCriticalSection(&link_lock);
    /* Still connecting (WinHTTP's waits, 5 s at most), it goes on without us: it sends nothing more,
     * and the process ends. */
    if (WaitForSingleObject(thread, STOP_WAIT_MS) == WAIT_OBJECT_0) SecureZeroMemory(key, sizeof key);
    else log_line("the connection's thread did not end in time");
    CloseHandle(thread);
    thread = NULL;
}
