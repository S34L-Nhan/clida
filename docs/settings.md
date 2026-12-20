# Settings

[← README](../README.md) · [Features](features.md) · [Working state](working-state.md) · **Settings** · [For developers](development.md)

The interface is in German (default) or English. Labels are quoted in German with the English meaning.

*Einstellungen* (settings) at the bottom of the sidebar. Changes apply at once.

On the left are the four areas: *Allgemein* (general), *Funktionen* (features), *Tastenkürzel* (keyboard shortcuts) and *Konnektoren* (connectors). The area shown lists its categories below it, and a click on one opens that module and scrolls to it. Each category is a module that opens and closes. Closed, its head shows what is set (the values, how many features are on, how many shortcuts), and a **!** when a note waits inside. The window remembers which modules are open; *Alle aufklappen* / *Alle zuklappen* (expand / collapse all) opens or closes all of the area shown.

The field *Einstellungen durchsuchen* (search settings) above the areas looks through all of them at once: names, hints, choices, shortcuts and their keys, connectors. Only what matches stays, with its modules open, and the bar lists the categories that have hits. Esc empties the field, a second Esc closes the settings.

## General

The area **Allgemein** (general) holds the modules General, Compaction, [Voice input](#voice-input) (while it is on) and Appearance.

- **Sprache** (language): German or English. Claude still answers in the language you write in.
- **Benachrichtigungen** (notifications): while CLIDA is not in front, a system notification when a session waits for you, and by default also when one is done. A click on it opens the chat. They need a CLI that reports its state (any recent one). The browser asks on your first click whether CLIDA may show them (a dismissed question comes again a few times); on Windows they appear in the notification center (unless Focus Assist holds them back).

## Compaction

Under **Kompaktierung** (compaction), see [Working state](working-state.md):

- **Automatisch kompaktieren bei** (compact on its own at): the context size at which the CLI compacts on its own, its `autoCompactWindow` (what `/autocompact` sets in the CLI). *Automatisch* leaves it to the CLI, which tunes it per model; a fixed value can cost many tokens, above all when resuming long chats. For CLIs started or resumed after the change.
- **Anweisungen für die Zusammenfassung** (instructions for the summary): what a compaction is to keep and leave out. CLIDA's own are filled in; *Standard* (default) brings them back, an empty field gives none. The hook reads them, and the language for its own, at each compaction, so a change applies to running chats too (those started since CLIDA had this). With the working state off, only instructions of your own go along, and only to chats started after that.

## Appearance

Under **Darstellung** (appearance):

- **Farbschema** (color theme): *System* (light or dark as the operating system is), light and dark, and Solarized Light and Dark, Catppuccin Latte and Mocha, Nord, Dracula, Gruvbox Dark and Tokyo Night. It colors the terminal too. Set the CLI's own theme once with `/theme` to *Auto (match terminal)*.
- **Diff-Farben** (diff colors): how strongly added and removed lines are tinted in the changes view, from subtle to vivid. Comments and selected lines have their own color.

## Features

The area **Funktionen** (features) switches what CLIDA does beyond its core (chats, search, folders, history, terminal, the changes view, notes, attachments) on and off. Off is off for the server too: it refuses the feature's requests, and its own work in the background (sorting, the archive) stops. Work begun before goes on to its end: a day's summary or a sorting under way, and the CLIs already running keep what they got when they started (hooks, system prompt), until they start anew.

What does something on its own, without a click, that costs money, sends data out or changes the CLI is off by default, and so is a new feature while it is marked *experimentell* (experimental). The one exception is the working state: it changes each CLI CLIDA starts, but it is what CLIDA is for. A feature that needs another (*Tag zusammenfassen* the start page, *automatisch einsortieren* the sorting) does nothing while that one is off, and says so. Switching *Chats behalten* off asks first.

| Feature | Default | Off |
|---|---|---|
| **Startseite** (start page) | on | the start page keeps its title and *Neuer Chat*, without calendar, figures and day; the CLI's prompt history is not read for it |
| **Tag mit Claude zusammenfassen** (sum up a day) | on (`claude -p`, on a click) | no button; summaries made before still show |
| **Chats in Ordner einsortieren** (sort chats into folders) | on (`claude -p`, on a click) | no wand, and no sorting on its own either; switched on again, sorting on its own takes only chats begun from then on |
| **Chats automatisch einsortieren** (sort chats on their own) | off | see [Folders](features.md#chats) |
| **Arbeitsstand** (working state) | on | no system prompt lines, no hooks, unless you wrote instructions of your own for the summary (see [Working state](working-state.md)) |
| **Chats behalten** (keep chats) | on | no new hard links in `~/.clida/archive`, no offer for `cleanupPeriodDays`; the archive stays, and a link in it still moves along with its transcript |
| **Antwort-Helfer** (answer helpers) | on | no forms under Claude's last answer, no buttons and SQL notes on code blocks |
| **Abzweigen** (fork) | on | no fork button |
| **Dateien zurücksetzen** (restore files) | off, experimental | no restore button |
| **Tickets und Merge Requests unter dem Kopf** | on | no chips under the header (the chats' tickets are still found: the start page and sorting use them) |
| **Merge Requests (GitLab)** | off (asks GitLab without a click; who is signed in with glab and never chose is told once) | no merge requests page, no state on a merge request's chip (a plain link), no review or approval; glab is not run for it |
| **Worktrees** | on | no new worktrees and no worktrees page; a chat in one already can still merge and remove it |
| **Committen und pushen** (commit and push) | on | the changes view only shows |
| **Konnektoren** (connectors) | on | the connectors area only revokes accesses, it no longer renews or signs in |
| **Spracheingabe** (voice input) | off, experimental | no microphone button and no voice settings; the host bridge is sent away and not started, its hotkey is free again. See [Voice input](voice.md) |
| **Diktat von Claude glätten** (smooth dictation with Claude) | off, experimental (`claude -p` for each dictation) | only the rules on this machine clean what was heard |

## Voice input

Shown while the feature *Spracheingabe* is on; see [Voice input](voice.md).

- **Tastenkombination** (key combination): the global hotkey, Ctrl+Alt+Space by default. Click the field and press the new one; letters, digits and space need a modifier, F-keys do not.
- **Aufnehmen** (record): *Antippen, endet bei einer Pause* (tap, ends at a pause; the default), *Solange gehalten* (while held) or *Umschalten* (toggle).
- **Pause bis zum Ende** (pause until the end): how long it must be quiet before a tapped recording ends: 0.8, 1.2 (default), 2 or 3 s.
- **Nach dem Diktat** (after dictating): *Vorschau* (preview, Enter sends; the default), *Vorschau, sendet nach 3 s* (a countdown that typing or a click stops), or *Sofort senden* (no preview, CLIDA stays in the background).
- **Sprache** (language): *Automatisch* (German or English, picked for each dictation), German or English.
- **Modell** (model): `small`, `medium` or `turbo`; one not installed yet says so, with the command that fetches it.
- **Mikrofon** (microphone): Windows' default, or one of the microphones the bridge reports. Also on a right-click on a chat's microphone button, and in the bridge's icon menu.
- **Kalibrieren** (calibrate): read a few sentences, and CLIDA proposes the settings below from them; see [Voice input](voice.md#calibrating).
- **Entwicklerbegriffe** (developer terms): on by default; whisper is told a few sentences with commit, branch, merge request, build, stack trace, deploy and the like first. Off for who does not dictate about code.
- **Wörter, die Whisper kennen soll** (words whisper should know): your own names and terms it should spell right; they win over the developer terms. See [Voice input](voice.md#terms).

## Where settings are kept

The settings are kept in `~/.clida/settings.json`, also those another version of CLIDA has (`clida main` and `clida dev` switch between them) and values this one cannot use; those it names in `~/.clida/server.log` and leaves as they are. The server marks the switched-off features on the page as it sends it, so their controls never show for a moment, and a change made in another window shows within seconds.

## Connectors

The area **Konnektoren** (connectors) lists the accesses Claude reaches other services with besides its own login, with what each may do. Tokens stay in the server; the page only gets names, scopes and dates.

- **GitLab**, every host in glab's config: the user, the token's name, scopes, expiry (yellow within a month) and last use. *Erneuern* (renew) rotates the token on GitLab, with the same scopes and the same lifetime (one year at most), and puts the new one into glab and into git's plain-text store (`~/.git-credentials`, where git keeps a copy of glab's token when `credential.helper = store`). The old token stops working everywhere. *Widerrufen* (revoke) revokes it on GitLab and removes it from both. *Anmelden* (sign in) takes a token made on GitLab's page, once GitLab accepts it.
- **GitHub**, the accounts of Git Credential Manager, if git uses it for github.com: the scopes GitHub reports for the token. *Neu anmelden* (sign in again) opens GCM's sign-in; *Abmelden* (sign out) removes the account from GCM. The grant itself stays on GitHub until it is revoked under Settings → Applications, which the area links to.
- **MCP connectors**, everything `claude mcp list` shows outside a project, with its health. A claude.ai connector (Jira and Confluence through Atlassian's, for one) is connected with `claude mcp login`, which opens claude.ai in the browser; claude.ai decides what it may do and disconnects it on its connectors page. Other HTTP servers sign in with OAuth in the browser and out with `claude mcp logout`.

## Keyboard shortcuts

The area **Tastenkürzel** (keyboard shortcuts) lists CLIDA's own shortcuts and the Claude CLI's, each with its keys now. *Ändern* (change) waits for the new key (Esc gives up), the arrow next to it goes back to the default, and nothing is stored before *Speichern* (save). A key taken twice is shown and cannot be saved; keys that never reach the CLI (Ctrl+C, the Windows or ⌘ key, a key CLIDA takes itself) are refused or marked. The CLI's shortcuts go to `~/.claude/keybindings.json`, which every running session reads again at once; what else that file holds stays. A handy one: *Eingabe beiseitelegen* (stash) on Ctrl+A empties the input in one go, and a second press brings the text back.
