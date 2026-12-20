/* See mic.h. Windows converts from what the device records (the wave mapper, and the format asked
 * for). A thread waits on the driver's event and hands every filled buffer on, in the order filled.
 *
 * Two locks: ctl is held through a whole start or stop, the wait for that thread included, so a stop
 * never overlaps the next start (and closes its device); lock is the buffers', between the thread's
 * harvest and a stop. */

#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <mmsystem.h>
#include <initguid.h> /* defines the GUIDs below in this file */
#include <mmdeviceapi.h>
#include <functiondiscoverykeys_devpkey.h>

#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#ifndef DRV_QUERYFUNCTIONINSTANCEID
#define DRV_QUERYFUNCTIONINSTANCEID (DRV_RESERVED + 17)
#define DRV_QUERYFUNCTIONINSTANCEIDSIZE (DRV_RESERVED + 18)
#endif

#include "log.h"
#include "mic.h"
#include "protocol.h"

#define BUFFERS 4
#define FIRST_WAIT_MS 5000 /* for the first buffer after opening */
#define NEXT_WAIT_MS 2000 /* between buffers after that */

static CRITICAL_SECTION ctl, lock;
static INIT_ONCE once = INIT_ONCE_STATIC_INIT;
static HWAVEIN handle;
static WAVEHDR headers[BUFFERS];
static unsigned char memory[BUFFERS][FRAME_BYTES];
static HANDLE ready, thread;
static volatile LONG running, generation;
static int next;
static mic_data on_data;
static void *on_user;
static volatile ULONGLONG opened, last_data; /* last_data 0: nothing came yet */

static BOOL CALLBACK init(PINIT_ONCE o, PVOID p, PVOID *c) {
    (void)o; (void)p; (void)c;
    InitializeCriticalSection(&ctl);
    InitializeCriticalSection(&lock);
    return TRUE;
}

/* text as UTF-8 into out (size bytes), cut between two characters if it must be. */
static int to_utf8(const wchar_t *text, char *out, int size) {
    int need = WideCharToMultiByte(CP_UTF8, 0, text, -1, NULL, 0, NULL, NULL);
    if (need <= 0) return 0;
    char *all = malloc((size_t)need);
    if (!all) return 0;
    size_t n = 0;
    if (WideCharToMultiByte(CP_UTF8, 0, text, -1, all, need, NULL, NULL) > 0) {
        n = utf8_fit(all, (size_t)size - 1);
        memcpy(out, all, n);
        out[n] = '\0';
    }
    free(all);
    return n > 0;
}

/* The device's whole name, as Windows' sound settings show it: waveIn cuts its own at 31
 * characters. From the waveIn device to its endpoint, and the endpoint's friendly name. */
static int friendly_name(IMMDeviceEnumerator *devices, UINT index, char *out, int size) {
    ULONG bytes = 0;
    if (!devices ||
        waveInMessage((HWAVEIN)(UINT_PTR)index, DRV_QUERYFUNCTIONINSTANCEIDSIZE, (DWORD_PTR)&bytes, 0) != MMSYSERR_NOERROR ||
        bytes < sizeof(wchar_t) || bytes > 4096)
        return 0;
    wchar_t *id = calloc(1, bytes + sizeof(wchar_t));
    if (!id) return 0;
    int ok = 0;
    if (waveInMessage((HWAVEIN)(UINT_PTR)index, DRV_QUERYFUNCTIONINSTANCEID, (DWORD_PTR)id, bytes) == MMSYSERR_NOERROR) {
        IMMDevice *device = NULL;
        IPropertyStore *store = NULL;
        PROPVARIANT value;
        PropVariantInit(&value);
        if (SUCCEEDED(IMMDeviceEnumerator_GetDevice(devices, id, &device)) &&
            SUCCEEDED(IMMDevice_OpenPropertyStore(device, STGM_READ, &store)) &&
            SUCCEEDED(IPropertyStore_GetValue(store, &PKEY_Device_FriendlyName, &value)) && value.vt == VT_LPWSTR &&
            value.pwszVal)
            ok = to_utf8(value.pwszVal, out, size);
        PropVariantClear(&value);
        if (store) IPropertyStore_Release(store);
        if (device) IMMDevice_Release(device);
    }
    free(id);
    return ok;
}

int mic_devices(mic_device *out, int max) {
    UINT count = waveInGetNumDevs();
    HRESULT init = CoInitializeEx(NULL, COINIT_MULTITHREADED); /* or the thread has COM already */
    IMMDeviceEnumerator *devices = NULL;
    if (FAILED(CoCreateInstance(&CLSID_MMDeviceEnumerator, NULL, CLSCTX_ALL, &IID_IMMDeviceEnumerator, (void **)&devices)))
        devices = NULL; /* waveIn's own names, then */
    int n = 0;
    for (UINT i = 0; i < count && n < max; i++) {
        WAVEINCAPSW caps;
        if (waveInGetDevCapsW(i, &caps, sizeof caps) != MMSYSERR_NOERROR) continue;
        mic_device *d = &out[n];
        if (!friendly_name(devices, i, d->name, sizeof d->name) && !to_utf8(caps.szPname, d->name, sizeof d->name)) continue;
        d->index = i; /* not n: a device skipped above leaves a gap */
        wcsncpy(d->short_name, caps.szPname, sizeof d->short_name / sizeof *d->short_name - 1);
        d->short_name[sizeof d->short_name / sizeof *d->short_name - 1] = L'\0';
        n++;
    }
    if (devices) IMMDeviceEnumerator_Release(devices);
    if (SUCCEEDED(init)) CoUninitialize();
    return n;
}

/* Whether hay holds needle, in any case (of ASCII letters; the rest as it is). */
static int holds(const char *hay, const char *needle) {
    size_t n = strlen(needle), m = strlen(hay);
    for (size_t at = 0; n && at + n <= m; at++) {
        size_t i = 0;
        while (i < n) {
            unsigned char a = (unsigned char)hay[at + i], b = (unsigned char)needle[i];
            if (a >= 'A' && a <= 'Z') a = (unsigned char)(a + 32);
            if (b >= 'A' && b <= 'Z') b = (unsigned char)(b + 32);
            if (a != b) break;
            i++;
        }
        if (i == n) return 1;
    }
    return 0;
}

int mic_find(const mic_device *list, int count, const char *device) {
    if (!device || !*device) return -1;
    for (int i = 0; i < count; i++)
        if (strcmp(list[i].name, device) == 0) return i;
    for (int i = 0; i < count; i++)
        if (holds(list[i].name, device) || holds(device, list[i].name)) return i;
    return -1;
}

static int denied_in(HKEY root, const wchar_t *path) {
    wchar_t value[16];
    DWORD size = sizeof value;
    if (RegGetValueW(root, path, L"Value", RRF_RT_REG_SZ, NULL, value, &size) != ERROR_SUCCESS) return 0;
    return _wcsicmp(value, L"Deny") == 0;
}

int mic_denied(void) {
    const wchar_t *store = L"Software\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\microphone";
    const wchar_t *desktop = L"Software\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\microphone\\NonPackaged";
    return denied_in(HKEY_CURRENT_USER, store) || denied_in(HKEY_CURRENT_USER, desktop) ||
           denied_in(HKEY_LOCAL_MACHINE, store) || denied_in(HKEY_LOCAL_MACHINE, desktop);
}

/* The buffers done, in order; put back in the queue while recording goes on. With lock held. */
static void harvest(int requeue) {
    for (int k = 0; k < BUFFERS; k++) {
        WAVEHDR *h = &headers[next];
        if (!(h->dwFlags & WHDR_DONE)) return;
        if (h->dwBytesRecorded > 0) {
            last_data = GetTickCount64();
            if (on_data) on_data((const unsigned char *)h->lpData, h->dwBytesRecorded & ~1u, on_user);
        }
        if (requeue) {
            h->dwBytesRecorded = 0;
            waveInAddBuffer(handle, h, sizeof *h);
        }
        next = (next + 1) % BUFFERS;
    }
}

/* The recording's thread; param: the start it belongs to, so a thread a stop gave up waiting for
 * never takes the buffers of the next. */
static DWORD WINAPI loop(LPVOID param) {
    LONG mine = (LONG)(INT_PTR)param;
    HANDLE event = ready; /* set before this thread starts, closed only after it ends (or was given up) */
    while (running && generation == mine) {
        if (WaitForSingleObject(event, 200) == WAIT_FAILED) break; /* a wait that fails at once must not spin */
        EnterCriticalSection(&lock);
        if (running && generation == mine && handle) harvest(1);
        LeaveCriticalSection(&lock);
    }
    return 0;
}

/* With ctl held. */
static void stop_locked(int deliver) {
    if (!handle) return;
    running = 0;
    HANDLE t = thread;
    thread = NULL;
    if (t) {
        SetEvent(ready);
        if (WaitForSingleObject(t, 2000) != WAIT_OBJECT_0) log_line("microphone: its thread did not end in time");
        CloseHandle(t);
    }
    EnterCriticalSection(&lock); /* a harvest under way ends first */
    waveInReset(handle); /* every buffer comes back, the one being filled with what it has */
    if (deliver) harvest(0);
    for (int i = 0; i < BUFFERS; i++) waveInUnprepareHeader(handle, &headers[i], sizeof headers[i]);
    waveInClose(handle);
    handle = NULL;
    on_data = NULL;
    on_user = NULL;
    LeaveCriticalSection(&lock);
    CloseHandle(ready);
    ready = NULL;
}

void mic_stop(int deliver) {
    InitOnceExecuteOnce(&once, init, NULL, NULL);
    EnterCriticalSection(&ctl);
    stop_locked(deliver);
    LeaveCriticalSection(&ctl);
}

/* The waveIn ID of device now: its index if waveIn's name there is still its own, else where that
 * name went (a device plugged in or out since the list was made); WAVE_MAPPER if it is gone. */
static UINT device_id(const mic_device *device) {
    WAVEINCAPSW caps;
    if (waveInGetDevCapsW(device->index, &caps, sizeof caps) == MMSYSERR_NOERROR && wcscmp(caps.szPname, device->short_name) == 0)
        return device->index;
    UINT count = waveInGetNumDevs();
    for (UINT i = 0; i < count; i++)
        if (waveInGetDevCapsW(i, &caps, sizeof caps) == MMSYSERR_NOERROR && wcscmp(caps.szPname, device->short_name) == 0)
            return i;
    log_line("microphone: the one chosen is gone, Windows' default instead");
    return WAVE_MAPPER;
}

/* With ctl held, and nothing open. */
static const char *open_locked(const mic_device *device, mic_data data, void *user) {
    if (mic_denied()) return "mic_denied";
    if (waveInGetNumDevs() == 0) return "mic_missing";
    UINT id = device ? device_id(device) : WAVE_MAPPER;
    /* A device of its own through the mapper too: it converts to 16 kHz mono if the driver offers neither. */
    DWORD flags = CALLBACK_EVENT | (id != WAVE_MAPPER ? WAVE_MAPPED : 0);
    WAVEFORMATEX format;
    memset(&format, 0, sizeof format);
    format.wFormatTag = WAVE_FORMAT_PCM;
    format.nChannels = 1;
    format.nSamplesPerSec = AUDIO_RATE;
    format.wBitsPerSample = 16;
    format.nBlockAlign = 2;
    format.nAvgBytesPerSec = AUDIO_RATE * 2;
    ready = CreateEventW(NULL, FALSE, FALSE, NULL);
    if (!ready) return "mic_error";
    MMRESULT rc = waveInOpen(&handle, id, &format, (DWORD_PTR)ready, 0, flags);
    if (rc != MMSYSERR_NOERROR) {
        handle = NULL;
        CloseHandle(ready);
        ready = NULL;
        log_line("microphone: cannot open it (%u)", (unsigned)rc);
        return rc == MMSYSERR_BADDEVICEID || rc == MMSYSERR_NODRIVER ? "mic_missing" : "mic_error";
    }
    on_data = data;
    on_user = user;
    for (int i = 0; i < BUFFERS; i++) {
        memset(&headers[i], 0, sizeof headers[i]);
        headers[i].lpData = (LPSTR)memory[i];
        headers[i].dwBufferLength = FRAME_BYTES;
        waveInPrepareHeader(handle, &headers[i], sizeof headers[i]);
        waveInAddBuffer(handle, &headers[i], sizeof headers[i]);
    }
    next = 0;
    last_data = 0;
    opened = GetTickCount64();
    LONG mine = InterlockedIncrement(&generation);
    running = 1;
    if (waveInStart(handle) != MMSYSERR_NOERROR) {
        stop_locked(0);
        return "mic_error";
    }
    thread = CreateThread(NULL, 0, loop, (LPVOID)(INT_PTR)mine, 0, NULL);
    if (!thread) {
        stop_locked(0);
        return "mic_error";
    }
    return NULL;
}

const char *mic_start(const mic_device *device, mic_data data, void *user) {
    InitOnceExecuteOnce(&once, init, NULL, NULL);
    EnterCriticalSection(&ctl);
    stop_locked(0);
    const char *error = open_locked(device, data, user);
    LeaveCriticalSection(&ctl);
    return error;
}

int mic_stalled(void) {
    if (!running) return 0;
    ULONGLONG now = GetTickCount64(), last = last_data;
    return last ? now - last > NEXT_WAIT_MS : now - opened > FIRST_WAIT_MS;
}
