# Voice bridge protocol, version 1

[← Bridges](README.md) · [Voice input](../docs/voice.md)

A host bridge is the native part of CLIDA's voice input: it registers a global hotkey and records the microphone on the machine the window runs on, and talks to the CLIDA server over one WebSocket. The server decides everything else: when a recording starts and ends (held or toggled), how long it may be, what happens to the audio. This page is what a new bridge (macOS, Linux) has to speak. The server's side is `clida/voice/protocol.py`, `bridge.py` and `core.py`; [`fixtures/messages.json`](fixtures/messages.json) holds examples both sides test against.

## Connecting

```
GET ws://127.0.0.1:<port>/ws/voice/bridge
Authorization: Bearer <token>
```

- The URL and the token come in the bridge's environment: `CLIDA_BRIDGE_URL` and `CLIDA_BRIDGE_TOKEN`. The server starts the bridge with them (`clida/voice/launch.py`). A bridge should take the token out of its environment once read.
- The token is the bridge's own (`~/.clida/voice/bridge-token`), not the window's cookie. It opens this channel only.
- No `Origin` header: the server refuses any request to this path that has one, since every browser sends one.
- `403` means the token is wrong or voice input is switched off. Both are final: end, and a new bridge with the right token will be started when it is needed.

## Messages

Text frames hold JSON objects with a `type`. A field the receiver does not know is ignored, and so is a message of a type it does not know: adding either needs no new version.

### Bridge → server

| Type | Fields | When |
|---|---|---|
| `hello` | `protocol` (newest version it speaks), `min` (oldest), `os`, `version`, `caps` (`["hotkey", "mic"]`) | First, right after connecting |
| `hotkey` | `state`: `down` or `up` | The hotkey was pressed, or let go of. Report only; do not start recording on it |
| `rec.started` | `id` | The microphone is open for recording `id` |
| `rec.ended` | `id`, `frames` (how many audio frames were sent), `reason` (`stopped`, `max_length`, `error`) | After `rec.stop`, once the last frame is out; or on its own (`max_length`, `error`) |
| `status` | `mic` (`ok`, `denied`, `missing`, `error`), `hotkey` (`registered`, `taken`, `invalid`), `devices` (names), `device` | After `welcome` and every `config`, and when something changes |
| `error` | `code`, `message` | A command failed: `mic_denied`, `mic_missing`, `mic_error`, … |
| `device` | `device` (a name from `devices`, or `""` for the system's default) | The user chose a microphone in the bridge's own menu. The server keeps it as the setting and sends `config` back; until then the bridge goes on with the one it has |
| `ping` / `pong` | | Every 15 s / in answer to `ping` |

### Server → bridge

| Type | Fields | What to do |
|---|---|---|
| `welcome` | `protocol` (the version to speak), `config` | Apply the config: register `config.hotkey`, remember `config.device` and `config.max_seconds`. Then send `status` |
| `config` | `config` | The settings changed: the same as for `welcome` |
| `rec.start` | `id` | Open the microphone, answer `rec.started`, send audio frames |
| `rec.stop` | `id` | Close the microphone, send what is left, then `rec.ended` |
| `rec.cancel` | `id` | Close the microphone and drop the rest; nothing more to send for `id` |
| `focus` | | Bring CLIDA's window to the front: a dictation's preview is waiting there |
| `bye` | `reason`: `shutdown`, `disabled` | The server stops, or voice input was switched off: end |
| `ping` / `pong` | | |

A `rec.stop`, `rec.cancel` or audio frame for an `id` other than the current recording's is stale: ignore it.

## Audio

Binary frames: an 8-byte header, then PCM.

```
offset  size  field
0       u8    kind: 1 (audio)
1       u8    reserved: 0
2       u16   recording id, little-endian
4       u32   sequence number, little-endian, from 0 for each recording
8       …     PCM: signed 16-bit little-endian, mono, 16 kHz; an even number of bytes, at most 1 s
```

Send about 100 ms a frame (3200 bytes). The sequence has no gaps: a gap, a frame number `rec.ended` does not match, or an odd byte count closes the connection (4003).

## Versions

The bridge names the range it speaks (`min` to `protocol`); the server speaks the newest version in both ranges and names it in `welcome`. Without one in common it sends `error` with `code: protocol_unsupported`, its own `min` and `protocol`, and closes with 4001: end, and tell the user to run `clida voice install`, which builds the bridge that fits.

## Staying connected

- Both sides send `ping` now and then (the server every 15 s). The server drops a bridge it has heard nothing from for 45 s (4004); a bridge should do the same.
- After a connection breaks, connect again: half a second, then doubling up to 10 s, with a little randomness. A recording in progress is dropped: the server already told the window.
- Give up after 10 minutes without reaching the server, and release the hotkey.
- One bridge at a time: a second one that connects replaces the first, which gets 4002 and should end.

## Close codes

| Code | Meaning | Bridge |
|---|---|---|
| 1000 `disabled` | Voice input was switched off | End |
| 1001 | The server stops | End |
| 4001 | No version in common | End; tell the user |
| 4002 | Another bridge took over | End |
| 4003 | A message broke the protocol | Connect again |
| 4004 | Silent for too long | Connect again |

## What a bridge should not do

- Look at any key other than its hotkey. Windows' `RegisterHotKey` and macOS's `RegisterEventHotKey` report only the registered combination; neither needs a keyboard hook or accessibility rights.
- Keep the microphone open between recordings.
- Store or log audio or text.
