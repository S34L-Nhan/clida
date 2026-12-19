/* The connection to the CLIDA server (bridge/PROTOCOL.md): the upgrade with the bridge's token (and
 * no proxy: a company proxy must not see localhost), hello and welcome, pings both ways, a thread
 * that sends what is queued, and a new attempt after the connection breaks (half a second, then
 * doubling up to ten, with a little chance in it). It gives up for good when the server refuses the
 * token (403), when no version fits (4001), when another bridge took over (4002), on the server's
 * bye, or after ten minutes without reaching it. */

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winhttp.h>

#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#include "link.h"
#include "log.h"

#define GIVE_UP_MS (10 * 60 * 1000)
#define PING_EVERY_MS 15000
#define SILENCE_MAX_MS 45000
#define WELCOME_WAIT_MS 10000
#define MESSAGE_MAX 65536

typedef struct item {
    struct item *next;
    int binary;
    size_t len;
    unsigned char data[];
} item;

static link_callbacks cb;
static wchar_t host[256], path[256], auth[512];
static INTERNET_PORT port;
static HANDLE thread;
static volatile LONG stopping, up;
static HINTERNET volatile current; /* the WebSocket of this session; whoever takes it closes it */
static CRITICAL_SECTION queue_lock;
static HANDLE queue_signal;
static item *queue_head, *queue_tail;
static volatile ULONGLONG last_heard;

static void close_current(void) {
    HINTERNET ws = InterlockedExchangePointer((PVOID volatile *)&current, NULL);
    if (ws) WinHttpCloseHandle(ws); /* also ends a receive or send waiting on it */
}

static void queue_clear(void) {
    EnterCriticalSection(&queue_lock);
    for (item *it = queue_head; it;) {
        item *next = it->next;
        free(it);
        it = next;
    }
    queue_head = queue_tail = NULL;
    LeaveCriticalSection(&queue_lock);
}

static void enqueue(int binary, const void *data, size_t len) {
    if (!up) return; /* a message for a connection that is gone means nothing to the next */
    item *it = malloc(sizeof *it + len);
    if (!it) return;
    it->next = NULL;
    it->binary = binary;
    it->len = len;
    memcpy(it->data, data, len);
    EnterCriticalSection(&queue_lock);
    if (queue_tail) queue_tail->next = it;
    else queue_head = it;
    queue_tail = it;
    LeaveCriticalSection(&queue_lock);
    SetEvent(queue_signal);
}

void link_send_text(const char *json, size_t len) { enqueue(0, json, len); }
void link_send_binary(const void *data, size_t len) { enqueue(1, data, len); }
int link_up(void) { return up != 0; }

static void send_simple(const char *type) {
    sbuf b;
    sb_init(&b);
    msg_simple(&b, type);
    if (!b.failed) link_send_text(b.data, b.len);
    sb_free(&b);
}

/* -- the threads of a session ------------------------------------------------------------- */

static volatile LONG session_over;

static DWORD WINAPI sender(LPVOID unused) {
    (void)unused;
    while (!session_over) {
        WaitForSingleObject(queue_signal, 500);
        for (;;) {
            EnterCriticalSection(&queue_lock);
            item *it = queue_head;
            if (it) {
                queue_head = it->next;
                if (!queue_head) queue_tail = NULL;
            }
            LeaveCriticalSection(&queue_lock);
            if (!it) break;
            HINTERNET ws = current;
            DWORD rc = ws ? WinHttpWebSocketSend(ws, it->binary ? WINHTTP_WEB_SOCKET_BINARY_MESSAGE_BUFFER_TYPE
                                                                : WINHTTP_WEB_SOCKET_UTF8_MESSAGE_BUFFER_TYPE,
                                                 it->data, (DWORD)it->len)
                         : ERROR_INVALID_HANDLE;
            free(it);
            if (rc != NO_ERROR) {
                close_current(); /* the receiver ends the session */
                return 0;
            }
        }
    }
    return 0;
}

static volatile LONG welcomed;

static DWORD WINAPI ticker(LPVOID unused) {
    (void)unused;
    ULONGLONG began = GetTickCount64(), last_ping = began;
    while (!session_over) {
        Sleep(250);
        ULONGLONG now = GetTickCount64();
        if (!welcomed && now - began > WELCOME_WAIT_MS) {
            close_current();
            return 0;
        }
        if (welcomed && now - last_heard > SILENCE_MAX_MS) {
            close_current(); /* a server that went silent: connect anew */
            return 0;
        }
        if (welcomed && now - last_ping >= PING_EVERY_MS) {
            last_ping = now;
            send_simple("ping");
        }
    }
    return 0;
}

/* The next text message into buf (NUL-terminated); its length, 0 for a binary one (skipped), -1
 * when the socket closed or broke (*closed: it closed, with *code). */
static long receive(HINTERNET ws, char *buf, size_t cap, int *closed, USHORT *code) {
    size_t len = 0;
    for (;;) {
        DWORD got = 0;
        WINHTTP_WEB_SOCKET_BUFFER_TYPE type;
        if (len >= cap - 1) return -1; /* longer than any message of the protocol */
        DWORD rc = WinHttpWebSocketReceive(ws, buf + len, (DWORD)(cap - 1 - len), &got, &type);
        if (rc != NO_ERROR) return -1;
        if (type == WINHTTP_WEB_SOCKET_CLOSE_BUFFER_TYPE) {
            BYTE reason[128];
            DWORD reason_len = 0;
            *closed = 1;
            if (WinHttpWebSocketQueryCloseStatus(ws, code, reason, sizeof reason, &reason_len) != NO_ERROR) *code = 0;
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

static const char *close_reason(USHORT code) {
    switch (code) {
        case CLOSE_UNSUPPORTED: return "end:unsupported";
        case CLOSE_REPLACED: return "end:replaced";
        case 1001: return "end:shutdown";
        default: return "closed";
    }
}

/* One connection, from connecting to its end. Returns why it ended; "end:..." for good. */
static const char *session(int *reached) {
    const char *why = "cannot connect";
    HINTERNET http = NULL, conn = NULL, req = NULL, ws = NULL;
    HANDLE send_thread = NULL, tick_thread = NULL;
    char *buf = NULL;
    session_over = 0;
    welcomed = 0;
    http = WinHttpOpen(L"clida-voice", WINHTTP_ACCESS_TYPE_NO_PROXY, WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
    if (!http) goto done;
    /* Short, for the upgrade: right after the server starts, WSL's relay may take the connection
     * before it knows the port, and never answer. The WebSocket's own wait is set below. */
    WinHttpSetTimeouts(http, 5000, 5000, 5000, 5000);
    conn = WinHttpConnect(http, host, port, 0);
    if (!conn) goto done;
    req = WinHttpOpenRequest(conn, L"GET", path, NULL, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, 0);
    if (!req) goto done;
    if (!WinHttpSetOption(req, WINHTTP_OPTION_UPGRADE_TO_WEB_SOCKET, NULL, 0)) goto done;
    DWORD answer_wait = 5000; /* the headers of the answer have a limit of their own (90 s otherwise) */
    WinHttpSetOption(req, WINHTTP_OPTION_RECEIVE_RESPONSE_TIMEOUT, &answer_wait, sizeof answer_wait);
    if (!WinHttpAddRequestHeaders(req, auth, (DWORD)-1L, WINHTTP_ADDREQ_FLAG_ADD)) goto done;
    if (!WinHttpSendRequest(req, WINHTTP_NO_ADDITIONAL_HEADERS, 0, NULL, 0, 0, 0) || !WinHttpReceiveResponse(req, NULL)) {
        log_line("connect: no answer (error %lu)", GetLastError());
        goto done;
    }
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
    ws = WinHttpWebSocketCompleteUpgrade(req, 0);
    if (!ws) {
        log_line("connect: upgrade failed (error %lu)", GetLastError());
        goto done;
    }
    WinHttpCloseHandle(req);
    req = NULL;
    current = ws;
    /* No time limit for a message: the server pings every 15 s, and the ticker ends a connection
     * that stays silent for 45. */
    DWORD unlimited = 0;
    WinHttpSetOption(ws, WINHTTP_OPTION_RECEIVE_TIMEOUT, &unlimited, sizeof unlimited);

    sbuf hello;
    sb_init(&hello);
    {
        wchar_t version[64] = L"";
        DWORD major = 0, minor = 0, kind, len = sizeof major;
        wchar_t build[32] = L"";
        DWORD blen = sizeof build;
        const wchar_t *key = L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion";
        if (RegGetValueW(HKEY_LOCAL_MACHINE, key, L"CurrentMajorVersionNumber", RRF_RT_REG_DWORD, &kind, &major, &len) == ERROR_SUCCESS &&
            RegGetValueW(HKEY_LOCAL_MACHINE, key, L"CurrentBuildNumber", RRF_RT_REG_SZ, &kind, build, &blen) == ERROR_SUCCESS) {
            len = sizeof minor;
            RegGetValueW(HKEY_LOCAL_MACHINE, key, L"CurrentMinorVersionNumber", RRF_RT_REG_DWORD, &kind, &minor, &len);
            swprintf(version, 64, L"windows %lu.%lu.%ls", major, minor, build);
        } else {
            wcscpy(version, L"windows");
        }
        char os[64];
        WideCharToMultiByte(CP_UTF8, 0, version, -1, os, sizeof os, NULL, NULL);
        msg_hello(&hello, os);
    }
    DWORD rc = hello.failed ? ERROR_OUTOFMEMORY
                            : WinHttpWebSocketSend(ws, WINHTTP_WEB_SOCKET_UTF8_MESSAGE_BUFFER_TYPE, hello.data, (DWORD)hello.len);
    sb_free(&hello);
    if (rc != NO_ERROR) goto done;

    tick_thread = CreateThread(NULL, 0, ticker, NULL, 0, NULL);
    buf = malloc(MESSAGE_MAX);
    if (!buf || !tick_thread) goto done;
    why = "closed";
    for (;;) {
        int closed = 0;
        USHORT code = 0;
        long n = receive(ws, buf, MESSAGE_MAX, &closed, &code);
        if (n < 0) {
            if (closed) why = close_reason(code);
            else if (!welcomed) why = "no welcome";
            break;
        }
        if (n == 0) continue;
        server_msg msg;
        if (!server_msg_parse(buf, (size_t)n, &msg)) continue;
        last_heard = GetTickCount64();
        if (!welcomed) {
            if (msg.kind == MSG_ERROR && strcmp(msg.code, "protocol_unsupported") == 0) {
                why = "end:unsupported";
                break;
            }
            if (msg.kind != MSG_WELCOME) {
                why = "no welcome";
                break;
            }
            welcomed = 1;
            *reached = 1;
            up = 1;
            log_line("connected, protocol %d", msg.protocol);
            send_thread = CreateThread(NULL, 0, sender, NULL, 0, NULL);
            if (cb.welcome) cb.welcome(&msg);
            continue;
        }
        if (msg.kind == MSG_PING) {
            send_simple("pong");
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
    up = 0;
    session_over = 1;
    close_current();
    if (send_thread) {
        SetEvent(queue_signal);
        WaitForSingleObject(send_thread, 5000);
        CloseHandle(send_thread);
    }
    if (tick_thread) {
        WaitForSingleObject(tick_thread, 5000);
        CloseHandle(tick_thread);
    }
    queue_clear();
    free(buf);
    if (req) WinHttpCloseHandle(req);
    if (conn) WinHttpCloseHandle(conn);
    if (http) WinHttpCloseHandle(http);
    return why;
}

static DWORD WINAPI run(LPVOID unused) {
    (void)unused;
    ULONGLONG last_up = GetTickCount64();
    DWORD delay = 500;
    while (!stopping) {
        int reached = 0;
        const char *why = session(&reached);
        log_line("session ended: %s", why);
        if (stopping) break;
        if (strncmp(why, "end:", 4) == 0) {
            if (cb.ended) cb.ended(why + 4);
            return 0;
        }
        if (reached) {
            last_up = GetTickCount64();
            delay = 500;
        }
        if (cb.lost) cb.lost(why);
        if (GetTickCount64() - last_up > GIVE_UP_MS) {
            if (cb.ended) cb.ended("unreachable");
            return 0;
        }
        Sleep(delay + (DWORD)(GetTickCount64() % 250));
        delay = delay * 2 > 10000 ? 10000 : delay * 2;
    }
    return 0;
}

int link_start(const wchar_t *url, const wchar_t *token, link_callbacks callbacks) {
    URL_COMPONENTS parts;
    memset(&parts, 0, sizeof parts);
    parts.dwStructSize = sizeof parts;
    parts.lpszHostName = host;
    parts.dwHostNameLength = sizeof host / sizeof *host;
    parts.lpszUrlPath = path;
    parts.dwUrlPathLength = sizeof path / sizeof *path;
    /* WinHttpCrackUrl knows http and https only: ws is http here, on localhost. */
    wchar_t http_url[512];
    if (wcsncmp(url, L"ws://", 5) != 0 || wcslen(url) >= 500) return 0;
    swprintf(http_url, 512, L"http://%ls", url + 5);
    if (!WinHttpCrackUrl(http_url, 0, 0, &parts)) return 0;
    port = parts.nPort;
    if (swprintf(auth, sizeof auth / sizeof *auth, L"Authorization: Bearer %ls", token) < 0) return 0;
    cb = callbacks;
    InitializeCriticalSection(&queue_lock);
    queue_signal = CreateEventW(NULL, FALSE, FALSE, NULL);
    thread = CreateThread(NULL, 0, run, NULL, 0, NULL);
    return thread != NULL;
}

void link_stop(void) {
    stopping = 1;
    close_current();
    if (thread) {
        WaitForSingleObject(thread, 3000);
        CloseHandle(thread);
        thread = NULL;
    }
}
