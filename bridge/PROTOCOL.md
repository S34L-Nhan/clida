# Voice bridge protocol, version 2

[← Bridges](README.md) · [Voice input](../docs/voice.md)

A host bridge is the native part of CLIDA's voice input: it registers a global hotkey and records the microphone on the machine the window runs on, and talks to the CLIDA server over one WebSocket. The server decides everything else: when a recording starts and ends (held or toggled), how long it may be, what happens to the audio. This page is what a new bridge (macOS, Linux) has to speak. The server's side is `clida/voice/protocol.py`, `bridge.py` and `core.py`; [`fixtures/messages.json`](fixtures/messages.json) holds examples both sides test against.

## Connecting

```
GET ws://127.0.0.1:<port>/ws/voice/bridge
Authorization: Clida-Bridge <bridge nonce>
```

- The URL and the token come in the bridge's environment: `CLIDA_BRIDGE_URL` and `CLIDA_BRIDGE_TOKEN`. The server starts the bridge with them (`clida/voice/launch.py`). A bridge should take the token out of its environment once read, and connect only to a loopback address (`127.0.0.1`, `localhost`, `[::1]`).
- The token is the bridge's own, not the window's cookie, and opens this channel only. The server makes a new one each time it starts and keeps it in memory: a bridge of an earlier run cannot connect any more and is replaced (see [One bridge at a time](#staying-connected)).
- Neither side sends the token. Each proves that it knows it, so a program that listens on the port while the server is away learns nothing, and gets no audio:
  1. The bridge makes a nonce, 16 random bytes as 32 lower-case hex digits, and sends it in `Authorization`.
  2. The server answers `101` with two headers: `X-Clida-Nonce` (its own nonce, the same form) and `X-Clida-Proof`.
  3. The bridge checks the proof before it sends anything: `X-Clida-Proof` must be `HMAC-SHA256(token, "clida-voice-server " + bridge nonce + " " + server nonce)`, as 64 lower-case hex digits, compared in constant time. Another one: close, and connect again later, as after a broken connection (the real server may come back).
  4. The bridge sends `hello` with `proof`: `HMAC-SHA256(token, "clida-voice-bridge " + bridge nonce + " " + server nonce)`. A wrong or missing proof closes the connection with 4005.
  
  The key is the token's UTF-8 bytes; the strings are ASCII, one space between the parts. `fixtures/messages.json` (`auth`) has both proofs for an example.
- No `Origin` header: the server refuses any request to this path that has one, since every browser sends one.
- `403` means the request is not of this form or voice input is switched off. Both are final: end, and a new bridge will be started when it is needed.

## Messages

Text frames hold JSON objects with a `type`. A field the receiver does not know is ignored, and so is a message of a type it does not know: adding either needs no new version.

### Bridge → server

| Type | Fields | When |
|---|---|---|
| `hello` | `protocol` (newest version it speaks), `min` (oldest), `os`, `version`, `caps` (`["hotkey", "mic"]`), `proof` (see [Connecting](#connecting)) | First, right after connecting and checking the server's proof |
| `hotkey` | `state`: `down` or `up` | The hotkey was pressed, or let go of. Report only; do not start recording on it |
| `rec.started` | `id` | The microphone is open for recording `id` |
| `rec.ended` | `id`, `frames` (how many audio frames were sent), `reason` (`stopped`, `max_length`, `error`) | After `rec.stop`, once the last frame is out; or on its own (`max_length`, `error`) |
| `status` | `mic` (`ok`, `denied`, `missing`, `error`), `hotkey` (`registered`, `taken`, `invalid`), `devices` (names), `device` | After `welcome` and every `config`, and when something changes (a microphone plugged in or out). At most 20 `status` and `device` messages in 10 s, or the server closes with 4003 |
| `error` | `code`, `message`, `id` (the recording it ended, if any: also a `rec.start` that failed) | A command failed: `mic_denied`, `mic_missing`, `mic_error`, … The server drops the current recording only if `id` is missing or names it |
| `device` | `device` (a name from `devices`, or `""` for the system's default) | The user chose a microphone in the bridge's own menu. The server keeps it as the setting and sends `config` back; until then the bridge goes on with the one it has |
| `ping` / `pong` | | Every 15 s / in answer to `ping` |

### Server → bridge

| Type | Fields | What to do |
|---|---|---|
| `welcome` | `protocol` (the version to speak), `config` (always sent; a bridge that gets none keeps the last, at first its defaults) | Apply the config: register `config.hotkey` (in its normal form, ASCII), remember `config.device` and `config.max_seconds`. Then send `status` |
| `config` | `config` | The settings changed: the same as for `welcome`. Register the hotkey again only if it changed |
| `rec.start` | `id` | Open the microphone, answer `rec.started`, send audio frames |
| `rec.stop` | `id` | Close the microphone, send what is left, then `rec.ended` |
| `rec.cancel` | `id` | Close the microphone and drop the rest; nothing more to send for `id` |
| `focus` | | Bring CLIDA's window to the front: a dictation's preview is waiting there |
| `bye` | `reason`: `shutdown`, `disabled` | The server stops, or voice input was switched off: end |
| `ping` / `pong` | | |

A `rec.stop`, `rec.cancel` or audio frame for an `id` other than the current recording's is stale: ignore it. So is one without a valid `id` (1 to 65535).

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

Send about 100 ms a frame (3200 bytes). The sequence has no gaps: a gap, a frame number `rec.ended` does not match, or an odd byte count closes the connection (4003). So does audio faster than real time (more than one and a half times, after the first five seconds), and more than 50 frames shorter than 10 ms in one recording.

## Versions

The bridge names the range it speaks (`min` to `protocol`); the server speaks the newest version in both ranges and names it in `welcome`. Without one in common it sends `error` with `code: protocol_unsupported`, its own `min` and `protocol`, and closes with 4001: end, and tell the user to run `clida voice install`, which builds the bridge that fits.

## Staying connected

- Both sides send `ping` now and then (the server every 15 s). The server drops a bridge it has heard nothing from for 45 s (4004); a bridge should do the same.
- After a connection breaks, connect again: half a second, then doubling up to 10 s, with a little randomness. A recording in progress is dropped: the server already told the window. Start again from half a second only after a connection stayed up for 30 s, so a connection the server closes at once does not become a loop.
- Give up after 10 minutes without a connection that stayed up, and release the hotkey.
- One bridge at a time: a second one that connects replaces the first, which gets 4002 and should end. On one machine, one bridge per server port: a bridge started for a port where one runs already tells the old one to end and takes over (the newest has the server's current token).

## Close codes

| Code | Meaning | Bridge |
|---|---|---|
| 1000 `disabled` | Voice input was switched off | End |
| 1000, another reason | The connection ended (after a close of the bridge's, or an error) | Connect again |
| 1001 | The server stops | End |
| 4001 | No version in common | End; tell the user |
| 4005 | The `hello`'s proof was wrong: the token is another run's | End |
| 4002 | Another bridge took over | End |
| 4003 | A message broke the protocol | Connect again |
| 4004 | Silent for too long | Connect again |

## What a bridge should not do

- Look at any key other than its hotkey. Windows' `RegisterHotKey` and macOS's `RegisterEventHotKey` report only the registered combination; neither needs a keyboard hook or accessibility rights.
- Keep the microphone open between recordings.
- Store or log audio or text.
