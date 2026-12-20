<p align="center">
  <img src="static/icon.svg" width="88" alt="">
</p>

<h1 align="center">CLIDA</h1>

<p align="center">
  A desktop window for the Claude Code CLI, similar to Claude Desktop, for Windows (WSL) and macOS.<br>
  Every chat has a rendered history, the real <code>claude</code> CLI in a terminal, and a merge-request view of what it changed.
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#a-short-tour">Tour</a> ·
  <a href="#features-at-a-glance">Features</a> ·
  <a href="#commands">Commands</a> ·
  <a href="#documentation">Documentation</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/chat-dark.png">
  <img src="docs/screenshots/chat-light.png" alt="A chat in CLIDA: the sidebar with folders, the chat's branch, ticket, note and working state, and buttons to answer Claude's question">
</picture>

<p align="center"><sub>All screenshots show made-up demo data, with the interface set to English.</sub></p>

## Why CLIDA

- **The real CLI.** Each chat runs `claude` itself in a terminal: permission prompts, slash commands and plan mode work as usual. CLIDA adds a window around it.
- **Many chats at once.** Every session has its own tab and keeps running when the tab is closed. A dot shows which one works, which waits for you and which is done.
- **See what a chat changed.** Its files, as a merge request would show them, with git's state of each. Comment on lines for Claude, then commit and push from the same view.
- **Nothing gets lost.** Chats outlive the CLI's cleanup, and Claude keeps a working state that survives each compaction of the context.
- **Less typing.** Options, open questions and review findings in Claude's answer become buttons and fields. Or dictate: tap a hotkey anywhere in Windows and speak, and whisper.cpp turns it into text on this machine (experimental).

The interface is in German (default) or English.

## Install

You need Python 3.9+, the `claude` CLI, and a Chromium browser: Edge or Chrome on the Windows side for WSL; Chrome, Edge, Brave or Chromium on macOS (without one, CLIDA opens in a normal browser tab).

```bash
git clone https://github.com/S34L-Nhan/clida.git ~/clida && ~/clida/install.sh
clida
```

`install.sh` puts `clida` into `~/.local/bin`, fetches the frontend libraries (installing npm if it is missing) and offers a desktop shortcut. It is safe to run again.

Voice input is installed on its own, with a few build tools more: see [Voice input](docs/voice.md#setting-it-up).

## A short tour

### Changes, like a merge request

![The changes view: files with their git state, the diff, a comment on four lines, and the commit box](docs/screenshots/changes.png)

Everything the chat changed, from before the chat to now, grouped by repository, with each file's state in git: committed, not committed, staged or untracked. Click a line number or drag over lines to write a comment; *Send to Claude* sends all comments to the chat as one message. Tick the files you want, write the message, and commit, or commit and push. [More on the changes view](docs/features.md#changes)

### Answer with a click

![Review findings under Claude's answer, as a list to tick, post or apply](docs/screenshots/review.png)

Under Claude's last answer, a form answers what it asks: options a), b), c) become buttons, open questions get a field each, and review findings become a list to tick, then post or apply. Code blocks get buttons too: Claude rewrites a block of text shorter, in English or German, or in Simplified Technical English, and an SQL block warns of placeholders still to fill in. [More on answering Claude](docs/features.md#answering-claude)

### A worktree for each chat

<img src="docs/screenshots/new-chat-worktree.png" width="340" align="right" alt="The new-chat dialog with a worktree on a new branch">

Tick *In its own git worktree* when you start a chat, and it works in a folder of its own inside the repository: on a new branch `clida/<title>`, or on one there is already, such as a ticket's branch. Parallel chats on one repository then never write into each other's files, and the changes view shows only that chat's work.

The bar under the chat's header shows the branch and what is not committed yet. Merging a `clida/…` branch back and removing the worktree are a button each, and a page lists all worktrees to clean up the done ones. A chat that started without a worktree can move into one later. [More on worktrees](docs/features.md#worktrees)

<br clear="right">

### What did I do yesterday?

![The start page: calendar, the month in figures, and the chats of a day with Claude's summary](docs/screenshots/start-page.png)

The start page shows what was done with Claude on which day, for the daily standup: a calendar shaded by the prompts of each day, the month in figures, and the chats of a day with their prompts, tickets and cost. *Sum up with Claude* turns the day into a few bullet points; *Copy list* copies its chats. [More on the start page](docs/features.md#start-page)

### In your colors

Besides light, dark and *System* (light or dark as the operating system is), there are eight more color themes, here with the same chat as above. The terminal takes the theme's colors too; set the CLI's own theme once with `/theme` to *Auto (match terminal)*. [More on appearance](docs/settings.md#appearance)

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/theme-solarized-light.png" alt="The same chat in Solarized Light"><br><sub>Solarized Light</sub></td>
    <td align="center"><img src="docs/screenshots/theme-solarized-dark.png" alt="The same chat in Solarized Dark"><br><sub>Solarized Dark</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/theme-catppuccin-latte.png" alt="The same chat in Catppuccin Latte"><br><sub>Catppuccin Latte</sub></td>
    <td align="center"><img src="docs/screenshots/theme-catppuccin-mocha.png" alt="The same chat in Catppuccin Mocha"><br><sub>Catppuccin Mocha</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/theme-nord.png" alt="The same chat in Nord"><br><sub>Nord</sub></td>
    <td align="center"><img src="docs/screenshots/theme-dracula.png" alt="The same chat in Dracula"><br><sub>Dracula</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/theme-gruvbox-dark.png" alt="The same chat in Gruvbox Dark"><br><sub>Gruvbox Dark</sub></td>
    <td align="center"><img src="docs/screenshots/theme-tokyo-night.png" alt="The same chat in Tokyo Night"><br><sub>Tokyo Night</sub></td>
  </tr>
</table>

## Features at a glance

| Feature | What it does |
|---|---|
| **[Chats](docs/features.md#chats)** | All past chats, grouped by date. Search by title, folder and first or last prompt, or in everything that was said. Folders, which CLIDA can sort chats into on a click or on its own. Archive, delete, and the cost of each chat and of the day. |
| **[Each chat](docs/features.md#each-chat)** | Three views: the history as Markdown, the real CLI in a terminal, and the changes. A finished chat can be resumed with a click. |
| **[The bar under the header](docs/features.md#the-bar-under-the-header)** | The branch, commits ahead and behind, files not committed, and chips for the Jira tickets, merge requests and Sentry issues the chat names. |
| **[Answering Claude](docs/features.md#answering-claude)** | Buttons and fields for options, open questions, yes or no, and review findings. Rewrite buttons on text blocks, placeholder warnings on SQL. |
| **[Back to a message](docs/features.md#back-to-a-message)** | Fork a new chat from any message. Restore the files to how they were before a prompt (experimental). |
| **[Changes](docs/features.md#changes)** | A merge-request view of what the chat changed, with comments for Claude, commit and push. |
| **[Worktrees](docs/features.md#worktrees)** | A git worktree for each chat, on a new or an existing branch; merge, remove, or move a chat into one later. A [page](docs/features.md#worktrees-page) of all worktrees. |
| **[Merge requests](docs/features.md#merge-requests)** | All open merge requests of your GitLab projects with reviewers, threads and pipeline. Approve, request changes, or start a review in a new chat. Off by default. |
| **[Start page](docs/features.md#start-page)** | A calendar of your work with Claude, the month in figures, and a day's chats with a summary for the standup. |
| **[Notes](docs/features.md#notes)** | Private notes on a chat or on a message. Claude never sees them. |
| **[Working state](docs/working-state.md)** | Claude keeps a short file on where the work stands, and gets it back after each compaction. |
| **[Attachments](docs/features.md#attachments)** | Paste screenshots, drop files or folders on the terminal. |
| **[Color themes](docs/settings.md#appearance)** | System, light and dark, and Solarized, Catppuccin, Nord, Dracula, Gruvbox and Tokyo Night ([pictures](#in-your-colors)); the terminal takes the theme's colors too. How strongly diffs are tinted, from subtle to vivid. |
| **[Voice input](docs/voice.md)** | Dictate to a chat: tap a hotkey that works anywhere in Windows (or a chat's microphone button), speak, pause. whisper.cpp recognizes German and English on this machine; rules take out *äh* and stutters and put your own terms right, Claude smooths the rest and resolves "no, wait" if you want. Then a preview to check, a countdown, or straight into the chat. Choose the microphone; a calibration from sentences read aloud proposes pause, model and terms. Off by default, experimental. |
| **[Settings](docs/settings.md)** | One window: the areas on the left with their categories, modules that open and close, and one search over all settings, shortcuts and connectors. Language, notifications, appearance, compaction and voice input. Every feature beyond the core can be switched off. |

## Commands

```bash
clida            # open the window (starts the server if needed)
clida status     # is the server running, and which sessions
clida stop       # stop the server (asks if sessions are running; --force skips that)
clida restart    # stop and start; an open window reloads by itself
clida update     # pull the newest version of the current branch and restart
clida dev        # switch to the branch dev (the newest, still experimental) and restart
clida main       # switch back to main (the released version) and restart
clida serve      # run the server in the foreground with logs
clida url        # a one-time login link (60 s) for another browser
clida shortcut   # create the desktop shortcut again
clida voice install   # build whisper.cpp and the voice bridge, fetch the model (see Voice input)
clida voice status    # what voice input has installed, and what is out of date
```

`clida update` always pulls the branch clida is on: `main` after the install, `dev` after `clida dev`. `clida dev` and `clida main` only switch, to the branch as this checkout has it, and say when origin has newer commits for `clida update` to pull. Both refuse while `~/clida` has changes not committed.

A restart, update or switch ends running sessions, so they ask first. Their history is kept, and *Fortsetzen* (resume) brings them back.

## Keyboard shortcuts

The defaults; CLIDA's own can be changed in the settings (see [Settings](docs/settings.md#keyboard-shortcuts)).

| Windows (WSL) | macOS | Action |
|---|---|---|
| Ctrl+Shift+O | ⌘⇧O | New chat |
| Ctrl+Shift+B | ⌘⇧B | Toggle sidebar |
| Ctrl+Shift+F | ⌘⇧F | Search chats |
| Ctrl+PgUp / PgDn | ⌘⌥← / → | Switch tab |
| Shift+Enter | ⇧↩ | New line in the terminal |
| Ctrl+C with a selection | ⌘C | Copy (without a selection, Ctrl+C goes to the CLI) |
| F2 | F2 | Rename the selected chat or tab |
| F5 | F5 | Reload the window (open notes are saved first) |
| Middle-click a tab | Middle-click a tab | Close it |
| Ctrl+Alt+Space | – | Dictate, anywhere in Windows (with voice input on) |

Tabs can be reordered by dragging. Browser shortcuts that make no sense in an app (print, save, history, back/forward, developer tools) are switched off outside the terminal; in the terminal those keys go to the CLI as usual.

## Limitations

- Sessions live in the server. `clida stop`, `wsl --shutdown` or a reboot ends them; resume them afterwards.
- On WSL with NAT networking, Windows reaches CLIDA through WSL's localhost relay, which sometimes hangs. CLIDA detects this and says so; `wsl --shutdown` fixes it. Mirrored networking (`networkingMode=mirrored` in `.wslconfig`) avoids the relay.
- Dropped files are copies, so Claude's edits to them do not reach the original. For project files, use `@` in the CLI.
- macOS support has only been tested in a simulation, not on a real Mac.
- Voice input works on Windows (CLIDA on WSL) only so far; the macOS bridge is still to come ([bridge/macos](bridge/macos/README.md)).

## Documentation

| Page | What it covers |
|---|---|
| [Features](docs/features.md) | Every feature in detail: chats, the history, answering Claude, forks, the changes view, worktrees, merge requests, the start page, notes, attachments |
| [Working state](docs/working-state.md) | How Claude's notes on the work survive a compaction, and what CLIDA gives each CLI for it |
| [Settings](docs/settings.md) | The settings window and its search, language, notifications, compaction, color themes and diff colors, the features you can switch off, voice input, connectors, keyboard shortcuts |
| [Voice input](docs/voice.md) | Dictating to a chat: setting it up, the hotkey, sending, the microphone, cleaning, models and terms, calibrating, privacy, when something does not work |
| [For developers](docs/development.md) | Layout of the code, adding a setting or a feature, security, where CLIDA keeps its data |

## License

MIT, see [LICENSE](LICENSE). The frontend libraries in `node_modules` keep their own licenses: MIT (xterm.js, marked), BSD-3-Clause (highlight.js) and MPL-2.0 or Apache-2.0 (DOMPurify). What voice input fetches is listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
