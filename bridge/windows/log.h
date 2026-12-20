/* The bridge's log: bridge.log next to the .exe, new at each start, at most 256 KB (bridge-<port>.log
 * while a bridge for another port writes that one). What happened to the connection, the hotkey and
 * the microphone; never audio, text or the token. */

#ifndef CLIDA_LOG_H
#define CLIDA_LOG_H

void log_open(unsigned port);
void log_line(const char *format, ...);

#endif
