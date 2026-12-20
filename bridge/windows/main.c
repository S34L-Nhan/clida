/* clida-voice.exe: the Windows host bridge of CLIDA's voice input (bridge/PROTOCOL.md).
 *
 * Started by the CLIDA server (clida/voice/launch.py) with CLIDA_BRIDGE_URL and CLIDA_BRIDGE_TOKEN in
 * its environment. It registers the hotkey (RegisterHotKey: Windows reports only that combination,
 * no keyboard hook), reports it pressed and let go of, and records on the server's command; what to
 * make of a key (held or toggled, how long) the server decides. One runs at a time. It ends on the
 * server's bye, when the server refuses it, when another bridge takes over, after ten minutes without
 * reaching the server, and from its icon's menu.
 *
 * clida-voice.exe --selftest <messages.json> <result file> checks the parsing and framing against the
 * examples the server's tests use (tests/test_voice_platform.py runs it). --devices <file> writes the
 * microphones it sees, one a line, and whether Windows denies them. */

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#include "link.h"
#include "log.h"
#include "mic.h"
#include "protocol.h"
#include "tray.h"

#define WM_APP_CONFIG (WM_APP + 2)
#define WM_APP_READY (WM_APP + 3)
#define WM_APP_RECORDING (WM_APP + 4)
#define WM_APP_MIC_ERROR (WM_APP + 5)
#define WM_APP_FOCUS (WM_APP + 6)
#define WM_APP_LOST (WM_APP + 7)
#define WM_APP_ENDED (WM_APP + 8)
#define HOTKEY_ID 0x4C44
#define TIMER_KEY 1
#define TIMER_WATCH 2

static HWND window;
static UINT taskbar_created;
static int german;
static CRITICAL_SECTION lock;

/* The config the server sent, guarded by lock. */
static char cfg_hotkey[48] = "ctrl+alt+space";
static char cfg_device[256] = "";
static int cfg_max_seconds = 120;

/* The hotkey as registered, on the window's thread. */
static hotkey_t registered;
static const char *hotkey_state = "invalid";
static int held;

/* The recording, guarded by lock. */
static long recording = -1;
static unsigned long seq;
static ULONGLONG began;

static const wchar_t *T(const wchar_t *de, const wchar_t *en) { return german ? de : en; }

/* -- the log ------------------------------------------------------------------------------- */

#define LOG_MAX (256 * 1024)
static HANDLE log_file = INVALID_HANDLE_VALUE;
static CRITICAL_SECTION log_lock;
static DWORD log_size;

void log_open(void) {
    wchar_t path[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, path, MAX_PATH);
    if (!n || n >= MAX_PATH) return;
    wchar_t *slash = wcsrchr(path, L'\\');
    if (!slash || (size_t)(slash - path) + 12 >= MAX_PATH) return;
    wcscpy(slash + 1, L"bridge.log");
    InitializeCriticalSection(&log_lock);
    log_file = CreateFileW(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
}

void log_line(const char *format, ...) {
    if (log_file == INVALID_HANDLE_VALUE) return;
    char line[512];
    SYSTEMTIME t;
    GetLocalTime(&t);
    int n = snprintf(line, sizeof line, "%04u-%02u-%02u %02u:%02u:%02u.%03u ", t.wYear, t.wMonth, t.wDay, t.wHour, t.wMinute,
                     t.wSecond, t.wMilliseconds);
    va_list args;
    va_start(args, format);
    int m = vsnprintf(line + n, sizeof line - (size_t)n - 2, format, args);
    va_end(args);
    size_t len = (size_t)n + (m < 0 ? 0 : (size_t)m < sizeof line - (size_t)n - 2 ? (size_t)m : sizeof line - (size_t)n - 3);
    line[len++] = '\r';
    line[len++] = '\n';
    EnterCriticalSection(&log_lock);
    DWORD written = 0;
    if (log_size + len <= LOG_MAX && WriteFile(log_file, line, (DWORD)len, &written, NULL)) log_size += written;
    LeaveCriticalSection(&log_lock);
}

static void send_json(sbuf *b) {
    if (!b->failed) link_send_text(b->data, b->len);
    sb_free(b);
}

/* -- the server's messages (on the link's thread) ----------------------------------------- */

static void on_frame(const unsigned char *pcm, size_t len, void *user) {
    long id = (long)(INT_PTR)user;
    unsigned long n;
    EnterCriticalSection(&lock);
    if (recording != id) {
        LeaveCriticalSection(&lock);
        return;
    }
    n = seq++;
    LeaveCriticalSection(&lock);
    unsigned char frame[AUDIO_HEADER + FRAME_BYTES];
    if (len > FRAME_BYTES) len = FRAME_BYTES;
    link_send_binary(frame, audio_pack((unsigned)id, n, pcm, len, frame));
}

static void start_recording(long id) {
    char device[256];
    EnterCriticalSection(&lock);
    recording = id;
    seq = 0;
    began = GetTickCount64();
    strcpy(device, cfg_device);
    LeaveCriticalSection(&lock);
    const char *error = mic_start(device, on_frame, (void *)(INT_PTR)id);
    sbuf b;
    sb_init(&b);
    if (error) {
        log_line("recording %ld: %s", id, error);
        EnterCriticalSection(&lock);
        recording = -1;
        LeaveCriticalSection(&lock);
        msg_error(&b, error, error);
        send_json(&b);
        PostMessageW(window, WM_APP_MIC_ERROR, strcmp(error, "mic_denied") == 0, 0);
        return;
    }
    msg_rec_started(&b, (unsigned)id);
    send_json(&b);
    PostMessageW(window, WM_APP_RECORDING, 0, 0);
}

static void stop_recording(long id, const char *reason) {
    EnterCriticalSection(&lock);
    int ours = recording == id;
    LeaveCriticalSection(&lock);
    if (!ours) return;
    mic_stop(1); /* the rest of the audio goes out before rec.ended */
    unsigned long frames;
    EnterCriticalSection(&lock);
    recording = -1;
    frames = seq;
    LeaveCriticalSection(&lock);
    sbuf b;
    sb_init(&b);
    msg_rec_ended(&b, (unsigned)id, frames, reason);
    send_json(&b);
    PostMessageW(window, WM_APP_READY, 0, 0);
}

static void drop_recording(void) {
    EnterCriticalSection(&lock);
    recording = -1;
    LeaveCriticalSection(&lock);
    mic_stop(0);
}

static void take_config(const server_msg *msg) {
    if (!msg->has_config) return;
    EnterCriticalSection(&lock);
    strcpy(cfg_hotkey, msg->hotkey);
    strcpy(cfg_device, msg->device);
    cfg_max_seconds = msg->max_seconds;
    LeaveCriticalSection(&lock);
    PostMessageW(window, WM_APP_CONFIG, 0, 0);
}

static void on_welcome(const server_msg *msg) {
    take_config(msg);
}

static void on_message(const server_msg *msg) {
    switch (msg->kind) {
        case MSG_CONFIG:
            take_config(msg);
            break;
        case MSG_REC_START:
            if (msg->id >= 0 && msg->id <= 0xFFFF) start_recording((long)msg->id);
            break;
        case MSG_REC_STOP:
            stop_recording((long)msg->id, "stopped");
            break;
        case MSG_REC_CANCEL: {
            EnterCriticalSection(&lock);
            int ours = recording == msg->id;
            if (ours) recording = -1;
            LeaveCriticalSection(&lock);
            if (ours) {
                mic_stop(0);
                PostMessageW(window, WM_APP_READY, 0, 0);
            }
            break;
        }
        case MSG_FOCUS:
            PostMessageW(window, WM_APP_FOCUS, 0, 0);
            break;
        default:
            break; /* a type this bridge does not know */
    }
}

static void on_lost(const char *why) {
    (void)why;
    PostMessageW(window, WM_APP_LOST, 0, 0);
}

static void on_ended(const char *why) {
    log_line("ends: %s", why);
    PostMessageW(window, WM_APP_ENDED, strcmp(why, "unsupported") == 0, 0);
}

/* -- the window's thread ------------------------------------------------------------------- */

static void show_ready(void) {
    if (!link_up()) return;
    if (strcmp(hotkey_state, "registered") != 0) {
        tray_show(TRAY_PROBLEM, T(L"Tastenkombination nicht registriert", L"hotkey not registered"));
        return;
    }
    wchar_t text[96];
    swprintf(text, 96, L"%ls%hs", T(L"bereit, ", L"ready, "), registered.normal);
    tray_show(TRAY_READY, text);
}

static void apply_config(void) {
    char wanted[48];
    EnterCriticalSection(&lock);
    strcpy(wanted, cfg_hotkey);
    LeaveCriticalSection(&lock);
    if (strcmp(hotkey_state, "registered") != 0 || strcmp(registered.normal, wanted) != 0) {
        if (strcmp(hotkey_state, "registered") == 0) UnregisterHotKey(window, HOTKEY_ID);
        hotkey_t key;
        if (!hotkey_parse(wanted, &key)) {
            hotkey_state = "invalid";
        } else if (!RegisterHotKey(window, HOTKEY_ID, key.mods | MOD_NOREPEAT, key.vk)) {
            hotkey_state = "taken";
        } else {
            hotkey_state = "registered";
            registered = key;
        }
        log_line("hotkey %s: %s", wanted, hotkey_state);
        if (strcmp(hotkey_state, "registered") != 0) {
            wchar_t text[160];
            swprintf(text, 160, strcmp(hotkey_state, "taken") == 0
                                    ? T(L"Die Tastenkombination %hs ist schon belegt.", L"The key combination %hs is taken already.")
                                    : T(L"Diese Tastenkombination geht nicht: %hs", L"This key combination does not work: %hs"),
                     wanted);
            tray_tell(text);
        }
    }
    char names[MIC_DEVICES_MAX][128];
    const char *list[MIC_DEVICES_MAX];
    int count = mic_devices(names, MIC_DEVICES_MAX);
    for (int i = 0; i < count; i++) list[i] = names[i];
    char device[256];
    EnterCriticalSection(&lock);
    strcpy(device, cfg_device);
    LeaveCriticalSection(&lock);
    sbuf b;
    sb_init(&b);
    msg_status(&b, mic_denied() ? "denied" : count == 0 ? "missing" : "ok", hotkey_state, list, count, device);
    send_json(&b);
    show_ready();
}

static void key(int down) {
    if (!link_up()) {
        if (down) tray_tell(T(L"CLIDA ist nicht erreichbar.", L"CLIDA cannot be reached."));
        return;
    }
    sbuf b;
    sb_init(&b);
    msg_hotkey(&b, down);
    send_json(&b);
}

typedef struct {
    long id;
} stop_job;

static DWORD WINAPI stop_later(LPVOID param) {
    stop_job *job = param;
    stop_recording(job->id, "max_length");
    free(job);
    return 0;
}

/* Twice a second: a recording too long, or a microphone that stopped delivering (pulled out). */
static void watch(void) {
    EnterCriticalSection(&lock);
    long id = recording;
    ULONGLONG since = began;
    int max = cfg_max_seconds;
    unsigned long frames = seq;
    LeaveCriticalSection(&lock);
    if (id < 0) return;
    if (GetTickCount64() - since > (ULONGLONG)(max + 1) * 1000) {
        stop_job *job = malloc(sizeof *job);
        if (job) {
            job->id = id;
            HANDLE t = CreateThread(NULL, 0, stop_later, job, 0, NULL);
            if (t) CloseHandle(t);
            else free(job);
        }
    } else if (mic_silent_ms() > 2000) {
        log_line("recording %ld: no audio from the device", id);
        drop_recording();
        sbuf b;
        sb_init(&b);
        msg_error(&b, "mic_error", "no audio from the device");
        send_json(&b);
        sb_init(&b);
        msg_rec_ended(&b, (unsigned)id, frames, "error");
        send_json(&b);
        show_ready();
    }
}

static void quit(void);

/* The icon's menu: a microphone chosen there goes to the server, which keeps it as the setting and
 * sends it back as config (when not connected, the choice cannot be kept, so the menu shows none). */
static void menu(void) {
    char names[MIC_DEVICES_MAX][128];
    int count = mic_devices(names, MIC_DEVICES_MAX);
    char device[256];
    EnterCriticalSection(&lock);
    strcpy(device, cfg_device);
    LeaveCriticalSection(&lock);
    int current = -1;
    for (int i = 0; i < count && current < 0; i++)
        if (mic_matches(names[i], device)) current = i;
    int chosen = tray_menu(window, T(L"Beenden", L"Quit"), T(L"Mikrofon", L"Microphone"),
                           T(L"Standard von Windows", L"Windows default"), names, link_up() ? count : 0, current);
    if (chosen == ID_QUIT) {
        quit();
    } else if (chosen >= ID_MIC && chosen <= ID_MIC + count && link_up()) {
        sbuf b;
        sb_init(&b);
        msg_device(&b, chosen == ID_MIC ? "" : names[chosen - ID_MIC - 1]);
        send_json(&b);
        log_line("microphone chosen in the menu: %d", chosen - ID_MIC);
    }
}

static void quit(void) {
    link_stop();
    drop_recording();
    KillTimer(window, TIMER_WATCH);
    if (strcmp(hotkey_state, "registered") == 0) UnregisterHotKey(window, HOTKEY_ID);
    tray_remove();
    DestroyWindow(window);
}

static LRESULT CALLBACK proc(HWND w, UINT message, WPARAM wp, LPARAM lp) {
    switch (message) {
        case WM_HOTKEY:
            if (wp == HOTKEY_ID && !held) {
                held = 1;
                SetTimer(w, TIMER_KEY, 15, NULL);
                key(1);
            }
            return 0;
        case WM_TIMER:
            if (wp == TIMER_KEY && !(GetAsyncKeyState((int)registered.vk) & 0x8000)) {
                KillTimer(w, TIMER_KEY);
                held = 0;
                key(0);
            } else if (wp == TIMER_WATCH) {
                watch();
            }
            return 0;
        case WM_APP_TRAY:
            if (LOWORD(lp) == WM_RBUTTONUP || LOWORD(lp) == WM_CONTEXTMENU || LOWORD(lp) == WM_LBUTTONUP) menu();
            return 0;
        case WM_APP_CONFIG:
            apply_config();
            return 0;
        case WM_APP_READY:
            show_ready();
            return 0;
        case WM_APP_RECORDING:
            tray_show(TRAY_RECORDING, T(L"nimmt auf", L"recording"));
            return 0;
        case WM_APP_MIC_ERROR:
            tray_show(TRAY_PROBLEM, wp ? T(L"Mikrofon in Windows gesperrt", L"microphone blocked by Windows")
                                       : T(L"Mikrofon nicht verfügbar", L"microphone not available"));
            return 0;
        case WM_APP_FOCUS:
            tray_focus_clida();
            return 0;
        case WM_APP_LOST:
            drop_recording();
            tray_show(TRAY_OFFLINE, T(L"CLIDA nicht erreichbar", L"CLIDA not reached"));
            return 0;
        case WM_APP_ENDED:
            if (wp) tray_tell(T(L"Diese Voice-Bridge passt nicht zur CLIDA-Version: clida voice install baut sie neu.",
                                L"This voice bridge does not fit the CLIDA version: clida voice install builds it anew."));
            quit();
            return 0;
        case WM_DESTROY:
            PostQuitMessage(0);
            return 0;
        default:
            if (message == taskbar_created && taskbar_created) tray_add(w); /* Explorer started anew */
            return DefWindowProcW(w, message, wp, lp);
    }
}

/* -- the self-test ------------------------------------------------------------------------- */

static int selftest(const wchar_t *fixtures, const wchar_t *result) {
    FILE *in = _wfopen(fixtures, L"rb");
    if (!in) return 2;
    char *text = NULL;
    size_t len = 0, cap = 0;
    for (;;) {
        if (len + 4096 > cap) {
            cap = cap ? cap * 2 : 65536;
            char *more = realloc(text, cap);
            if (!more) {
                free(text);
                fclose(in);
                return 2;
            }
            text = more;
        }
        size_t got = fread(text + len, 1, cap - len, in);
        len += got;
        if (got == 0) break;
    }
    fclose(in);
    sbuf log;
    sb_init(&log);
    int failed = selftest_run(text, len, &log);
    free(text);
    FILE *out = _wfopen(result, L"wb");
    if (out) {
        if (log.data) fwrite(log.data, 1, log.len, out);
        fclose(out);
    }
    sb_free(&log);
    return failed ? 1 : 0;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command, int show) {
    (void)previous; (void)command; (void)show;
    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (argv && argc >= 4 && wcscmp(argv[1], L"--selftest") == 0) return selftest(argv[2], argv[3]);
    if (argv && argc >= 3 && wcscmp(argv[1], L"--devices") == 0) {
        char names[MIC_DEVICES_MAX][128];
        int count = mic_devices(names, MIC_DEVICES_MAX);
        FILE *out = _wfopen(argv[2], L"wb");
        if (!out) return 2;
        for (int i = 0; i < count; i++) fprintf(out, "%s\n", names[i]);
        fprintf(out, mic_denied() ? "(denied)\n" : "(allowed)\n");
        fclose(out);
        return 0;
    }

    wchar_t url[512], token[256];
    if (!GetEnvironmentVariableW(L"CLIDA_BRIDGE_URL", url, 512) || !GetEnvironmentVariableW(L"CLIDA_BRIDGE_TOKEN", token, 256))
        return 2; /* started by hand: nothing to connect to */
    SetEnvironmentVariableW(L"CLIDA_BRIDGE_TOKEN", NULL);
    HANDLE single = CreateMutexW(NULL, TRUE, L"Local\\clida-voice-bridge");
    if (!single || GetLastError() == ERROR_ALREADY_EXISTS) return 0; /* one runs already; it reconnects by itself */
    german = PRIMARYLANGID(GetUserDefaultUILanguage()) == LANG_GERMAN;
    InitializeCriticalSection(&lock);
    log_open();
    log_line("clida-voice %s starts", BRIDGE_VERSION);

    WNDCLASSW wc;
    memset(&wc, 0, sizeof wc);
    wc.lpfnWndProc = proc;
    wc.hInstance = instance;
    wc.lpszClassName = L"clida-voice";
    RegisterClassW(&wc);
    /* A hidden top-level window (never shown): the hotkey, the icon's clicks and its menu need one. */
    window = CreateWindowExW(0, wc.lpszClassName, L"CLIDA voice", WS_OVERLAPPED, 0, 0, 0, 0, NULL, NULL, instance, NULL);
    if (!window) return 2;
    taskbar_created = RegisterWindowMessageW(L"TaskbarCreated");
    tray_add(window);
    tray_show(TRAY_OFFLINE, T(L"CLIDA nicht erreichbar", L"CLIDA not reached"));
    SetTimer(window, TIMER_WATCH, 500, NULL);
    link_callbacks callbacks = { on_welcome, on_message, on_lost, on_ended };
    if (!link_start(url, token, callbacks)) {
        quit();
        return 2;
    }
    SecureZeroMemory(token, sizeof token);
    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    LocalFree(argv);
    CloseHandle(single);
    return 0;
}
