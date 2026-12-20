/* clida-voice.exe: the Windows host bridge of CLIDA's voice input (bridge/PROTOCOL.md).
 *
 * Started by the CLIDA server (clida/voice/launch.py) with CLIDA_BRIDGE_URL and CLIDA_BRIDGE_TOKEN in
 * its environment. It registers the hotkey (RegisterHotKey: Windows reports only that combination,
 * no keyboard hook), reports it pressed and let go of, and records on the server's command; what to
 * make of a key (held or toggled, how long) the server decides. One runs for each server port: a new
 * one tells the one running for its port to end, and takes over (the server makes a new token each
 * time it starts, so the newest bridge has the one that works). It ends on the server's bye, when the
 * server refuses it, when another bridge takes over, after ten minutes without reaching the server,
 * and from its icon's menu.
 *
 * clida-voice.exe --selftest <messages.json> <result file> checks the parsing, framing and proofs
 * against the examples the server's tests use (tests/test_voice_platform.py runs it). --devices <file>
 * writes the microphones it sees, one a line, and whether Windows denies them. */

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <dbt.h>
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
#define WM_APP_SUCCEEDED (WM_APP + 9) /* a newer bridge for this port takes over */
#define HOTKEY_ID 0x4C44
#define TIMER_KEY 1
#define TIMER_WATCH 2
#define TIMER_DEVICES 3
#define TAKE_OVER_MS 5000 /* how long a new bridge waits for the old one to end */

static HWND window;
static UINT taskbar_created;
static int german;
static int quitting;
static CRITICAL_SECTION lock;

/* The config the server sent, guarded by lock. */
static char cfg_hotkey[48] = "ctrl+alt+space";
static char cfg_device[256] = "";
static int cfg_max_seconds = 120;

/* The microphones, as the window's thread last looked (on config, on a device change, with the
 * menu), and the one the setting names among them, guarded by lock: a recording starts with it at
 * once, without asking Windows for every device's name. */
static mic_device devices[MIC_DEVICES_MAX];
static int device_count = -1; /* not looked at yet */
static mic_device chosen;
static int have_chosen;

/* The hotkey as registered, on the window's thread. */
static hotkey_t registered;
static const char *hotkey_state = "invalid";
static char hotkey_tried[48]; /* the setting it was last registered from (or tried) */
static int held;

/* The recording (0: none) with its frames, guarded by lock. rec_ctl is held through a whole start or
 * stop, the microphone's opening and closing included: they never overlap, and of two that stop the
 * same recording (the server's rec.stop, the length's limit, the device gone silent) only the first
 * finds it. */
static CRITICAL_SECTION rec_ctl;
static int rec_id;
static unsigned long seq;
static ULONGLONG began;
static volatile LONG job_busy; /* a stop the watch began is under way: no second one */

static const wchar_t *T(const wchar_t *de, const wchar_t *en) { return german ? de : en; }

/* -- the log ------------------------------------------------------------------------------- */

#define LOG_MAX (256 * 1024)
static HANDLE log_file = INVALID_HANDLE_VALUE;
static CRITICAL_SECTION log_lock;
static DWORD log_size;

void log_open(unsigned port) {
    wchar_t path[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, path, MAX_PATH);
    if (!n || n >= MAX_PATH) return;
    wchar_t *slash = wcsrchr(path, L'\\');
    if (!slash || (size_t)(slash - path) + 20 >= MAX_PATH) return;
    wcscpy(slash + 1, L"bridge.log");
    InitializeCriticalSection(&log_lock);
    log_file = CreateFileW(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (log_file == INVALID_HANDLE_VALUE && GetLastError() == ERROR_SHARING_VIOLATION && port) {
        /* A bridge for another port (a test's server) writes bridge.log: this one gets a log of its own. */
        swprintf(slash + 1, 20, L"bridge-%u.log", port);
        log_file = CreateFileW(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    }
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

/* -- the recording (on the link's thread, and a job's) ------------------------------------- */

static void on_frame(const unsigned char *pcm, size_t len, void *user) {
    int id = (int)(INT_PTR)user;
    unsigned long n;
    EnterCriticalSection(&lock);
    if (rec_id != id) {
        LeaveCriticalSection(&lock);
        return;
    }
    n = seq++;
    LeaveCriticalSection(&lock);
    unsigned char frame[AUDIO_HEADER + FRAME_BYTES];
    if (len > FRAME_BYTES) len = FRAME_BYTES;
    link_send_binary(frame, audio_pack((unsigned)id, n, pcm, len, frame));
}

static const char *error_text(const char *code) {
    if (strcmp(code, "mic_denied") == 0) return "Windows denies desktop apps the microphone";
    if (strcmp(code, "mic_missing") == 0) return "no microphone";
    return "the microphone cannot be opened";
}

static void start_recording(int id) {
    EnterCriticalSection(&rec_ctl);
    EnterCriticalSection(&lock);
    rec_id = id;
    seq = 0;
    began = GetTickCount64();
    mic_device device = chosen;
    int have = have_chosen;
    LeaveCriticalSection(&lock);
    const char *error = mic_start(have ? &device : NULL, on_frame, (void *)(INT_PTR)id);
    sbuf b;
    sb_init(&b);
    if (error) {
        log_line("recording %d: %s", id, error);
        EnterCriticalSection(&lock);
        rec_id = 0;
        LeaveCriticalSection(&lock);
        msg_error(&b, error, error_text(error), (unsigned)id);
        send_json(&b);
        PostMessageW(window, WM_APP_MIC_ERROR, strcmp(error, "mic_denied") == 0, 0);
    } else {
        msg_rec_started(&b, (unsigned)id);
        send_json(&b);
        PostMessageW(window, WM_APP_RECORDING, 0, 0);
    }
    LeaveCriticalSection(&rec_ctl);
}

/* Whether id is the recording; then with rec_ctl held, else without. */
static int take(int id) {
    EnterCriticalSection(&rec_ctl);
    EnterCriticalSection(&lock);
    int ours = id && rec_id == id;
    LeaveCriticalSection(&lock);
    if (!ours) LeaveCriticalSection(&rec_ctl);
    return ours;
}

/* The end of the recording taken, with rec_ctl held: how many frames went out. Read after the
 * microphone stopped, so a buffer that came meanwhile is counted too. */
static unsigned long finish(void) {
    EnterCriticalSection(&lock);
    unsigned long frames = seq;
    rec_id = 0;
    LeaveCriticalSection(&lock);
    return frames;
}

/* rec.stop, or the length's limit: the rest of the audio goes out, then rec.ended. */
static void stop_recording(int id, const char *reason) {
    if (!take(id)) return;
    mic_stop(1);
    unsigned long frames = finish();
    sbuf b;
    sb_init(&b);
    msg_rec_ended(&b, (unsigned)id, frames, reason);
    send_json(&b);
    LeaveCriticalSection(&rec_ctl);
    PostMessageW(window, WM_APP_READY, 0, 0);
}

/* rec.cancel: the rest is dropped, nothing more is sent for it. */
static void cancel_recording(int id) {
    if (!take(id)) return;
    mic_stop(0);
    finish();
    LeaveCriticalSection(&rec_ctl);
    PostMessageW(window, WM_APP_READY, 0, 0);
}

/* The device stopped delivering (pulled out): the recording ends with an error the server is told of. */
static void fail_recording(int id) {
    if (!take(id)) return;
    if (mic_stalled()) { /* still: a late buffer may have come since the watch looked */
        log_line("recording %d: no audio from the device", id);
        mic_stop(0);
        unsigned long frames = finish();
        sbuf b;
        sb_init(&b);
        msg_error(&b, "mic_error", "no audio from the device", (unsigned)id);
        send_json(&b);
        sb_init(&b);
        msg_rec_ended(&b, (unsigned)id, frames, "error");
        send_json(&b);
        PostMessageW(window, WM_APP_READY, 0, 0);
    }
    LeaveCriticalSection(&rec_ctl);
}

/* The connection broke, or the bridge ends: a recording is dropped (the server dropped it already). */
static void drop_recording(void) {
    EnterCriticalSection(&lock);
    int id = rec_id;
    LeaveCriticalSection(&lock);
    if (!take(id)) return;
    mic_stop(0);
    finish();
    LeaveCriticalSection(&rec_ctl);
}

typedef struct {
    int id;
    int too_long; /* else: silent */
} job;

static DWORD WINAPI run_job(LPVOID param) {
    job *j = param;
    if (j->too_long) stop_recording(j->id, "max_length");
    else fail_recording(j->id);
    free(j);
    job_busy = 0;
    return 0;
}

/* The watch's stops run on a thread of their own: the window's thread must not wait for the microphone. */
static void spawn(int id, int too_long) {
    if (InterlockedCompareExchange(&job_busy, 1, 0) != 0) return; /* one under way: not another every half second */
    job *j = malloc(sizeof *j);
    HANDLE t = NULL;
    if (j) {
        j->id = id;
        j->too_long = too_long;
        t = CreateThread(NULL, 0, run_job, j, 0, NULL);
    }
    if (t) {
        CloseHandle(t);
    } else {
        free(j);
        job_busy = 0;
    }
}

/* -- the server's messages (on the link's thread) ----------------------------------------- */

static void take_config(const server_msg *msg, int welcome) {
    if (msg->has_config) {
        EnterCriticalSection(&lock);
        strcpy(cfg_hotkey, msg->hotkey);
        strcpy(cfg_device, msg->device);
        cfg_max_seconds = msg->max_seconds;
        LeaveCriticalSection(&lock);
    }
    PostMessageW(window, WM_APP_CONFIG, welcome, 0); /* a status goes back even without a config */
}

static void on_welcome(const server_msg *msg) {
    take_config(msg, 1);
}

/* A recording's id, 1 to 65535; 0 for one missing or out of range (stale: ignored). */
static int recording_id(const server_msg *msg) {
    return msg->id >= 1 && msg->id <= 0xFFFF ? (int)msg->id : 0;
}

static void on_message(const server_msg *msg) {
    int id = recording_id(msg);
    switch (msg->kind) {
        case MSG_CONFIG:
            take_config(msg, 0);
            break;
        case MSG_REC_START:
            if (id) start_recording(id);
            break;
        case MSG_REC_STOP:
            if (id) stop_recording(id, "stopped");
            break;
        case MSG_REC_CANCEL:
            if (id) cancel_recording(id);
            break;
        case MSG_FOCUS:
            PostMessageW(window, WM_APP_FOCUS, 0, 0);
            break;
        default:
            break; /* a type this bridge does not know */
    }
}

static void on_lost(const char *why) {
    (void)why;
    drop_recording();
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

static void register_hotkey(const char *wanted, int tell) {
    hotkey_t parsed;
    int valid = hotkey_parse(wanted, &parsed);
    int was = strcmp(hotkey_state, "registered") == 0;
    snprintf(hotkey_tried, sizeof hotkey_tried, "%s", wanted);
    if (valid && was && strcmp(parsed.normal, registered.normal) == 0) return; /* the same key, written otherwise */
    if (held) { /* let go of, as far as the server knows: the key it was is no hotkey any more */
        KillTimer(window, TIMER_KEY);
        held = 0;
        key(0);
    }
    if (was) UnregisterHotKey(window, HOTKEY_ID);
    if (!valid) {
        hotkey_state = "invalid";
    } else if (!RegisterHotKey(window, HOTKEY_ID, parsed.mods | MOD_NOREPEAT, parsed.vk)) {
        hotkey_state = "taken";
    } else {
        hotkey_state = "registered";
        registered = parsed;
    }
    log_line("hotkey %s: %s", wanted, hotkey_state);
    if (tell && strcmp(hotkey_state, "registered") != 0) {
        wchar_t text[160];
        swprintf(text, 160, strcmp(hotkey_state, "taken") == 0
                                ? T(L"Die Tastenkombination %hs ist schon belegt.", L"The key combination %hs is taken already.")
                                : T(L"Diese Tastenkombination geht nicht: %hs", L"This key combination does not work: %hs"),
                 wanted);
        tray_tell(text);
    }
}

/* The microphone the setting names, among those last seen. */
static void resolve_device(void) {
    EnterCriticalSection(&lock);
    int i = mic_find(devices, device_count, cfg_device);
    have_chosen = i >= 0;
    if (i >= 0) chosen = devices[i];
    int missing = i < 0 && cfg_device[0];
    LeaveCriticalSection(&lock);
    if (missing) log_line("the microphone set is not here: Windows' default instead");
}

/* The microphones anew (slow: COM for each name), and the one the setting names; whether the list changed. */
static int refresh_devices(void) {
    mic_device found[MIC_DEVICES_MAX];
    int count = mic_devices(found, MIC_DEVICES_MAX);
    int changed = count != device_count;
    for (int i = 0; !changed && i < count; i++) changed = strcmp(found[i].name, devices[i].name) != 0;
    EnterCriticalSection(&lock);
    memcpy(devices, found, sizeof found);
    device_count = count;
    LeaveCriticalSection(&lock);
    resolve_device();
    return changed;
}

static void send_status(void) {
    const char *list[MIC_DEVICES_MAX];
    int count = device_count < 0 ? 0 : device_count;
    for (int i = 0; i < count; i++) list[i] = devices[i].name;
    char device[256];
    EnterCriticalSection(&lock);
    strcpy(device, cfg_device);
    LeaveCriticalSection(&lock);
    sbuf b;
    sb_init(&b);
    msg_status(&b, mic_denied() ? "denied" : count == 0 ? "missing" : "ok", hotkey_state, list, count, device);
    send_json(&b);
}

/* welcome or config: the hotkey only if its setting changed (or, at a welcome, if it could not be
 * registered before: whoever had it may have let go), the microphone, then status. */
static void apply_config(int welcome) {
    char wanted[48];
    EnterCriticalSection(&lock);
    strcpy(wanted, cfg_hotkey);
    LeaveCriticalSection(&lock);
    int changed = strcmp(wanted, hotkey_tried) != 0;
    if (changed || (welcome && strcmp(hotkey_state, "registered") != 0)) register_hotkey(wanted, changed);
    refresh_devices();
    send_status();
    show_ready();
}

/* Twice a second: a recording too long, or a microphone that stopped delivering (pulled out). */
static void watch(void) {
    EnterCriticalSection(&lock);
    int id = rec_id;
    ULONGLONG since = began;
    int max = cfg_max_seconds;
    LeaveCriticalSection(&lock);
    if (!id) return;
    if (GetTickCount64() - since > (ULONGLONG)(max + 1) * 1000) spawn(id, 1);
    else if (mic_stalled()) spawn(id, 0);
}

static void quit(void);

/* The icon's menu: a microphone chosen there goes to the server, which keeps it as the setting and
 * sends it back as config (when not connected, the choice cannot be kept, so the menu shows none). */
static void menu(void) {
    if (refresh_devices() && link_up()) send_status();
    mic_device shown[MIC_DEVICES_MAX]; /* the list may change while the menu is open */
    int count = device_count;
    memcpy(shown, devices, sizeof shown);
    const char *names[MIC_DEVICES_MAX];
    for (int i = 0; i < count; i++) names[i] = shown[i].name;
    char device[256];
    EnterCriticalSection(&lock);
    strcpy(device, cfg_device);
    LeaveCriticalSection(&lock);
    int current = mic_find(shown, count, device);
    int picked = tray_menu(window, T(L"Beenden", L"Quit"), T(L"Mikrofon", L"Microphone"),
                           T(L"Standard von Windows", L"Windows default"), names, link_up() ? count : 0, current);
    if (quitting) return; /* the bridge ended while the menu was open */
    if (picked == ID_QUIT) {
        quit();
    } else if (picked >= ID_MIC && picked <= ID_MIC + count && link_up()) {
        sbuf b;
        sb_init(&b);
        msg_device(&b, picked == ID_MIC ? "" : shown[picked - ID_MIC - 1].name);
        send_json(&b);
        log_line("microphone chosen in the menu: %d", picked - ID_MIC);
    }
}

static void quit(void) {
    if (quitting) return; /* the bridge ended while the menu was open, then Quit was picked in it */
    quitting = 1;
    link_stop();
    drop_recording();
    KillTimer(window, TIMER_WATCH);
    KillTimer(window, TIMER_KEY);
    KillTimer(window, TIMER_DEVICES);
    if (strcmp(hotkey_state, "registered") == 0) UnregisterHotKey(window, HOTKEY_ID);
    hotkey_state = "invalid";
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
            } else if (wp == TIMER_DEVICES) {
                KillTimer(w, TIMER_DEVICES);
                if (refresh_devices() && link_up()) {
                    log_line("the microphones changed: %d now", device_count);
                    send_status();
                }
            }
            return 0;
        case WM_DEVICECHANGE:
            /* A microphone plugged in or out: Windows sends several of these while it settles, so a
             * second after the last one. */
            if (wp == DBT_DEVNODES_CHANGED || wp == DBT_DEVICEARRIVAL || wp == DBT_DEVICEREMOVECOMPLETE)
                SetTimer(w, TIMER_DEVICES, 1000, NULL);
            return TRUE;
        case WM_APP_TRAY:
            if (LOWORD(lp) == WM_RBUTTONUP || LOWORD(lp) == WM_CONTEXTMENU || LOWORD(lp) == WM_LBUTTONUP) menu();
            return 0;
        case WM_APP_CONFIG:
            apply_config(wp != 0);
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
            tray_show(TRAY_OFFLINE, T(L"CLIDA nicht erreichbar", L"CLIDA not reached"));
            return 0;
        case WM_APP_ENDED:
            if (wp) tray_tell(T(L"Diese Voice-Bridge passt nicht zur CLIDA-Version: clida voice install baut sie neu.",
                                L"This voice bridge does not fit the CLIDA version: clida voice install builds it anew."));
            quit();
            return 0;
        case WM_APP_SUCCEEDED:
            log_line("a newer bridge for this port takes over");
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

/* Waits for a newer bridge for this port to say it takes over. */
static DWORD WINAPI await_successor(LPVOID event) {
    if (WaitForSingleObject((HANDLE)event, INFINITE) == WAIT_OBJECT_0) PostMessageW(window, WM_APP_SUCCEEDED, 0, 0);
    return 0;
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
    int failed = selftest_run(text, len, &log, link_hmac); /* the proofs with BCrypt, as connecting makes them */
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
        mic_device list[MIC_DEVICES_MAX];
        int count = mic_devices(list, MIC_DEVICES_MAX);
        FILE *out = _wfopen(argv[2], L"wb");
        if (!out) return 2;
        for (int i = 0; i < count; i++) fprintf(out, "%s\n", list[i].name);
        fprintf(out, mic_denied() ? "(denied)\n" : "(allowed)\n");
        fclose(out);
        return 0;
    }

    wchar_t url[512], token[256];
    DWORD n = GetEnvironmentVariableW(L"CLIDA_BRIDGE_URL", url, 512);
    if (n == 0 || n >= 512) return 2; /* started by hand: nothing to connect to (or too long: not filled in) */
    n = GetEnvironmentVariableW(L"CLIDA_BRIDGE_TOKEN", token, 256);
    SetEnvironmentVariableW(L"CLIDA_BRIDGE_TOKEN", NULL);
    if (n == 0 || n >= 256) {
        SecureZeroMemory(token, sizeof token);
        return 2;
    }
    unsigned port = 0;
    if (!link_parse(url, &port)) {
        SecureZeroMemory(token, sizeof token);
        log_open(0);
        log_line("CLIDA_BRIDGE_URL is no WebSocket on this machine (127.0.0.1, localhost, [::1]): not connecting");
        return 2;
    }

    /* One bridge for each server port, the newest: one running for this port is told to end, and
     * this one waits until it did (its mutex comes free, or is abandoned). */
    wchar_t name[64];
    swprintf(name, 64, L"Local\\clida-voice-bridge-quit-%u", port);
    HANDLE successor = CreateEventW(NULL, FALSE, FALSE, name);
    swprintf(name, 64, L"Local\\clida-voice-bridge-%u", port);
    HANDLE single = CreateMutexW(NULL, FALSE, name);
    DWORD got = single && successor ? WaitForSingleObject(single, 0) : WAIT_FAILED;
    if (got == WAIT_TIMEOUT) {
        SetEvent(successor);
        got = WaitForSingleObject(single, TAKE_OVER_MS);
    }
    if (got != WAIT_OBJECT_0 && got != WAIT_ABANDONED) {
        SecureZeroMemory(token, sizeof token);
        return 0; /* it did not end: it stays */
    }
    ResetEvent(successor); /* a signal left from before is not for this one */

    german = PRIMARYLANGID(GetUserDefaultUILanguage()) == LANG_GERMAN;
    InitializeCriticalSection(&lock);
    InitializeCriticalSection(&rec_ctl);
    log_open(port);
    log_line("clida-voice %s starts, port %u", BRIDGE_VERSION, port);

    WNDCLASSW wc;
    memset(&wc, 0, sizeof wc);
    wc.lpfnWndProc = proc;
    wc.hInstance = instance;
    wc.lpszClassName = L"clida-voice";
    RegisterClassW(&wc);
    /* A hidden top-level window (never shown): the hotkey, the icon's clicks and its menu need one, and
     * Windows tells top-level windows of devices plugged in or out. */
    window = CreateWindowExW(0, wc.lpszClassName, L"CLIDA voice", WS_OVERLAPPED, 0, 0, 0, 0, NULL, NULL, instance, NULL);
    if (!window) {
        SecureZeroMemory(token, sizeof token);
        return 2;
    }
    /* Audio devices coming and going, also those that change no device node (KSCATEGORY_AUDIO). */
    static const GUID audio = { 0x6994AD04, 0x93EF, 0x11D0, { 0xA3, 0xCC, 0x00, 0xA0, 0xC9, 0x22, 0x31, 0x96 } };
    DEV_BROADCAST_DEVICEINTERFACE_W filter;
    memset(&filter, 0, sizeof filter);
    filter.dbcc_size = sizeof filter;
    filter.dbcc_devicetype = DBT_DEVTYP_DEVICEINTERFACE;
    filter.dbcc_classguid = audio;
    HDEVNOTIFY notify = RegisterDeviceNotificationW(window, &filter, DEVICE_NOTIFY_WINDOW_HANDLE);
    taskbar_created = RegisterWindowMessageW(L"TaskbarCreated");
    tray_add(window);
    tray_show(TRAY_OFFLINE, T(L"CLIDA nicht erreichbar", L"CLIDA not reached"));
    SetTimer(window, TIMER_WATCH, 500, NULL);
    HANDLE waiter = CreateThread(NULL, 0, await_successor, successor, 0, NULL);
    if (waiter) CloseHandle(waiter);
    link_callbacks callbacks = { on_welcome, on_message, on_lost, on_ended };
    int started = link_start(url, token, callbacks);
    SecureZeroMemory(token, sizeof token);
    if (!started) quit();
    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    if (notify) UnregisterDeviceNotification(notify);
    LocalFree(argv);
    log_line("ended");
    ReleaseMutex(single); /* a newer bridge waiting for this port goes on */
    CloseHandle(single);
    return started ? 0 : 2;
}
