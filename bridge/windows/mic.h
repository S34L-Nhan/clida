/* The microphone, through waveIn: 16 kHz, 16 bits, mono, buffers of 100 ms; open only while recording. */

#ifndef CLIDA_MIC_H
#define CLIDA_MIC_H

#include <stddef.h>

#define MIC_DEVICES_MAX 16
#define MIC_NAME_MAX 128

typedef void (*mic_data)(const unsigned char *pcm, size_t len, void *user);

typedef struct {
    char name[MIC_NAME_MAX]; /* the whole name (UTF-8), as Windows' sound settings show it */
    unsigned index; /* its waveIn device ID */
    wchar_t short_name[32]; /* waveIn's own name (cut at 31): whether index still names this device */
} mic_device;

/* The microphones Windows knows, in waveIn's order; how many. Slow (COM for each name): not for
 * every recording. */
int mic_devices(mic_device *out, int max);
/* Which of list the setting device names: the same name first, else one that holds the other in any
 * case (a name chosen before may be waveIn's cut one). -1 for none, and for "" (Windows' default). */
int mic_find(const mic_device *list, int count, const char *device);
/* Whether the privacy settings deny desktop apps the microphone. */
int mic_denied(void);
/* Start recording from device (NULL: Windows' default). NULL, or the protocol's error code:
 * mic_denied, mic_missing, mic_error. data gets each buffer, in order, on the recording's own thread. */
const char *mic_start(const mic_device *device, mic_data data, void *user);
/* Stop; deliver: hand on what was recorded until now (on this thread), else drop it. */
void mic_stop(int deliver);
/* Whether the device stopped delivering (pulled out): nothing 5 s after opening (a Bluetooth headset
 * switching to its headset mode is slow to start), or nothing for 2 s after that. */
int mic_stalled(void);

#endif
