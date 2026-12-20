/* See mic.h. Windows converts from what the device records (WAVE_MAPPER and the format asked for).
 * A thread waits on the driver's event and hands every filled buffer on, in the order filled. */

#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <mmsystem.h>
#include <initguid.h> /* defines the GUIDs below in this file */
#include <mmdeviceapi.h>
#include <functiondiscoverykeys_devpkey.h>

#include <stdlib.h>
#include <string.h>

#ifndef DRV_QUERYFUNCTIONINSTANCEID
#define DRV_QUERYFUNCTIONINSTANCEID (DRV_RESERVED + 17)
#define DRV_QUERYFUNCTIONINSTANCEIDSIZE (DRV_RESERVED + 18)
#endif

#include "mic.h"
#include "protocol.h"

#define BUFFERS 4

static CRITICAL_SECTION lock;
static INIT_ONCE once = INIT_ONCE_STATIC_INIT;
static HWAVEIN handle;
static WAVEHDR headers[BUFFERS];
static unsigned char memory[BUFFERS][FRAME_BYTES];
static HANDLE ready, thread;
static volatile LONG running;
static int next;
static mic_data on_data;
static void *on_user;
static volatile ULONGLONG last_data;

static BOOL CALLBACK init(PINIT_ONCE o, PVOID p, PVOID *c) {
    (void)o; (void)p; (void)c;
    InitializeCriticalSection(&lock);
    return TRUE;
}

/* The device's whole name, as Windows' sound settings show it: waveIn cuts its own at 31
 * characters. From the waveIn device to its endpoint, and the endpoint's friendly name. */
static int friendly_name(UINT index, char *out, int size) {
    ULONG bytes = 0;
    if (waveInMessage((HWAVEIN)(UINT_PTR)index, DRV_QUERYFUNCTIONINSTANCEIDSIZE, (DWORD_PTR)&bytes, 0) != MMSYSERR_NOERROR ||
        bytes < sizeof(wchar_t) || bytes > 4096)
        return 0;
    wchar_t *id = calloc(1, bytes + sizeof(wchar_t));
    if (!id) return 0;
    int ok = 0;
    if (waveInMessage((HWAVEIN)(UINT_PTR)index, DRV_QUERYFUNCTIONINSTANCEID, (DWORD_PTR)id, bytes) == MMSYSERR_NOERROR) {
        HRESULT init = CoInitializeEx(NULL, COINIT_MULTITHREADED); /* or the thread has COM already */
        IMMDeviceEnumerator *devices = NULL;
        IMMDevice *device = NULL;
        IPropertyStore *store = NULL;
        PROPVARIANT value;
        PropVariantInit(&value);
        if (SUCCEEDED(CoCreateInstance(&CLSID_MMDeviceEnumerator, NULL, CLSCTX_ALL, &IID_IMMDeviceEnumerator, (void **)&devices)) &&
            SUCCEEDED(IMMDeviceEnumerator_GetDevice(devices, id, &device)) &&
            SUCCEEDED(IMMDevice_OpenPropertyStore(device, STGM_READ, &store)) &&
            SUCCEEDED(IPropertyStore_GetValue(store, &PKEY_Device_FriendlyName, &value)) && value.vt == VT_LPWSTR &&
            value.pwszVal)
            ok = WideCharToMultiByte(CP_UTF8, 0, value.pwszVal, -1, out, size, NULL, NULL) > 0;
        PropVariantClear(&value);
        if (store) IPropertyStore_Release(store);
        if (device) IMMDevice_Release(device);
        if (devices) IMMDeviceEnumerator_Release(devices);
        if (SUCCEEDED(init)) CoUninitialize();
    }
    free(id);
    return ok;
}

int mic_devices(char names[][128], int max) {
    UINT count = waveInGetNumDevs();
    int n = 0;
    for (UINT i = 0; i < count && n < max; i++) {
        WAVEINCAPSW caps;
        if (waveInGetDevCapsW(i, &caps, sizeof caps) != MMSYSERR_NOERROR) continue;
        if (!friendly_name(i, names[n], 128) && !WideCharToMultiByte(CP_UTF8, 0, caps.szPname, -1, names[n], 128, NULL, NULL))
            continue;
        n++;
    }
    return n;
}

int mic_matches(const char *name, const char *device) {
    /* A name chosen before may be waveIn's cut one: either may hold the other. */
    return device && *device && (strstr(name, device) || strstr(device, name));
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

/* The buffers done, in order; put back in the queue while recording goes on. With the lock held. */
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

static DWORD WINAPI loop(LPVOID unused) {
    (void)unused;
    while (running) {
        WaitForSingleObject(ready, 200);
        EnterCriticalSection(&lock);
        if (running && handle) harvest(1);
        LeaveCriticalSection(&lock);
    }
    return 0;
}

static void stop_locked(int deliver) {
    if (!handle) return;
    running = 0;
    HANDLE t = thread;
    thread = NULL;
    if (t) {
        SetEvent(ready);
        LeaveCriticalSection(&lock); /* the loop takes the lock to deliver */
        WaitForSingleObject(t, 2000);
        EnterCriticalSection(&lock);
        CloseHandle(t);
    }
    waveInReset(handle); /* every buffer comes back, the one being filled with what it has */
    if (deliver) harvest(0);
    for (int i = 0; i < BUFFERS; i++) waveInUnprepareHeader(handle, &headers[i], sizeof headers[i]);
    waveInClose(handle);
    handle = NULL;
    CloseHandle(ready);
    ready = NULL;
    on_data = NULL;
    on_user = NULL;
}

void mic_stop(int deliver) {
    InitOnceExecuteOnce(&once, init, NULL, NULL);
    EnterCriticalSection(&lock);
    stop_locked(deliver);
    LeaveCriticalSection(&lock);
}

const char *mic_start(const char *device, mic_data data, void *user) {
    InitOnceExecuteOnce(&once, init, NULL, NULL);
    EnterCriticalSection(&lock);
    stop_locked(0);
    const char *error = NULL;
    char names[MIC_DEVICES_MAX][128];
    int count = mic_devices(names, MIC_DEVICES_MAX);
    if (mic_denied()) {
        error = "mic_denied";
        goto out;
    }
    if (count == 0) {
        error = "mic_missing";
        goto out;
    }
    UINT id = WAVE_MAPPER;
    for (int i = 0; i < count; i++) {
        if (mic_matches(names[i], device)) {
            id = (UINT)i;
            break;
        }
    }
    WAVEFORMATEX format;
    memset(&format, 0, sizeof format);
    format.wFormatTag = WAVE_FORMAT_PCM;
    format.nChannels = 1;
    format.nSamplesPerSec = AUDIO_RATE;
    format.wBitsPerSample = 16;
    format.nBlockAlign = 2;
    format.nAvgBytesPerSec = AUDIO_RATE * 2;
    ready = CreateEventW(NULL, FALSE, FALSE, NULL);
    if (!ready) {
        error = "mic_error";
        goto out;
    }
    MMRESULT rc = waveInOpen(&handle, id, &format, (DWORD_PTR)ready, 0, CALLBACK_EVENT);
    if (rc != MMSYSERR_NOERROR) {
        handle = NULL;
        CloseHandle(ready);
        ready = NULL;
        error = rc == MMSYSERR_BADDEVICEID || rc == MMSYSERR_NODRIVER ? "mic_missing" : "mic_error";
        goto out;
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
    last_data = GetTickCount64();
    running = 1;
    if (waveInStart(handle) != MMSYSERR_NOERROR) {
        stop_locked(0);
        error = "mic_error";
        goto out;
    }
    thread = CreateThread(NULL, 0, loop, NULL, 0, NULL);
    if (!thread) {
        stop_locked(0);
        error = "mic_error";
    }
out:
    LeaveCriticalSection(&lock);
    return error;
}

int mic_recording(void) {
    return running != 0;
}

unsigned long mic_silent_ms(void) {
    return running ? (unsigned long)(GetTickCount64() - last_data) : 0;
}
