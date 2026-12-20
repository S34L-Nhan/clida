# Voice input

[← README](../README.md) · [Features](features.md) · [Settings](settings.md) · [Bridges](../bridge/README.md) · **Voice input**

Dictate to a chat instead of typing: tap a key combination (or a chat's microphone button), speak, pause. whisper.cpp turns the speech into text on this machine, rules take out *äh* and words said twice, Claude smooths the rest if you want, and a preview shows the text to check and edit. Enter sends it to the chat.

Off by default, and experimental. Windows (CLIDA on WSL) only, so far.

## Setting it up

1. The tools to build whisper.cpp and the bridge, once: `sudo apt install cmake g++ git mingw-w64` (on a Mac: `xcode-select --install` and `brew install cmake`).
2. `clida voice install`. It fetches whisper.cpp at a fixed version and builds it for this machine's CPU, downloads the model the settings name (`small` at first, 190 MB), the voice detection model (1 MB) and a small model that tells German from English (`base`, 60 MB), and builds the Windows bridge. A few minutes; running it again only does what is missing or out of date. If it has to build the bridge again while one runs, it stops that one and has the running CLIDA start the new one. `clida voice install --model turbo` fetches another model; `clida voice status` shows what is there.
3. In CLIDA: *Settings › Features › Spracheingabe* (voice input) on. The bridge starts by itself, and its microphone icon appears in the notification area: green when it is ready.

If Windows denies the microphone, CLIDA says so: allow it in *Settings › Privacy & security › Microphone › Let desktop apps access your microphone*.

## Dictating

- **The hotkey**: Ctrl+Alt+Space by default. It works anywhere in Windows, also when CLIDA is not in front. A single key such as F9 works too (*Settings › Spracheingabe › Tastenkombination*). A key that types something needs Ctrl, Alt or Win (Shift alone would take every capital letter); Pause cannot be held and is none. A letter is the one printed on the key: Ctrl+Alt+Z on a German keyboard is Z.
- **The button**: the microphone in a chat's header.
- **How a recording ends** (*Aufnehmen*):
  - *Antippen, endet bei einer Pause* (tap; the default): press once and speak; it ends when you have been quiet for a moment (*Pause bis zum Ende*, 1.2 s by default). Pressing again ends it at once. Said nothing for 8 s: it ends, with nothing to transcribe.
  - *Solange gehalten* (while held): records as long as the key or the button is down.
  - *Umschalten* (toggle): press once to begin, once more to end.
- While recording, a pill at the bottom of the chat shows the level, the time and the microphone; **Esc** drops the recording. A recording ends by itself after 2 minutes.

The pause is told from the level: speech is what is well above the room's noise, which the recording follows as it goes. A steady noise (a fan) is not speech; a loud room may end a recording later or need pressing again.

### After dictating

*Nach dem Diktat*:

- *Vorschau* (preview; the default): the text to check and edit; Enter sends it. CLIDA comes to the front for it.
- *Vorschau, sendet nach 3 s*: the same, but it sends itself after a countdown. Typing in it or a click stops the countdown; Esc discards it.
- *Sofort senden* (at once): no preview; the text goes to the chat shown when you dictated, and CLIDA stays where it is. Without a chat open, when that chat closed meanwhile, or when it cannot be sent, the preview comes instead, so nothing is lost. Two dictations in a row each wait for their own turn.

With Claude smoothing on, the countdown and sending at once wait for Claude's version (at most 40 s).

The preview names the chat the text goes to: the one shown. While its text is on its way (a busy chat may take a while) the field is locked, and a dictation that comes meanwhile opens a preview of its own after. In it:

| Key | Does |
|---|---|
| Enter | Send to the chat |
| Shift+Enter | New line |
| Ctrl+Enter | Put the text into the CLI's prompt without sending it |
| Esc | Discard it |

*Weiter diktieren* (the microphone in the preview) adds another piece to the text. *Wie erkannt* shows what whisper heard before any cleaning.

### The microphone

Windows' default microphone unless you choose one. Three places do it, and all three keep the same setting:

- a right-click on a chat's microphone button;
- the bridge's icon in the notification area (a click), *Mikrofon*;
- *Settings › Spracheingabe › Mikrofon*.

The names are those of Windows' sound settings; the pill while recording shows which one is used.

## Cleaning

Always, on this machine:

- hesitation sounds go: äh, ähm, öhm, hm, mhm; uh, um, erm (*um* only in English: in German it is a word);
- a word, or two or three, said twice in a row goes once: *ich ich*, *in der in der*;
- what is said twice on purpose stays: *die Datei, die die Werte hat*, *Können Sie sie löschen?*, *that that*, *sehr sehr*, and numbers (*8 0 8 0*);
- tags for noise go when they stand alone (*[BLANK_AUDIO]*, *(Musik)*, *\*lacht\**), not an index or a pattern (*array[index]*, *\*.py*);
- what whisper makes up from silence (*Untertitel im Auftrag des ZDF*, *Thanks for watching*): a dictation that is nothing else is dropped, and the toast shows what was heard; at the end of a longer one, that sentence goes. Speech about subtitles is speech: it counts only when it is all there is;
- a dictation of only *äh* and the like becomes nothing, and the toast says so.

With the feature *Diktat von Claude glätten* on, Claude (Haiku, `claude -p` without tools) also takes out filler words that may carry meaning (*also*, *halt*, *like*), slips and false starts (keeping the correction in *öffne die … nein, schließ die Datei*), and fixes grammar and punctuation, without adding or rewording anything. The preview shows the text after the rules at once and puts Claude's version in when it comes, unless you edited the text meanwhile. A dictation is mostly an instruction for the chat, which Claude might carry out instead of cleaning it; so its answer is dropped when it is much longer or shorter, holds code that was not dictated, leaves out a *nicht*, *kein* or *don't* (unless you took something back: *nein, warte*), turns a question into a statement, or has many words that were not said (rephrased, translated). The text after the rules stands then, and the preview says why. Smoothing costs a little for each dictation and sends the text to Anthropic, where it would go next anyway.

## Models

Measured on a Ryzen 5 7600X (6 cores) in WSL, for 5.7 s of German speech. *Automatisch* adds the language model's 0.6 s (measured with `small`, the same for the others):

| Model | Language automatic | Language fixed | Memory | Download |
|---|---|---|---|---|
| `small` (default) | 1.1–1.3 s | 0.8 s | 390 MB | 190 MB |
| `medium` | about 2.9 s | 2.3 s | 970 MB | 540 MB |
| `turbo` (large-v3-turbo) | about 4.2 s | 3.6 s | 720 MB | 575 MB |

The language model (`base`, 60 MB) takes some 100 MB of memory more.

Larger models recognize more exactly, names and terms above all. *Automatisch* picks German or English for each dictation, which takes about 0.6 s more whatever the model: a small model of its own (`base`) listens to up to 30 s for it. Cut shorter, the decision went wrong for a real voice (German heard as English, and translated); a fixed language saves the step. 

### Terms

whisper is told what to expect before it listens, which makes it spell those words right more often:

- *Entwicklerbegriffe* (developer terms; on by default): a few sentences with commit, branch, merge request, build, pipeline, stack trace, deploy, staging, Jira, API and the like. Tested: "Build" instead of "Bild", "Stacktrace" instead of "Stockdrese", "Merge Request" instead of "Merch-Request", "Staging" instead of "Steaching". They stand in sentences, not as a list: given a long list, whisper wrote lists.
- *Wörter, die Whisper kennen soll* (words whisper should know): your own names and terms, separated by commas: project names, ticket keys, classes. They come after the developer terms and win over them: whisper keeps only the last 224 tokens of what it is told, so the built-in sentences give way first.

Being told only biases whisper: a term you say a little differently can still come out a letter off. So after the rules, your own terms that look like no ordinary word (camel case like *VoiceCore*, or a dot, underscore or digit like *settings.py*, six characters or more) are put right where the text has them one letter off, in other case, or in two words: *VoiceCorr*, *voicecore*, *Voice Core* and *NewEy-Mikrofon* become *VoiceCore* and *NewEye-Mikrofon*. Ordinary words, acronyms and short terms are left alone (*Commit*/*Commits*, *WMS*/*CMS*, *CMake*/*make*), as are a term with an ending (*des VoiceCores*) and names whose digits differ (*config1.py*). Claude's smoothing gets the text with the terms put right.

The model stays loaded while it is used and goes after 30 minutes without a dictation; the next one loads it again (a second or three), while you speak.

## Calibrating

*Settings › Spracheingabe › Kalibrieren*: you read eight sentences CLIDA knows, and your own if you add some (project names, ticket keys, classes: one a line; they are kept for the next time). Tap, read, wait, as when dictating; after each, CLIDA shows what it heard, and *Nochmal* records it again. Then it measures with these recordings and proposes settings, each to tick or leave:

- **Microphone**: the room's noise and your voice's level; too quiet, overdriven or noisy is said, with what helps.
- **Pause until the end**: your longest pause inside a sentence (one sentence asks for a moment's thought), and the setting that does not cut you off there.
- **Vocabulary**: the terms whisper got wrong. They are told to whisper and the recordings transcribed again; only those that then come out right are proposed. Terms whisper is told already (yours, the developer terms) are not proposed again.
- **Language**: whether *Automatisch* told German from English right. German taken for English proposes fixed German (not ticked: English dictation would suffer); short English sentences taken for German, which happens, are only reported.
- **Model**: each installed model's error rate and time for 6 s of speech; one missing can be fetched from the dialog. A switch is proposed when it is clearly more exact (5 points or more), ticked only when it takes at most 4.5 s.

Errors are counted in words, without case and punctuation, on the text as you would get it (after the rules), on the speech of each recording without the quiet around it, as a dictation is transcribed. A model is proposed only after at least 40 words read: a few sentences say too little. The recordings stay in memory for the calibration and are gone when the dialog closes, when its window is reloaded or closed, or after 15 minutes without use; *Abbrechen* also stops a measuring under way. Comparing large models takes a while: about a minute for `turbo` with eight sentences.

Whisper itself does not learn your voice: that would take hours of recordings and a GPU. What is set is everything around it.

## Privacy

- Audio stays on this machine. The bridge sends it to the CLIDA server over localhost; nothing stores it, and it is gone once transcribed.
- Recognized text goes out only with *Diktat von Claude glätten* on, to Anthropic.
- The bridge registers its hotkey with Windows and learns of no other key. The microphone is open only while recording: Windows' microphone sign shows when.
- The bridge has a token of its own, new with each start of CLIDA and only in memory, which opens its channel to the server and nothing else. Neither side sends it: each proves that it knows it, so the bridge records for nobody but the real server.
- Claude's smoothing runs apart from your own Claude Code: without your hooks, `CLAUDE.md` and auto-memory.

## When something does not work

| What you see | What to do |
|---|---|
| The microphone button is faded, *Voice-Bridge nicht verbunden* | Click it: the bridge starts. *nicht gebaut*: run `clida voice install` |
| *Die Spracherkennung ist nicht installiert* | `clida voice install` (with `--model` for another model) |
| *Die Tastenkombination ist schon belegt* (the icon is amber) | Another program has it: choose another in the settings |
| *Nur Stille aufgenommen* | The microphone is muted, or another one is the default: choose it in the settings |
| *Windows verweigert den Zugriff aufs Mikrofon* | Windows' privacy settings, see above |
| Whisper does not start | `~/.clida/voice/worker.log` says why (the calibration's: `worker-calibration.log`) |
| *Die Spracherkennung ist älter als CLIDA* | CLIDA was updated: `clida voice install` builds the worker again (the bridge is built again by itself when it starts) |
| *Sah nach Rauschen aus und ist verworfen* | whisper wrote what it makes of noise (a subtitle credit); what it heard is shown. Say it again, closer to the microphone |
| German comes out as English, cut too early, too quiet | `touch ~/.clida/voice/diag`, restart CLIDA: each dictation then writes a line of figures to `~/.clida/server.log` (length, what was cut, noise and loudest level, how German and English it sounded with the short and the full window), never its text. Remove the file to stop |
| The bridge's icon stays grey | Its log says why: `%LOCALAPPDATA%\clida\voice-bridge\bridge.log` (connections, hotkey, microphone; never audio or text) |

## How it is built

The bridge on Windows only reports its hotkey and records on command; the server decides when a recording starts and ends, keeps the limits, and hands it to whisper.cpp, which runs as a process of its own (`clida-whisper`, built from `clida/voice/native/worker.cpp` against whisper.cpp) and speaks over its stdin and stdout, with no port. See [Bridges](../bridge/README.md), the [protocol](../bridge/PROTOCOL.md) and [For developers](development.md). The licenses of what `clida voice install` fetches are in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
