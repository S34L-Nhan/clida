/* The bridge's only face: an icon in the notification area, and bringing CLIDA's window up. */

#ifndef CLIDA_TRAY_H
#define CLIDA_TRAY_H

#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#define WM_APP_TRAY (WM_APP + 1)
#define ID_QUIT 1001
#define ID_MIC 1100 /* + 0: Windows' default; + 1 + n: the microphone n */

typedef enum { TRAY_OFFLINE, TRAY_READY, TRAY_RECORDING, TRAY_PROBLEM } tray_state;

void tray_add(HWND window);
void tray_remove(void);
void tray_show(tray_state state, const wchar_t *text);
void tray_tell(const wchar_t *text);
/* The icon's menu: the state, the microphones (current one ticked), quit. Returns the command chosen, 0 for none. */
int tray_menu(HWND window, const wchar_t *quit, const wchar_t *microphone, const wchar_t *standard,
              const char *const *names, int count, int current);
/* CLIDA's window to the front: an Edge or Chrome window (msedge.exe, chrome.exe) titled "CLIDA" or
 * "(n) CLIDA"; flashing in the taskbar if Windows refuses the front to a program in the background.
 * 0 if there is none, or it only flashes. */
int tray_focus_clida(void);

#endif
