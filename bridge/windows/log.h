/* The bridge's log: bridge.log next to the .exe, new at each start, at most 256 KB. What happened to
 * the connection, the hotkey and the microphone; never audio, text or the token. */

#ifndef CLIDA_LOG_H
#define CLIDA_LOG_H

void log_open(void);
void log_line(const char *format, ...);

#endif
