# Features

[← README](../README.md) · **Features** · [Working state](working-state.md) · [Settings](settings.md) · [For developers](development.md)

Every feature of CLIDA in detail. The interface is in German (default) or English. Labels are quoted in German with the English meaning.

- [Chats](#chats)
- [Each chat](#each-chat)
- [The bar under the header](#the-bar-under-the-header)
- [Answering Claude](#answering-claude)
- [Back to a message](#back-to-a-message)
- [Changes](#changes)
- [Worktrees](#worktrees)
- [Merge requests](#merge-requests)
- [Worktrees page](#worktrees-page)
- [Start page](#start-page)
- [Notes](#notes)
- [Attachments](#attachments)
- [Voice input](voice.md) (a page of its own)

The [working state](working-state.md) and the [settings](settings.md) have pages of their own.

## Chats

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

## Each chat

The switch in the header has three views:

- **Verlauf** (history): the conversation rendered as Markdown, with syntax-highlighted, copyable code. The slider sets the text width.
- **Terminal**: the real `claude` CLI. Everything works as usual: permission prompts, slash commands, plan mode.
- **Änderungen** (changes): see [Changes](#changes) below.

**Fortsetzen** (resume) restarts a finished chat with `claude --resume`. **Beenden** (stop) ends a running one. Closing a tab does neither.

## The bar under the header

Every chat has a bar under its header:

- **Where it works**: the branch (or the commit of a detached HEAD), whether that is a linked worktree, ↑ commits ahead of and ↓ behind its upstream, and files not committed yet. By the CLI's own report of its folder, so also after `EnterWorktree`. A chat in a worktree CLIDA made shows this in the worktree bar instead.
- **What it is about**: chips for the Jira tickets, merge requests and Sentry issues the chat names, most named first, the ones in its title before all others. A word like `WAWI-1234` counts as a ticket when a Jira link in any chat has that prefix, so `UTF-8` does not; only a link to a host with a dot in its name, and not one reserved for examples (`example.com`, `*.test`, `*.example`, `*.invalid`, `*.localhost`), counts, so a made-up one in test data teaches nothing. A merge request's chip shows where it stands on GitLab (through glab): ✓ approved, ✓✓ merged, ● pipeline passed, ✗ failed, ⚠ conflict, ↓ commits behind its target; hover for the details. A merge request on a GitLab glab is not signed in to stays a plain link: CLIDA asks no other host. A click opens the chip in the browser; right-click a ticket to make it the chat's title.

## Answering Claude

![Review findings under Claude's answer, as a list to tick, post or apply](screenshots/review.png)

Under Claude's last answer, when nothing was said after it, a form answers what it asks:

- **Choices**: options a), b), c) under a question (`K8`, `D15`, `3.`), also in the question itself ("How do you decide G4: a), b) or c)?"), become buttons, each with a field for a note. *Antworten* (answer) sends `K8: b) – note`.
- **Open questions**: a numbered list of questions gets a field per question.
- **Yes / No** to the question an answer ends with.
- **Review findings**: the locations under *Blocking*, *Required* and *Suggestions* become a list to tick; *Ausgewählte posten* (post picked) or *Ausgewählte umsetzen* (apply picked) sends just those.

Code blocks in answers get more buttons. A block of text (a ticket text, a reply to a colleague) can be rewritten by Claude: *Kürzer* (shorter), *EN*, *DE*, or *STE* (ASD-STE100). An SQL block warns of placeholders still to fill in (`<kundennr>`, `:id`, `?`, `XXX`), also when you copy it, and *Ergebnis einfügen* (paste result) sends the rows you ran it to, naming the query and its columns.

Whatever these send goes into the chat's session; a chat that is not running is resumed first, and the history stays in view.

## Back to a message

Hover a message in the history for two more buttons next to the note icon:

- **Abzweigen** (fork): a new chat with the conversation up to that point starts in the terminal. From an answer it ends with that answer; from one of your prompts it ends just before it, and the prompt is typed in again, unsent, for you to change. The chat you forked from stays as it is.
- **Dateien zurücksetzen** (restore files), on your prompts: what Claude changed with Edit or Write from that prompt on goes back to how it was before, from the CLI's own checkpoints (what `/rewind` uses). Files it created are deleted; changes made by shell commands stay. Only while no CLI works in the chat's folder; this uses an option of the CLI that is not documented, so a future CLI may need an update of CLIDA.

Together they are the CLI's `/rewind`, without losing the conversation as it was.

## Changes

A merge-request view of everything the chat changed:

![The changes view: files with their git state, the diff, a comment on four lines, and the commit box](screenshots/changes.png)

- **Files** on the left, as a tree or a list, grouped by git repository. Search with part of a path or a pattern like `*.vue` (press F to jump there).
- **Diffs** on the right, from before the chat to now, with line numbers. Commits made during the chat are listed on top.
- **Git state** per file: ✓ committed (with the commit), ● not committed, + staged, ± partly staged, ? untracked, ⊘ ignored. Files outside any repository, like Claude's memory, form their own group: they are never committed.
- **Comments**: click a line number, or drag over several lines, and write a question. *An Claude senden* (send to Claude) sends all comments to this chat's session as one message, with file, lines and code. If the chat is not running, CLIDA resumes it first.
- **Commit and push**: tick the files to commit in the list (the box at a repository ticks all of its files the search shows), write the message under the list, and press **Committen** (commit, also Ctrl+Enter) or **Committen und pushen** (commit and push). The ticked files go in as they are on disk, staged or not; other staged files stay staged and are left out. Files in several repositories get a commit in each, with the same message. Hooks run as usual, and if one fails, its message shows under the buttons and nothing is committed. The draft message survives a reload.
- **Push**: commits the remote does not have yet show as ↑n at the repository, and **Pushen** under the message pushes them. A push goes to the branch of the same name on the remote git would push to (the branch's `pushRemote`, `remote.pushDefault`, the remote it tracks, else `origin`), never by force, and never to an upstream with another name: a branch made from `origin/development` does not push into it. A branch without an upstream gets one with its first push. A push into the remote's default branch (what `origin/HEAD` points to, else `main` or `master`) asks first, also with *Committen und pushen*: a chat moved into its worktree later leaves its first changes in the repository, on that branch, and ticking files in both would push it. The server refuses such a push unless the window asked. CLIDA runs git without a terminal, so a remote that would ask for a login fails with git's message.

Files come from two sources: Claude's Edit and Write calls, and the git repositories the chat worked in (which also catches shell commands and commits). A worktree the chat made itself with `git worktree add` (or moved there with `git worktree move`) counts as one of them, also when the chat only changed files there with sed or a script; one it only looked into (`git -C … status`) does not, as it may be another chat's. Git cannot tell who changed a file, so other changes in the same repository during the chat show up too. Files over 512 KB and binary files get no diff.

## Worktrees

<img src="screenshots/new-chat-worktree.png" width="360" align="right" alt="The new-chat dialog with a worktree on a new branch">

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

<br clear="right">

## Merge requests

*Merge Requests* at the bottom of the sidebar lists every open merge request of the projects your checkouts belong to, and of the ones you review or write merge requests in, on every GitLab glab is signed in to (GraphQL, the queries at the same time). Opened again, it shows the list as last loaded at once and brings it up to date meanwhile. Views: *Noch ohne Review* (not reviewed yet, the default: no approval, no reviewer's review, no review thread, no drafts), *Alle offenen* (all open), *Mir zugewiesen* (assigned to you as reviewer) and *Meine* (your own), with each view's count; filter by author, and search title, !number and branch. The choice is kept.

Each merge request shows every reviewer's state (*genehmigt* approved, *Änderungen angefordert* changes requested, *kommentiert* commented, *prüft gerade* reviewing), open threads, pipeline, conflicts, whether it is behind its target, and for one you reviewed the pushes since then.

- **Genehmigen** (approve), **Freigabe zurückziehen** (revoke approval) and **Änderungen anfordern** (request changes) act on GitLab in your name, after a question. An approval holds the version the page shows: after a new push GitLab refuses it. A change request ends when you approve; GitLab 19.7 offers no other way to withdraw it.
- **Review starten** (start review) opens a new chat in your checkout of the project (in a folder named like "review", if you have one) and sends `/sherlock-holmes <url>` if that skill is installed, else `/code-review <url>`. **Neue Commits prüfen** (review new commits) asks the chat that reviewed it to look again.
- On your own: **Änderungen umsetzen** (work in changes) and **Aktualisieren / Konflikt lösen** (update / resolve conflict) go to the chat that names the merge request, or start one.

Each row links the chats that name the merge request.

## Worktrees page

*Worktrees* at the bottom of the sidebar lists every worktree of a repository your chats worked in, also the ones Claude made with `git worktree add`: branch, *gemergt* (merged into the remote's default branch), *gepusht* (a detached checkout whose commit a remote branch has, like a review's), files not committed, a session running in it, its last checkout or commit, the chats that used it, and its size on request. *Erledigte auswählen* (pick done ones) ticks the merged or pushed ones without changes, and *entfernen* (remove) deletes them; a branch goes too when all its commits are in the default branch. Uncommitted work, a detached HEAD with commits no branch has, and a running session are named in the question or refused. *Aktualisieren (git pull --ff-only)* brings the main checkout up to its upstream, only by fast-forward.

## Start page

![The start page: calendar, the month in figures, and the chats of a day with Claude's summary](screenshots/start-page.png)

What was done with Claude on which day, for the daily standup. The start page shows while no tab is: after the last one is closed, or with a click on *CLIDA* at the top of the sidebar (with the sidebar folded in, the house icon next to the tabs). It stays after a reload.

- **Calendar**: a month, each day shaded by the prompts typed that day (on a log scale, so one long day does not leave all others pale); hover a day for its prompts, chats and cost. A click picks the day; the arrows go to other months.
- **The month in figures**: days with chats, chats, prompts and cost (the CLI's own figure), the folders with the most prompts, the tickets the month's chats name, and the time of day of the prompts.
- **The day**: its chats in the order they began, each with the time of its first and last prompt that day, its folder, cost that day, tickets and merge requests, your session note, and the prompts themselves (folded). A click on a title opens the chat. *Letzter Arbeitstag* (last working day) jumps to the last day before today with chats, which the page also opens with; *Heute* (today) to today.
- **Liste kopieren** (copy list) copies the day's chats as bullet points: title, tickets, merge requests.
- **Mit Claude zusammenfassen** (sum up with Claude) sends, for each chat of the day, its title, folder, tickets, your prompts and Claude's last answer that day to the CLI (`claude -p` with Sonnet, no tools and no MCP servers, no transcript kept; never your notes), which makes a few general bullet points for the standup of them, in the language set. Only on that click; it costs a cent or two. The result is kept in `~/.clida/journal/<day>.json` and shows again next time, with a note when the day had more since; *Neu zusammenfassen* (sum up again) replaces it.

Prompts come from the CLI's prompt history (`~/.claude/history.jsonl`), which it never cleans up, so a day keeps its prompts after the CLI deleted the chat (pastes as placeholders, like *nur Prompts*). The CLI's own commands that change nothing of the work (`/clear`, `/compact`, `/model` …) do not count. A chat only that history knows, in a temporary folder, is left out: scripts and tests run there. So is a chat deleted in CLIDA: the CLI's history keeps its prompts, CLIDA notes it in `~/.clida/deleted.json`. A chat without a prompt that day but with cost (Claude worked on past midnight) is listed too.

## Notes

Private notes that Claude never sees:

- **Session note**: the note icon in the header, e.g. "waiting for review of MR 4027". It shows under the header and in the sidebar.
- **Message notes**: hover a message and click its note icon.

Both are Markdown. Pasting rendered text keeps lists, bold and code (converter from Pablo Oliva's [Session Notes plugin for bb](https://github.com/pablooliva/bb-ide-session-notes-plugin), MIT).

## Attachments

- **Ctrl+V** (⌘V on a Mac) pastes a screenshot into the terminal, as in the plain CLI.
- **Drop a file** on the terminal, or use the paperclip. CLIDA copies it to `~/.clida/uploads/` and pastes the path (browsers never reveal the original path). Up to 50 MB. A second drop into the same, unsent input is set apart by a space.
- **Drop a folder** and CLIDA pastes its real path, after finding it in the open Explorer/Finder windows or in Desktop, Downloads and Documents.
