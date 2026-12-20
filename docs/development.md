# For developers

[← README](../README.md) · [Features](features.md) · [Working state](working-state.md) · [Settings](settings.md) · **For developers**

## Layout

- `clida/`: the server, Python stdlib only. It listens on `127.0.0.1:47321`.
  - `terminals.py` runs each session as the real `claude` CLI in a pty.
  - `transcripts.py` indexes the transcripts in `~/.claude/projects/` incrementally, sums tokens and cost, finds the files each chat edited and the tickets, merge requests and Sentry issues it names, copies a chat up to a message for a fork, and keeps the archive of hard links (`keep`, `restore`).
  - `search.py` keeps the full-text index of all prompts and answers (SQLite FTS5 with trigrams), read on incrementally like the chat index.
  - `gitrepo.py` adds what changed in the chat's git repositories. Every git call uses `--no-optional-locks`, so it never blocks Claude's own commits.
  - `registry.py` reads the state each running CLI reports in `~/.claude/sessions/`.
  - `worktrees.py` makes, merges and removes the worktrees of chats started in one, and lists the branches the new-chat dialog offers.
  - `commits.py` commits the files ticked in the changes view and pushes their branch.
  - `mrs.py` asks GitLab through glab where a merge request stands, builds the merge requests page (GraphQL), and approves or requests changes.
  - `wtadmin.py` lists all worktrees of a repository and removes done ones, says where a folder stands in git (the bar under a chat's header), and fast-forwards the main checkout.
  - `connectors.py` lists the accesses of the settings' connectors area (glab, Git Credential Manager, `claude mcp`) and renews or revokes them through those tools.
  - `keybindings.py` reads and writes the shortcuts: CLIDA's own and the CLI's `~/.claude/keybindings.json`, with the CLI actions the settings list and their defaults.
  - `memory.py` keeps each chat's working state and gives every CLI the arguments for it (`--append-system-prompt`, `--settings` with the hooks and the permission rule). `precompact.py` is the compaction hook, a script of its own run by the CLI, which always exits 0, as exit 2 would stop the compaction; it also holds the one answer to which file a chat uses (`state_key`), which the server and `permit.py`, the `PreToolUse` hook, use too.
  - `journal.py` gathers prompts and cost by day for the start page and builds what a day's summary sends to the CLI; `Desk.journal_summary` in `app.py` runs it.
  - `sorting.py` decides which folder a chat in none goes to: the rules, what goes to Claude for the rest, and reading its answer; `Desk._sort` in `app.py` runs it, for the sidebar's button and in a thread for automatic sorting.
  - `settings.py` holds every setting with its allowed values and default, and `FEATURES`, the switches of the features area; `web.py` refuses a switched-off feature's routes (`FEATURE_ROUTES`).
  - `library.py` (folders, archive, what sorting decided and which chats the user moved by hand), `notes.py`, `ws.py` (WebSocket for the terminal and voice input).
  - `voice/`: voice input ([Voice input](voice.md)). `protocol.py` is the protocol with the host bridges, `core.py` what happens between a key and a text (held or toggled, limits, events for the window, the calibration's life), `bridge.py` the WebSocket endpoints for the bridge (its own token, proved, not sent) and the window, each with a queue of its own for what goes out, `engine.py` the whisper.cpp worker (`native/worker.cpp`, a process of its own on stdin and stdout), `cleanup.py` the rules and Claude's smoothing, `install.py` `clida voice install`, `launch.py` building and starting the bridge. Only `launch.py` and `install.py` know a platform.
- `bridge/`: the host bridges, one native program per platform for the hotkey and the microphone ([Bridges](../bridge/README.md), [protocol](../bridge/PROTOCOL.md)). `windows/` is C with the Win32 API only, cross-compiled in WSL with MinGW-w64; its JSON reader and protocol are portable C, which the tests build with sanitizers.
- `static/`: the frontend, plain JavaScript without a build step. `i18n.js` holds all texts in both languages; `voice.js` is voice input's part (button, indicator, preview). `tick.js` is a worker that times the status poll, so a minimized window still notices a session that waits.
- `bin/clida`: the launcher, plain bash that also runs on macOS's bash 3.2.
- `tests/`: unit tests, standard library only, run with `python3 -m unittest discover -s tests -t .`. They use a temporary folder for `~/.clida` and `~/.claude` and start no real CLI. Voice input's tests use stand-ins for whisper and the bridge; the real ones run when asked: `CLIDA_TEST_WHISPER` (a folder with `bin/clida-whisper` and `models/`) with `CLIDA_TEST_WAV` (`de.wav`, `en.wav`, 16 kHz mono), and on WSL the built Windows bridge (or `CLIDA_TEST_BRIDGE_EXE`), recording a second from the microphone only with `CLIDA_TEST_MIC=1`. With a C compiler (gcc), the bridge's portable C runs under the address and undefined-behaviour sanitizers.
- `bench/retention.py`: measures how much of a conversation survives a compaction, with and without CLIDA's working state, in sessions of the real CLI (it costs tokens; see its docstring). `bench/material` holds the made-up texts and the session's script, `bench/legacy` CLIDA's texts from before, for comparison.

## Adding a setting

1. Allowed values and default in `SCHEMA` (`clida/settings.py`).
2. Control and effect in `SETTINGS` (`static/app.js`). Each group there is a module of the area *Allgemein* and a category in the bar; the search finds the new setting by its label, hint and choices without more.
3. Texts in `static/i18n.js`.

A new color theme is one block in `static/themes.css`, its name in `THEMES` (`static/app.js`) and its id in `SCHEMA`.

## Adding a feature

Not everyone wants every feature, so each one beyond the core gets a switch in the features area of the settings:

1. One entry in `FEATURES` (`clida/settings.py`): its default, the group (category) the features area shows it in, `requires` if it does nothing without another feature, `experimental`. **A new feature starts off and experimental.** Once it has proved itself it may default to on, unless it does something on its own, without a click, that costs money, sends data out or changes the CLI: that stays off. The window gets this table from the server; it keeps no copy.
2. Its routes in `FEATURE_ROUTES` (`clida/web.py`), so the server refuses them while it is off (403, code `feature_off`, naming the feature). Work the server does on its own (a thread, a scan, what a CLI gets at its start) asks `effective()` itself; so does a route that stays open for the rest (`start_terminal`, `connector_action`).
3. Its controls get the class `f-<name>`, with a line in the block of `[data-off~=…]` in `static/app.css`; what would load data on its own asks `feature('<name>')` first (`static/app.js`).
4. Its label and hint (`feat.<name>`, `feat.<name>Hint`) in `static/i18n.js`, in both languages, and a row in the table under [Features](settings.md#features) in the settings page. `tests/test_features.py` checks that each feature has its texts, and that each `f-` class has its rule.

One switch per feature, not per button: each switch doubles the combinations nobody tests.

## Security

Anyone who reaches the server can start terminals, so:

- it only listens on `127.0.0.1`;
- every request needs a token cookie (`HttpOnly`, `SameSite=Strict`), and the window logs in with a one-time ticket, so the token never appears in a URL. One path is the exception: `/ws/voice/bridge`, the voice input's host bridge, which has no browser and so no cookie. It has a token of its own, new with each start of the server and only in memory, and neither side sends it: each proves it knows it with an HMAC over two nonces ([protocol](../bridge/PROTOCOL.md#connecting)), so a program that takes the port while the server is away learns nothing. A request to that path with an `Origin` header is refused (a browser always sends one), and the token opens nothing else;
- foreign `Host` and `Origin` headers are rejected (DNS rebinding, other websites);
- a Content Security Policy allows only the server's own scripts, and rendered histories go through DOMPurify, so HTML in a transcript cannot run anything;
- `~/.clida` is private (mode 0700), since the index and log quote your prompts.

## Data

Everything CLIDA stores is in `~/.clida`: settings, voice input's worker and models (`voice/`; the Windows bridge itself in `%LOCALAPPDATA%\clida\voice-bridge`), its own keyboard shortcuts, titles, folders, notes, the working states (`memory/`, one file per chat, `links.json` for which chats share or were given which file, and `hook.log`), which chat has which worktree, the start page's summaries of a day (`journal/`), the chat index and the search index (caches, safe to delete), uploads, the server log, and `archive/`, hard links to every transcript (a copy where a link cannot be made), so chats outlive the CLI's cleanup; deleting a chat in CLIDA deletes its link too. The worktrees themselves live in their repositories, in `.claude/worktrees/` (before, next to them in `<repo>.worktrees/`, where older ones stay). A fork is a new transcript in `~/.claude/projects/` next to its original, with a copy of the original's file backups in `~/.claude/file-history/`. Shortcuts for the CLI are saved in its own `~/.claude/keybindings.json`. A file that cannot be read is moved aside as `<name>.corrupt-<time>` instead of being overwritten.

`CLIDA_PORT`, `CLIDA_HOME` and `CLIDA_CLAUDE` (path to the CLI) change the port and paths.
