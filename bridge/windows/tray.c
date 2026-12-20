/* See tray.h. The icon is drawn here, pixel by pixel with smooth edges: a disc in the state's
 * colour (grey: CLIDA not reached, green: ready, red: recording, amber: a problem) with a white
 * microphone on it. */

#include "tray.h"

#include <math.h>
#include <shellapi.h>
#include <string.h>
#include <wchar.h>

static NOTIFYICONDATAW data;
static HICON icon;
static wchar_t status[128];

static float clamp01(float v) { return v < 0 ? 0 : v > 1 ? 1 : v; }

/* Distance from (px, py) to the segment (ax, ay)-(bx, by). */
static float segment(float px, float py, float ax, float ay, float bx, float by) {
    float dx = bx - ax, dy = by - ay;
    float t = clamp01(((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy + 1e-6f));
    float x = px - (ax + t * dx), y = py - (ay + t * dy);
    return sqrtf(x * x + y * y);
}

static HICON draw(tray_state state) {
    static const unsigned char colours[][3] = { { 130, 130, 130 }, { 46, 160, 67 }, { 218, 54, 51 }, { 212, 140, 20 } };
    int size = GetSystemMetrics(SM_CXSMICON);
    if (size < 16) size = 16;
    BITMAPV5HEADER bi;
    memset(&bi, 0, sizeof bi);
    bi.bV5Size = sizeof bi;
    bi.bV5Width = size;
    bi.bV5Height = -size; /* top-down */
    bi.bV5Planes = 1;
    bi.bV5BitCount = 32;
    bi.bV5Compression = BI_BITFIELDS;
    bi.bV5RedMask = 0x00FF0000;
    bi.bV5GreenMask = 0x0000FF00;
    bi.bV5BlueMask = 0x000000FF;
    bi.bV5AlphaMask = 0xFF000000;
    void *bits = NULL;
    HDC dc = GetDC(NULL);
    HBITMAP colour = CreateDIBSection(dc, (BITMAPINFO *)&bi, DIB_RGB_COLORS, &bits, NULL, 0);
    ReleaseDC(NULL, dc);
    if (!colour) return NULL;
    float s = size / 16.0f; /* the shapes are drawn on a grid of 16 */
    unsigned *px = bits;
    const unsigned char *c = colours[state];
    for (int y = 0; y < size; y++) {
        for (int x = 0; x < size; x++) {
            float fx = (x + 0.5f) / s, fy = (y + 0.5f) / s;
            float disc = clamp01((7.8f - sqrtf((fx - 8) * (fx - 8) + (fy - 8) * (fy - 8))) * s + 0.5f);
            /* The microphone: a capsule, the arc of its holder, its stand and foot. */
            float capsule = segment(fx, fy, 8, 4.3f, 8, 7.7f) - 1.6f;
            float ring = fabsf(sqrtf((fx - 8) * (fx - 8) + (fy - 7.5f) * (fy - 7.5f)) - 3.3f) - 0.55f;
            if (fy < 7.5f) ring = 1e3f;
            float stand = segment(fx, fy, 8, 10.8f, 8, 12.4f) - 0.55f;
            float foot = segment(fx, fy, 6.2f, 12.6f, 9.8f, 12.6f) - 0.55f;
            float d = fminf(fminf(capsule, ring), fminf(stand, foot));
            float white = clamp01(0.5f - d * s) * disc;
            float alpha = disc;
            float r = c[0] * (alpha - white) + 255 * white;
            float g = c[1] * (alpha - white) + 255 * white;
            float b = c[2] * (alpha - white) + 255 * white;
            /* Premultiplied by alpha, as icons with an alpha channel are. */
            px[y * size + x] = ((unsigned)(alpha * 255 + 0.5f) << 24) | ((unsigned)(r + 0.5f) << 16) |
                               ((unsigned)(g + 0.5f) << 8) | (unsigned)(b + 0.5f);
        }
    }
    HBITMAP mask = CreateBitmap(size, size, 1, 1, NULL);
    ICONINFO info = { TRUE, 0, 0, mask, colour };
    HICON made = CreateIconIndirect(&info);
    DeleteObject(mask);
    DeleteObject(colour);
    return made;
}

void tray_add(HWND window) {
    data.cbSize = sizeof data;
    data.hWnd = window;
    data.uID = 1;
    data.uFlags = NIF_ICON | NIF_TIP | NIF_MESSAGE;
    data.uCallbackMessage = WM_APP_TRAY;
    if (!icon) icon = draw(TRAY_OFFLINE);
    data.hIcon = icon;
    Shell_NotifyIconW(NIM_ADD, &data);
}

void tray_remove(void) {
    Shell_NotifyIconW(NIM_DELETE, &data);
    if (icon) DestroyIcon(icon);
    icon = NULL;
}

void tray_show(tray_state state, const wchar_t *text) {
    swprintf(status, sizeof status / sizeof *status, L"CLIDA: %ls", text);
    HICON old = icon;
    icon = draw(state);
    data.uFlags = NIF_ICON | NIF_TIP;
    data.hIcon = icon;
    wcsncpy(data.szTip, status, sizeof data.szTip / sizeof *data.szTip - 1);
    data.szTip[sizeof data.szTip / sizeof *data.szTip - 1] = L'\0';
    Shell_NotifyIconW(NIM_MODIFY, &data);
    if (old) DestroyIcon(old);
}

void tray_tell(const wchar_t *text) {
    data.uFlags = NIF_INFO;
    wcsncpy(data.szInfoTitle, L"CLIDA", sizeof data.szInfoTitle / sizeof *data.szInfoTitle - 1);
    wcsncpy(data.szInfo, text, sizeof data.szInfo / sizeof *data.szInfo - 1);
    data.szInfo[sizeof data.szInfo / sizeof *data.szInfo - 1] = L'\0';
    data.dwInfoFlags = NIIF_WARNING;
    Shell_NotifyIconW(NIM_MODIFY, &data);
}

int tray_menu(HWND window, const wchar_t *quit, const wchar_t *microphone, const wchar_t *standard,
              const char *const *names, int count, int current) {
    HMENU menu = CreatePopupMenu();
    HMENU mics = CreatePopupMenu();
    AppendMenuW(mics, MF_STRING | (current < 0 ? MF_CHECKED : 0), ID_MIC, standard);
    AppendMenuW(mics, MF_SEPARATOR, 0, NULL);
    for (int i = 0; i < count; i++) {
        wchar_t name[128];
        if (!MultiByteToWideChar(CP_UTF8, 0, names[i], -1, name, 128)) continue;
        AppendMenuW(mics, MF_STRING | (i == current ? MF_CHECKED : 0), ID_MIC + 1 + i, name);
    }
    AppendMenuW(menu, MF_STRING | MF_GRAYED, 0, status[0] ? status : L"CLIDA");
    AppendMenuW(menu, MF_SEPARATOR, 0, NULL);
    AppendMenuW(menu, MF_POPUP, (UINT_PTR)mics, microphone);
    AppendMenuW(menu, MF_SEPARATOR, 0, NULL);
    AppendMenuW(menu, MF_STRING, ID_QUIT, quit);
    POINT at;
    GetCursorPos(&at);
    SetForegroundWindow(window); /* else the menu does not close when clicked beside it */
    int chosen = TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_BOTTOMALIGN | TPM_RETURNCMD | TPM_NONOTIFY, at.x, at.y, 0,
                                window, NULL);
    PostMessageW(window, WM_NULL, 0, 0);
    DestroyMenu(menu); /* and the submenu with it */
    return chosen;
}

/* Whether window belongs to Edge or Chrome: an Electron app or anything else titled "CLIDA" is not CLIDA's. */
static int browser(HWND window) {
    DWORD pid = 0;
    GetWindowThreadProcessId(window, &pid);
    HANDLE process = pid ? OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid) : NULL;
    if (!process) return 0;
    wchar_t image[MAX_PATH];
    DWORD size = MAX_PATH;
    int ok = 0;
    if (QueryFullProcessImageNameW(process, 0, image, &size)) {
        const wchar_t *name = wcsrchr(image, L'\\');
        name = name ? name + 1 : image;
        ok = _wcsicmp(name, L"msedge.exe") == 0 || _wcsicmp(name, L"chrome.exe") == 0;
    }
    CloseHandle(process);
    return ok;
}

static BOOL CALLBACK find(HWND window, LPARAM found) {
    if (!IsWindowVisible(window)) return TRUE;
    wchar_t title[256], kind[64];
    GetWindowTextW(window, title, 256); /* no message to the window: a hung one does not hold us */
    GetClassNameW(window, kind, 64);
    size_t n = wcslen(title);
    int named = wcscmp(title, L"CLIDA") == 0 || (n > 7 && wcscmp(title + n - 7, L") CLIDA") == 0);
    if (named && wcsncmp(kind, L"Chrome_WidgetWin", 16) == 0 && browser(window)) {
        *(HWND *)found = window;
        return FALSE;
    }
    return TRUE;
}

int tray_focus_clida(void) {
    HWND window = NULL;
    EnumWindows(find, (LPARAM)&window);
    if (!window) return 0;
    if (IsIconic(window)) ShowWindowAsync(window, SW_RESTORE); /* ShowWindow would wait for a hung window */
    if (SetForegroundWindow(window)) return 1;
    /* Windows keeps the front for the program the user works in: then at least the taskbar shows it. */
    FLASHWINFO flash;
    memset(&flash, 0, sizeof flash);
    flash.cbSize = sizeof flash;
    flash.hwnd = window;
    flash.dwFlags = FLASHW_TRAY | FLASHW_TIMERNOFG;
    FlashWindowEx(&flash);
    return 0;
}
