/* The bridge's only face: an icon in the notification area, and bringing CLIDA's window up. */

#ifndef CLIDA_TRAY_H
#define CLIDA_TRAY_H

#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#define WM_APP_TRAY (WM_APP + 1)
#define ID_QUIT 1001

typedef enum { TRAY_OFFLINE, TRAY_READY, TRAY_RECORDING, TRAY_PROBLEM } tray_state;

void tray_add(HWND window);
void tray_remove(void);
void tray_show(tray_state state, const wchar_t *text);
void tray_tell(const wchar_t *text);
void tray_menu(HWND window, const wchar_t *quit);
/* CLIDA's window: an Edge or Chrome app window titled "CLIDA" or "(n) CLIDA". 0 if none. */
int tray_focus_clida(void);

#endif
