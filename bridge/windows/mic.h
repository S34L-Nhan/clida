/* The microphone, through waveIn: 16 kHz, 16 bits, mono, buffers of 100 ms; open only while recording. */

#ifndef CLIDA_MIC_H
#define CLIDA_MIC_H

#include <stddef.h>

#define MIC_DEVICES_MAX 16

typedef void (*mic_data)(const unsigned char *pcm, size_t len, void *user);

/* The microphones Windows knows (UTF-8, cut at 31 characters by waveIn); how many. */
int mic_devices(char names[][128], int max);
/* Whether the privacy settings deny desktop apps the microphone. */
int mic_denied(void);
/* Start recording from the device whose name contains device ("": Windows' default). NULL, or the
 * protocol's error code: mic_denied, mic_missing, mic_error. data gets each buffer, in order, on the
 * recording's own thread. */
const char *mic_start(const char *device, mic_data data, void *user);
/* Stop; deliver: hand on what was recorded until now (on this thread), else drop it. */
void mic_stop(int deliver);
int mic_recording(void);
/* Milliseconds the driver delivered nothing while recording. */
unsigned long mic_silent_ms(void);

#endif
