# CLIDA

A desktop window for the Claude Code CLI, similar to Claude Desktop, for Windows (WSL) and macOS. Every chat has a rendered history, the real `claude` CLI in a terminal, and a merge-request view of what it changed.

The interface is in German (default) or English. Labels below are quoted in German with the English meaning.

## Install

You need Python 3.9+, the `claude` CLI, and a Chromium browser: Edge or Chrome on the Windows side for WSL; Chrome, Edge, Brave or Chromium on macOS (without one, CLIDA opens in a normal browser tab).

```bash
git clone https://github.com/S34L-Nhan/clida.git ~/clida && ~/clida/install.sh
clida
```

`install.sh` puts `clida` into `~/.local/bin`, fetches the frontend libraries (installing npm if it is missing) and offers a desktop shortcut. It is safe to run again.

## Features

### Chats

- **Sidebar**: all past chats from `~/.claude/projects`, grouped by date, with search.
- **Search**: finds chats by title, folder and first or last prompt. Tick *Erweiterte Suche* (advanced search) to search what was said in them too: one of your prompts or Claude's answers must hold the search text exactly as typed, spaces and all ("wms failed" does not find "failed: wms down"), from three characters on, in any case and also inside longer words. The first advanced search builds an index of all chats once, which can take a moment with a long history. With very many matches, the 300 chats with the newest ones are shown. A found chat shows the passage; a click opens it at that message, with the search text marked.
- **Rename**: double-click a title, use the pencil icon, or click the heading.
- **Folders**: create one with the folder icon, then drag chats in and out. Right-click a folder to rename or delete it.
- **Sorting into folders**: the magic wand next to it, shown while there are folders and chats in none, puts each chat in no folder into the folder it belongs to; a chat no folder clearly fits stays where it is. Rules come first and cost nothing: the folder's name is a word of the chat's title, or the name of a git repository the chat changed files in; or the chat names a ticket or merge request, or changed files in a repository, that chats of that folder do and chats of no other folder. A chat the rules place nowhere, or in two folders, goes to Claude (`claude -p` with Sonnet, no tools and no MCP servers, no transcript kept), with its title, first and last prompt, repositories and tickets, and the folder names with up to 15 titles of chats in each; one call decides up to 60 chats and costs about a cent. A chat Claude placed nowhere is asked about again only once it or the folders changed, so a second click costs nothing. CLIDA only puts chats into folders you made, and never moves a chat you moved by hand, also back into the main list. The tooltip of a sorted chat says why it is there. *Chats automatisch einsortieren* in the settings does the same on its own for each chat begun after you switched it on, once, after its first answer.
- **Archive and delete**: right-click a chat. *Archivieren* (archive) hides it but keeps it; *Löschen* (delete) removes it from disk for good, after asking.
- **Parallel sessions**: every session has its own tab and keeps running when the tab is closed. The dot shows its state: pulsing orange working, yellow waiting for you, green ready, ring running in a terminal outside CLIDA. A finished background session turns bold, and the window title shows `(n)`.
- **Cost**: the header shows what the chat has cost so far (hover for tokens), the sidebar shows today's total.
- **Chats stay**: the CLI deletes a transcript that has not changed for `cleanupPeriodDays` (30 by default), and the chat with it. CLIDA keeps a hard link to every transcript in `~/.clida/archive/`, which costs no disk space and which the CLI's cleanup cannot take. A chat that only the archive still has is marked *Archiv* (archive); *Fortsetzen* (resume) puts it back where the CLI looks for it. While `cleanupPeriodDays` is under a year, the sidebar offers to set it to ten years in `~/.claude/settings.json`.
- **Prompts only**: a chat you named, filed in a folder or wrote a note on, whose transcript the CLI deleted before CLIDA kept copies, stays in the sidebar, marked *nur Prompts* (prompts only). It shows your prompts from the CLI's prompt history (`~/.claude/history.jsonl`, pastes as placeholders); Claude's answers are gone, and it cannot be resumed.

### Each chat

The switch in the header has three views:

- **Verlauf** (history): the conversation rendered as Markdown, with syntax-highlighted, copyable code. The slider sets the text width.
- **Terminal**: the real `claude` CLI. Everything works as usual: permission prompts, slash commands, plan mode.
- **Änderungen** (changes): see below.

**Fortsetzen** (resume) restarts a finished chat with `claude --resume`. **Beenden** (stop) ends a running one. Closing a tab does neither.

### The bar under the header

Every chat has a bar under its header:

- **Where it works**: the branch (or the commit of a detached HEAD), whether that is a linked worktree, ↑ commits ahead of and ↓ behind its upstream, and files not committed yet. By the CLI's own report of its folder, so also after `EnterWorktree`. A chat in a worktree CLIDA made shows this in the worktree bar instead.
- **What it is about**: chips for the Jira tickets, merge requests and Sentry issues the chat names, most named first, the ones in its title before all others. A word like `WAWI-1234` counts as a ticket when a Jira link in any chat has that prefix, so `UTF-8` does not; only a link to a host with a dot in its name, and not one reserved for examples (`example.com`, `*.test`, `*.example`, `*.invalid`, `*.localhost`), counts, so a made-up one in test data teaches nothing. A merge request's chip shows where it stands on GitLab (through glab): ✓ approved, ✓✓ merged, ● pipeline passed, ✗ failed, ⚠ conflict, ↓ commits behind its target; hover for the details. A merge request on a GitLab glab is not signed in to stays a plain link: CLIDA asks no other host. A click opens the chip in the browser; right-click a ticket to make it the chat's title.

### Answering Claude

Under Claude's last answer, when nothing was said after it, a form answers what it asks:

- **Choices**: options a), b), c) under a question (`K8`, `D15`, `3.`), also in the question itself ("How do you decide G4: a), b) or c)?"), become buttons, each with a field for a note. *Antworten* (answer) sends `K8: b) – note`.
- **Open questions**: a numbered list of questions gets a field per question.
- **Yes / No** to the question an answer ends with.
- **Review findings**: the locations under *Blocking*, *Required* and *Suggestions* become a list to tick; *Ausgewählte posten* (post picked) or *Ausgewählte umsetzen* (apply picked) sends just those.

Code blocks in answers get more buttons. A block of text (a ticket text, a reply to a colleague) can be rewritten by Claude: *Kürzer* (shorter), *EN*, *DE*, or *STE* (ASD-STE100). An SQL block warns of placeholders still to fill in (`<kundennr>`, `:id`, `?`, `XXX`), also when you copy it, and *Ergebnis einfügen* (paste result) sends the rows you ran it to, naming the query and its columns.

Whatever these send goes into the chat's session; a chat that is not running is resumed first, and the history stays in view.

### Back to a message

Hover a message in the history for two more buttons next to the note icon:

- **Abzweigen** (fork): a new chat with the conversation up to that point starts in the terminal. From an answer it ends with that answer; from one of your prompts it ends just before it, and the prompt is typed in again, unsent, for you to change. The chat you forked from stays as it is.
- **Dateien zurücksetzen** (restore files), on your prompts: what Claude changed with Edit or Write from that prompt on goes back to how it was before, from the CLI's own checkpoints (what `/rewind` uses). Files it created are deleted; changes made by shell commands stay. Only while no CLI works in the chat's folder; this uses an option of the CLI that is not documented, so a future CLI may need an update of CLIDA.

Together they are the CLI's `/rewind`, without losing the conversation as it was.

### Changes

A merge-request view of everything the chat changed:

- **Files** on the left, as a tree or a list, grouped by git repository. Search with part of a path or a pattern like `*.vue` (press F to jump there).
- **Diffs** on the right, from before the chat to now, with line numbers. Commits made during the chat are listed on top.
- **Git state** per file: ✓ committed (with the commit), ● not committed, + staged, ± partly staged, ? untracked, ⊘ ignored. Files outside any repository, like Claude's memory, form their own group: they are never committed.
- **Comments**: click a line number, or drag over several lines, and write a question. *An Claude senden* (send to Claude) sends all comments to this chat's session as one message, with file, lines and code. If the chat is not running, CLIDA resumes it first.
- **Commit and push**: tick the files to commit in the list (the box at a repository ticks all of its files the search shows), write the message under the list, and press **Committen** (commit, also Ctrl+Enter) or **Committen und pushen** (commit and push). The ticked files go in as they are on disk, staged or not; other staged files stay staged and are left out. Files in several repositories get a commit in each, with the same message. Hooks run as usual, and if one fails, its message shows under the buttons and nothing is committed. The draft message survives a reload.
- **Push**: commits the remote does not have yet show as ↑n at the repository, and **Pushen** under the message pushes them. A push goes to the branch of the same name on the remote git would push to (the branch's `pushRemote`, `remote.pushDefault`, the remote it tracks, else `origin`), never by force, and never to an upstream with another name: a branch made from `origin/development` does not push into it. A branch without an upstream gets one with its first push. A push into the remote's default branch (what `origin/HEAD` points to, else `main` or `master`) asks first, also with *Committen und pushen*: a chat moved into its worktree later leaves its first changes in the repository, on that branch, and ticking files in both would push it. The server refuses such a push unless the window asked. CLIDA runs git without a terminal, so a remote that would ask for a login fails with git's message.

Files come from two sources: Claude's Edit and Write calls, and the git repositories the chat worked in (which also catches shell commands and commits). A worktree the chat made itself with `git worktree add` (or moved there with `git worktree move`) counts as one of them, also when the chat only changed files there with sed or a script; one it only looked into (`git -C … status`) does not, as it may be another chat's. Git cannot tell who changed a file, so other changes in the same repository during the chat show up too. Files over 512 KB and binary files get no diff.

### Worktrees

Tick *In eigenem Git-Worktree* (in its own git worktree) when you start a chat, and it works in a folder of its own inside the repository, where the CLI keeps its worktrees too: `<repo>/.claude/worktrees/<title>`. Parallel chats on one repository then never write into each other's files, and the changes view shows only that chat's work. If the repository does not ignore that folder yet, CLIDA adds `**/.claude/worktrees/` to its `.git/info/exclude` (local, unlike `.gitignore`).

The worktree takes one of two branches:

- **Neuer Branch clida/… von** (new branch from): a branch of its own, `clida/<title>`, from the base in the field. The field proposes the remote's default branch (`origin/HEAD`): the local branch of that name, or `origin/<name>` when the local one only lags behind it. Any local or remote branch goes; an empty field starts from where the repository stands. The new branch has no upstream.
- **Bestehender Branch** (existing branch): a branch there is already, such as a ticket's branch made in GitLab. One only a remote has gets a local branch that tracks it. A branch made on the remote after the last fetch shows after **Branches vom Remote holen (git fetch)**, under the fields or at the end of their list: CLIDA runs `git fetch --all` without a terminal, so a remote that would ask for a login fails with git's message. Git gives a branch to one worktree only, so a branch checked out elsewhere shows greyed out and cannot be taken.

In the chat:

- A bar under the header shows the branch, how many commits it is ahead of its base, and what is not committed yet.
- **In … mergen** (merge into …) merges a `clida/…` branch into its base, where that is checked out. It refuses while changes in the worktree are not committed; a conflict aborts the merge and leaves everything as it was. A remote base and an existing branch have no merge button: they go by push and merge request.
- **Worktree entfernen** (remove worktree) deletes the folder once no session works in it, and the branch if CLIDA made it; an existing branch stays. The history stays; the question names any commits that would be lost. Files of another user in the folder (root's, from a docker container that wrote `vendor/` or a cache there) stop it before anything is deleted, naming the folders: `git worktree remove` would otherwise delete the rest and git's own record of the worktree, then stop. A worktree git no longer knows (after such a removal) is deleted by CLIDA itself.
- A chat that runs in its repository without a worktree can get one later, once the ticket and its branch are there: the branch button in its header (**In eigenen Worktree verschieben**, move into a worktree of its own) offers the same two branches. CLIDA makes the worktree and types a request into the session to switch in with the CLI's `EnterWorktree` tool, only while the CLI is idle. The CLI moves the transcript to the worktree's project and goes on there, also when the chat is resumed later; until it has switched, the bar says the session still works in the repository. Uncommitted changes stay in the repository.
- A chat that goes on under a new id (`/clear`, `/resume`) and a fork of the chat work in the same worktree and show the same bar. Deleting the chat hands the worktree to one of them; a chat that holds its worktree alone asks first, as without it CLIDA could not reach the worktree any more.

Files git does not track (`.env`, `node_modules`) are not in a new worktree, and the CLI asks once whether you trust the new folder. On WSL, keep such repositories in the Linux file system: a worktree made from `/mnt/c/...` works in WSL, but Windows git and IDEs cannot use it, and checking out there is slow.

### Merge requests

*Merge Requests* at the bottom of the sidebar lists every open merge request of the projects your checkouts belong to, and of the ones you review or write merge requests in, on every GitLab glab is signed in to (GraphQL, the queries at the same time). Opened again, it shows the list as last loaded at once and brings it up to date meanwhile. Views: *Noch ohne Review* (not reviewed yet, the default: no approval, no reviewer's review, no review thread, no drafts), *Alle offenen* (all open), *Mir zugewiesen* (assigned to you as reviewer) and *Meine* (your own), with each view's count; filter by author, and search title, !number and branch. The choice is kept.

Each merge request shows every reviewer's state (*genehmigt* approved, *Änderungen angefordert* changes requested, *kommentiert* commented, *prüft gerade* reviewing), open threads, pipeline, conflicts, whether it is behind its target, and for one you reviewed the pushes since then.

- **Genehmigen** (approve), **Freigabe zurückziehen** (revoke approval) and **Änderungen anfordern** (request changes) act on GitLab in your name, after a question. An approval holds the version the page shows: after a new push GitLab refuses it. A change request ends when you approve; GitLab 19.7 offers no other way to withdraw it.
- **Review starten** (start review) opens a new chat in your checkout of the project (in a folder named like "review", if you have one) and sends `/sherlock-holmes <url>` if that skill is installed, else `/code-review <url>`. **Neue Commits prüfen** (review new commits) asks the chat that reviewed it to look again.
- On your own: **Änderungen umsetzen** (work in changes) and **Aktualisieren / Konflikt lösen** (update / resolve conflict) go to the chat that names the merge request, or start one.

Each row links the chats that name the merge request.

### Worktrees page

*Worktrees* at the bottom of the sidebar lists every worktree of a repository your chats worked in, also the ones Claude made with `git worktree add`: branch, *gemergt* (merged into the remote's default branch), *gepusht* (a detached checkout whose commit a remote branch has, like a review's), files not committed, a session running in it, its last checkout or commit, the chats that used it, and its size on request. *Erledigte auswählen* (pick done ones) ticks the merged or pushed ones without changes, and *entfernen* (remove) deletes them; a branch goes too when all its commits are in the default branch. Uncommitted work, a detached HEAD with commits no branch has, and a running session are named in the question or refused. *Aktualisieren (git pull --ff-only)* brings the main checkout up to its upstream, only by fast-forward.

### Start page

What was done with Claude on which day, for the daily standup. The start page shows while no tab is: after the last one is closed, or with a click on *CLIDA* at the top of the sidebar (with the sidebar folded in, the house icon next to the tabs). It stays after a reload.

- **Calendar**: a month, each day shaded by the prompts typed that day (on a log scale, so one long day does not leave all others pale); hover a day for its prompts, chats and cost. A click picks the day; the arrows go to other months.
- **The month in figures**: days with chats, chats, prompts and cost (the CLI's own figure), the folders with the most prompts, the tickets the month's chats name, and the time of day of the prompts.
- **The day**: its chats in the order they began, each with the time of its first and last prompt that day, its folder, cost that day, tickets and merge requests, your session note, and the prompts themselves (folded). A click on a title opens the chat. *Letzter Arbeitstag* (last working day) jumps to the last day before today with chats, which the page also opens with; *Heute* (today) to today.
- **Liste kopieren** (copy list) copies the day's chats as bullet points: title, tickets, merge requests.
- **Mit Claude zusammenfassen** (sum up with Claude) sends, for each chat of the day, its title, folder, tickets, your prompts and Claude's last answer that day to the CLI (`claude -p` with Sonnet, no tools and no MCP servers, no transcript kept; never your notes), which makes a few general bullet points for the standup of them, in the language set. Only on that click; it costs a cent or two. The result is kept in `~/.clida/journal/<day>.json` and shows again next time, with a note when the day had more since; *Neu zusammenfassen* (sum up again) replaces it.

Prompts come from the CLI's prompt history (`~/.claude/history.jsonl`), which it never cleans up, so a day keeps its prompts after the CLI deleted the chat (pastes as placeholders, like *nur Prompts*). The CLI's own commands that change nothing of the work (`/clear`, `/compact`, `/model` …) do not count. A chat only that history knows, in a temporary folder, is left out: scripts and tests run there. So is a chat deleted in CLIDA: the CLI's history keeps its prompts, CLIDA notes it in `~/.clida/deleted.json`. A chat without a prompt that day but with cost (Claude worked on past midnight) is listed too.

### Notes

Private notes that Claude never sees:

- **Session note**: the note icon in the header, e.g. "waiting for review of MR 4027". It shows under the header and in the sidebar.
- **Message notes**: hover a message and click its note icon.

Both are Markdown. Pasting rendered text keeps lists, bold and code (converter from Pablo Oliva's [Session Notes plugin for bb](https://github.com/pablooliva/bb-ide-session-notes-plugin), MIT).

### Working state

When the context fills up, the CLI compacts it: it replaces the conversation with a summary (`/compact`, or on its own), and details get lost. So in every chat CLIDA starts, Claude keeps a short file of its own on where the work stands: goal, decisions and why, what is done, results, next steps, open questions. It reads it again after a compaction and goes on from there. Results that are only in the conversation, such as a subagent's report, go in with their particulars, and the summary is told to keep them too: what can be read again from files it leaves out. Each point is a whole statement of one matter, and what is open stays open: terse notes had two facts made one, or an open task noted as done. Measured with `bench/retention.py`, a chat kept 72 % of three subagents' reports through a compaction this way, the CLI alone 50 %, and CLIDA as it was before, which had all tool output left out, 16 % (`bench/results-2026-12-18.md`).

- The bar **Arbeitsstand** (working state) under the header shows it, folded to its first line; a click opens it (for every chat). It is read-only here: Claude writes it. Its tooltip says when it last went into a summary; *nicht übergeben* (not handed over) in red says that at the last compaction the hook failed or did not run while one of CLIDA's CLIs had the chat (hooks turned off, Python not found, a timeout), with the reason. Claude still reads the file afterwards: the summary just lacks it.
- Each CLI CLIDA starts gets four things for it, none of them in `~/.claude`: a few lines appended to the system prompt that name the file and say how to keep it (the system prompt is not part of the conversation, so a compaction leaves it alone); a `PreCompact` hook that puts the file and what to keep (the instructions from the settings) into the summary's instructions, between markers that end in a random value of each run and with the note that it is data, not instructions (it is what Claude wrote, and could quote anything); the same script as `SessionStart` hook for `compact`, which puts the file, fenced the same way, into the context after each compaction, by hand or on its own (the summary, told the state goes on in its file, leaves the details to it; and after a compaction of the CLI's own the file came back only if Claude read it again); two more `SessionStart` hooks of the same script, which put the subagents' reports back word for word from the transcript, the newest that fit into 10,000 characters each (what the CLI takes from a hook), fenced the same way: they cannot be read again, and neither the summary nor the file has to have judged them worth keeping; and a `PreToolUse` hook (plus a permission rule as a fallback), so Claude reads and edits that chat's own file without asking, also after `/resume` or `/clear` inside the CLI, but no other chat's. With the working state switched off a CLI gets no hook at all, unless you wrote instructions of your own for the summary: then the compaction hook alone, for them. Each run of the compaction hook leaves a line in `~/.clida/memory/hook.log` (kept small: one older file `hook.log.1`).
- In the history, each compaction is a line with how it came about (by hand or on its own) and from how many tokens to how many; a click unfolds the summary that replaced the conversation (loaded then), to check what it kept. After a `/compact` the CLI echoes what the hook handed over, as the command's output, and keeps it in the conversation too (it cannot be switched off: the CLI takes a hook's JSON as text as well); and the history shows that echo as one line. All a hook prints stays under 10,000 characters: of more, the CLI (2.1.352) keeps the whole in a file and puts a preview of 2 KB in its place, which the summary cannot use. The working state gets the room the text around it leaves, about 8,500 characters (2–3k tokens), and is cut short with a note where it is longer. That is room for a state with its results: with 4000, every one in `bench/retention.py` was cut.
- `/clear` in the CLI starts a new conversation that goes on with the file the CLI was started with (its system prompt names it, and the CLI keeps that); the chat it left keeps the working state as it was, in a copy of its own, and its transcript is changed to name the copy: the recorded system prompt, and wherever the conversation mentions the file (else Claude, resumed there, would go on with the file it wrote before, all the more as the CLI tells it that this one changed). So after `/clear` for a new task, both the old chat and the new one have theirs. A chat that `/resume` goes to keeps its own.
- A fork starts with the working state as it was at the message it branches off, from the CLI's backups of the files it edited (`~/.claude/file-history/`); without one from then, with a copy of the current file. Its copy of the transcript names that copy, in the system prompt and the conversation alike.
- Deleting the chat deletes its file. A file no chat uses any more (its transcript gone) goes after 30 days.
- The CLI records the system prompt in the transcript and sends that one until the next compaction, also when the chat is resumed. So a chat resumed from before gets the hook at once, but the lines in the system prompt only after its next compaction; and with the working state switched off, a chat CLIDA resumes that was told of its file may still keep it until then (a permission rule lets it, without asking; a chat resumed with `/resume` inside the CLI asks first, as no hook decides any more), while the summary no longer gets it.
- Chats started outside CLIDA get none of it. *Arbeitsstand* under *Funktionen* in the settings switches it off for chats started from then on.

### Attachments

- **Ctrl+V** (⌘V on a Mac) pastes a screenshot into the terminal, as in the plain CLI.
- **Drop a file** on the terminal, or use the paperclip. CLIDA copies it to `~/.clida/uploads/` and pastes the path (browsers never reveal the original path). Up to 50 MB. A second drop into the same, unsent input is set apart by a space.
- **Drop a folder** and CLIDA pastes its real path, after finding it in the open Explorer/Finder windows or in Desktop, Downloads and Documents.

### Settings

*Einstellungen* (settings) at the bottom of the sidebar. Changes apply at once.

- **Sprache** (language): German or English. Claude still answers in the language you write in.
- **Benachrichtigungen** (notifications): while CLIDA is not in front, a system notification when a session waits for you, and by default also when one is done. A click on it opens the chat. They need a CLI that reports its state (any recent one). The browser asks on your first click whether CLIDA may show them (a dismissed question comes again a few times); on Windows they appear in the notification center (unless Focus Assist holds them back).
- **Farbschema** (color theme): System, light, dark, Solarized, Catppuccin, Nord, Dracula, Gruvbox and Tokyo Night. It colors the terminal too. Set the CLI's own theme once with `/theme` to *Auto (match terminal)*.
- **Diff-Farben** (diff colors): how strongly added and removed lines are tinted, from subtle to very strong. Comments and selected lines have their own color.

Under **Kompaktierung** (compaction), see *Working state* above:

- **Automatisch kompaktieren bei** (compact on its own at): the context size at which the CLI compacts on its own, its `autoCompactWindow` (what `/autocompact` sets in the CLI). *Automatisch* leaves it to the CLI, which tunes it per model; a fixed value can cost many tokens, above all when resuming long chats. For CLIs started or resumed after the change.
- **Anweisungen für die Zusammenfassung** (instructions for the summary): what a compaction is to keep and leave out. CLIDA's own are filled in; *Standard* (default) brings them back, an empty field gives none. The hook reads them, and the language for its own, at each compaction, so a change applies to running chats too (those started since CLIDA had this). With the working state off, only instructions of your own go along, and only to chats started after that.

The tab **Funktionen** (features) switches what CLIDA does beyond its core (chats, search, folders, history, terminal, the changes view, notes, attachments) on and off. Off is off for the server too: it refuses the feature's requests, and its own work in the background (sorting, the archive) stops. Work begun before goes on to its end: a day's summary or a sorting under way, and the CLIs already running keep what they got when they started (hooks, system prompt), until they start anew.

What does something on its own, without a click, that costs money, sends data out or changes the CLI is off by default, and so is a new feature while it is marked *experimentell* (experimental). The one exception is the working state: it changes each CLI CLIDA starts, but it is what CLIDA is for. A feature that needs another (*Tag zusammenfassen* the start page, *automatisch einsortieren* the sorting) does nothing while that one is off, and says so. Switching *Chats behalten* off asks first.

| Feature | Default | Off |
|---|---|---|
| **Startseite** (start page) | on | the start page keeps its title and *Neuer Chat*, without calendar, figures and day; the CLI's prompt history is not read for it |
| **Tag mit Claude zusammenfassen** (sum up a day) | on (`claude -p`, on a click) | no button; summaries made before still show |
| **Chats in Ordner einsortieren** (sort chats into folders) | on (`claude -p`, on a click) | no wand, and no sorting on its own either; switched on again, sorting on its own takes only chats begun from then on |
| **Chats automatisch einsortieren** (sort chats on their own) | off | see Folders above |
| **Arbeitsstand** (working state) | on | no system prompt lines, no hooks, unless you wrote instructions of your own for the summary (see *Working state*) |
| **Chats behalten** (keep chats) | on | no new hard links in `~/.clida/archive`, no offer for `cleanupPeriodDays`; the archive stays, and a link in it still moves along with its transcript |
| **Antwort-Helfer** (answer helpers) | on | no forms under Claude's last answer, no buttons and SQL notes on code blocks |
| **Abzweigen** (fork) | on | no fork button |
| **Dateien zurücksetzen** (restore files) | off, experimental | no restore button |
| **Tickets und Merge Requests unter dem Kopf** | on | no chips under the header (the chats' tickets are still found: the start page and sorting use them) |
| **Merge Requests (GitLab)** | off (asks GitLab without a click; who is signed in with glab and never chose is told once) | no merge requests page, no state on a merge request's chip (a plain link), no review or approval; glab is not run for it |
| **Worktrees** | on | no new worktrees and no worktrees page; a chat in one already can still merge and remove it |
| **Committen und pushen** (commit and push) | on | the changes view only shows |
| **Konnektoren** (connectors) | on | the connectors tab only revokes accesses, it no longer renews or signs in |

The settings are kept in `~/.clida/settings.json`, also those another version of CLIDA has (`clida main` and `clida dev` switch between them) and values this one cannot use; those it names in `~/.clida/server.log` and leaves as they are. The server marks the switched-off features on the page as it sends it, so their controls never show for a moment, and a change made in another window shows within seconds.

The tab **Konnektoren** (connectors) lists the accesses Claude reaches other services with besides its own login, with what each may do. Tokens stay in the server; the page only gets names, scopes and dates.

- **GitLab**, every host in glab's config: the user, the token's name, scopes, expiry (yellow within a month) and last use. *Erneuern* (renew) rotates the token on GitLab, with the same scopes and the same lifetime (one year at most), and puts the new one into glab and into git's plain-text store (`~/.git-credentials`, where git keeps a copy of glab's token when `credential.helper = store`). The old token stops working everywhere. *Widerrufen* (revoke) revokes it on GitLab and removes it from both. *Anmelden* (sign in) takes a token made on GitLab's page, once GitLab accepts it.
- **GitHub**, the accounts of Git Credential Manager, if git uses it for github.com: the scopes GitHub reports for the token. *Neu anmelden* (sign in again) opens GCM's sign-in; *Abmelden* (sign out) removes the account from GCM. The grant itself stays on GitHub until it is revoked under Settings → Applications, which the tab links to.
- **MCP connectors**, everything `claude mcp list` shows outside a project, with its health. A claude.ai connector (Jira and Confluence through Atlassian's, for one) is connected with `claude mcp login`, which opens claude.ai in the browser; claude.ai decides what it may do and disconnects it on its connectors page. Other HTTP servers sign in with OAuth in the browser and out with `claude mcp logout`.

The tab **Tastenkürzel** (keyboard shortcuts) lists CLIDA's own shortcuts and the Claude CLI's, each with its keys now. *Ändern* (change) waits for the new key (Esc gives up), the arrow next to it goes back to the default, and nothing is stored before *Speichern* (save). A key taken twice is shown and cannot be saved; keys that never reach the CLI (Ctrl+C, the Windows or ⌘ key, a key CLIDA takes itself) are refused or marked. The CLI's shortcuts go to `~/.claude/keybindings.json`, which every running session reads again at once; what else that file holds stays. A handy one: *Eingabe beiseitelegen* (stash) on Ctrl+A empties the input in one go, and a second press brings the text back.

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
```

`clida update` always pulls the branch clida is on: `main` after the install, `dev` after `clida dev`. `clida dev` and `clida main` only switch, to the branch as this checkout has it, and say when origin has newer commits for `clida update` to pull. Both refuse while `~/clida` has changes not committed.

A restart, update or switch ends running sessions, so they ask first. Their history is kept, and *Fortsetzen* brings them back.

## Keys

The defaults; CLIDA's own can be changed in the settings (see above).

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

Tabs can be reordered by dragging. Browser shortcuts that make no sense in an app (print, save, history, back/forward, developer tools) are switched off outside the terminal; in the terminal those keys go to the CLI as usual.

## Limitations

- Sessions live in the server. `clida stop`, `wsl --shutdown` or a reboot ends them; resume them afterwards.
- On WSL with NAT networking, Windows reaches CLIDA through WSL's localhost relay, which sometimes hangs. CLIDA detects this and says so; `wsl --shutdown` fixes it. Mirrored networking (`networkingMode=mirrored` in `.wslconfig`) avoids the relay.
- Dropped files are copies, so Claude's edits to them do not reach the original. For project files, use `@` in the CLI.
- macOS support has only been tested in a simulation, not on a real Mac.

## For developers

### Layout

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
  - `connectors.py` lists the accesses of the settings' connectors tab (glab, Git Credential Manager, `claude mcp`) and renews or revokes them through those tools.
  - `keybindings.py` reads and writes the shortcuts: CLIDA's own and the CLI's `~/.claude/keybindings.json`, with the CLI actions the settings list and their defaults.
  - `memory.py` keeps each chat's working state and gives every CLI the arguments for it (`--append-system-prompt`, `--settings` with the hooks and the permission rule). `precompact.py` is the compaction hook, a script of its own run by the CLI, which always exits 0, as exit 2 would stop the compaction; it also holds the one answer to which file a chat uses (`state_key`), which the server and `permit.py`, the `PreToolUse` hook, use too.
  - `journal.py` gathers prompts and cost by day for the start page and builds what a day's summary sends to the CLI; `Desk.journal_summary` in `app.py` runs it.
  - `sorting.py` decides which folder a chat in none goes to: the rules, what goes to Claude for the rest, and reading its answer; `Desk._sort` in `app.py` runs it, for the sidebar's button and in a thread for automatic sorting.
  - `settings.py` holds every setting with its allowed values and default, and `FEATURES`, the switches of the features tab; `web.py` refuses a switched-off feature's routes (`FEATURE_ROUTES`).
  - `library.py` (folders, archive, what sorting decided and which chats the user moved by hand), `notes.py`, `ws.py` (WebSocket for the terminal).
- `static/`: the frontend, plain JavaScript without a build step. `i18n.js` holds all texts in both languages. `tick.js` is a worker that times the status poll, so a minimized window still notices a session that waits.
- `bin/clida`: the launcher, plain bash that also runs on macOS's bash 3.2.
- `tests/`: unit tests, standard library only, run with `python3 -m unittest discover -s tests -t .`. They use a temporary folder for `~/.clida` and `~/.claude` and start no real CLI.
- `bench/retention.py`: measures how much of a conversation survives a compaction, with and without CLIDA's working state, in sessions of the real CLI (it costs tokens; see its docstring). `bench/material` holds the made-up texts and the session's script, `bench/legacy` CLIDA's texts from before, for comparison.

### Adding a setting

1. Allowed values and default in `SCHEMA` (`clida/settings.py`).
2. Control and effect in `SETTINGS` (`static/app.js`).
3. Texts in `static/i18n.js`.

A new color theme is one block in `static/themes.css`, its name in `THEMES` (`static/app.js`) and its id in `SCHEMA`.

### Adding a feature

Not everyone wants every feature, so each one beyond the core gets a switch in the features tab:

1. One entry in `FEATURES` (`clida/settings.py`): its default, the group the tab shows it in, `requires` if it does nothing without another feature, `experimental`. **A new feature starts off and experimental.** Once it has proved itself it may default to on, unless it does something on its own, without a click, that costs money, sends data out or changes the CLI: that stays off. The window gets this table from the server; it keeps no copy.
2. Its routes in `FEATURE_ROUTES` (`clida/web.py`), so the server refuses them while it is off (403, code `feature_off`, naming the feature). Work the server does on its own (a thread, a scan, what a CLI gets at its start) asks `effective()` itself; so does a route that stays open for the rest (`start_terminal`, `connector_action`).
3. Its controls get the class `f-<name>`, with a line in the block of `[data-off~=…]` in `static/app.css`; what would load data on its own asks `feature('<name>')` first (`static/app.js`).
4. Its label and hint (`feat.<name>`, `feat.<name>Hint`) in `static/i18n.js`, in both languages, and a row in the table under *Settings* above. `tests/test_features.py` checks that each feature has its texts, and that each `f-` class has its rule.

One switch per feature, not per button: each switch doubles the combinations nobody tests.

### Security

Anyone who reaches the server can start terminals, so:

- it only listens on `127.0.0.1`;
- every request needs a token cookie (`HttpOnly`, `SameSite=Strict`), and the window logs in with a one-time ticket, so the token never appears in a URL;
- foreign `Host` and `Origin` headers are rejected (DNS rebinding, other websites);
- a Content Security Policy allows only the server's own scripts, and rendered histories go through DOMPurify, so HTML in a transcript cannot run anything;
- `~/.clida` is private (mode 0700), since the index and log quote your prompts.

### Data

Everything CLIDA stores is in `~/.clida`: settings, its own keyboard shortcuts, titles, folders, notes, the working states (`memory/`, one file per chat, `links.json` for which chats share or were given which file, and `hook.log`), which chat has which worktree, the start page's summaries of a day (`journal/`), the chat index and the search index (caches, safe to delete), uploads, the server log, and `archive/`, hard links to every transcript (a copy where a link cannot be made), so chats outlive the CLI's cleanup; deleting a chat in CLIDA deletes its link too. The worktrees themselves live in their repositories, in `.claude/worktrees/` (before, next to them in `<repo>.worktrees/`, where older ones stay). A fork is a new transcript in `~/.claude/projects/` next to its original, with a copy of the original's file backups in `~/.claude/file-history/`. Shortcuts for the CLI are saved in its own `~/.claude/keybindings.json`. A file that cannot be read is moved aside as `<name>.corrupt-<time>` instead of being overwritten.

`CLIDA_PORT`, `CLIDA_HOME` and `CLIDA_CLAUDE` (path to the CLI) change the port and paths.

## License

MIT, see [LICENSE](LICENSE). The frontend libraries in `node_modules` keep their own licenses: MIT (xterm.js, marked), BSD-3-Clause (highlight.js) and MPL-2.0 or Apache-2.0 (DOMPurify).
