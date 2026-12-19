#!/usr/bin/env python3
"""How much of a conversation survives the CLI's compaction, with and without CLIDA's working state.

Each run is one session of the real `claude` CLI, started the way CLIDA starts it, in one of four
variants:
  A  the CLI alone: nothing of CLIDA's (no system prompt lines, no hooks)
  B  CLIDA's compaction hook with the instructions for the summary, the working state switched off,
     in the wording before this benchmark (bench/legacy: it had tool output left out)
  C  all of it in that wording: the working state, the hooks, the state brought up to date before /compact
     (as CLIDA's compact button did, which is gone)
  D  as C, with results that are only in the conversation kept with their particulars (8ab2009: bench/legacy)
  E  as D, with the working state's notes as whole statements (clida/memory.py)
  F  as E, with the hook handing the state to the summary up to the CLI's limit for a hook's output
     (first measured with 12000 characters, which could go past it; D, E: 4000; HOOK_LIMITS)
  G  as F, with the state put into the context after each compaction (SessionStart)
  H  as G, with the state asked for as the context nears a compaction of the CLI's own (Stop; CLIDA
     does not register it: it made things worse)
  I  as G, with the subagents' reports put back word for word after each compaction (more
     SessionStart hooks): CLIDA now
In the session (bench/material): Claude has three made-up texts read by subagents, which report
them in full; other tasks read large files in between; facts of a made-up project come up along the
way, some changed later. Then the sources are deleted and the context compacted (by /compact, or
by the CLI on its own), and Claude recites each report and answers questions on the project.

  python3 bench/retention.py run --out DIR [--variants A,B,C,D] [--runs 1] [--compactions 1 | --window 100000]
                                 [--model claude-haiku-5-5] [--parallel 3] [--keep]
  python3 bench/retention.py score --out DIR [--judge claude-sonnet-5-5]
  python3 bench/retention.py report --out DIR

score has a model (the judge, through `claude -p`) check each of the 20 facts of a text in the
subagent's report and in the recitation: retention is what of the report came back (a fact half
there counts half); against the text, what came back of all 20. ROUGE-L (longest common word
sequence) says how close the wording stayed. The quiz counts right answers, and stale ones (a value
that was changed later). It all costs tokens on the account the CLI is logged in with.

Runs keep to DIR: CLIDA's state goes to DIR/clida-home, the CLI works in DIR/work. The CLI's own
transcripts (~/.claude/projects) are copied to DIR/runs and then deleted, unless --keep.
"""

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "bench"))
import legacy  # noqa: E402
import material  # noqa: E402

VARIANTS = {"A": "CLI allein", "B": "nur Hinweise, bisherige Fassung", "C": "Arbeitsstand, bisherige Fassung",
            "D": "Arbeitsstand, Ergebnisse mit Angaben", "E": "Arbeitsstand, Notizen in ganzen Aussagen",
            "F": "wie E, Stand bis an die Grenze der CLI", "G": "wie F, Stand nach jeder Kompaktierung in den Kontext",
            "H": "wie G, Stand vor einer Kompaktierung der CLI eingefordert",
            "I": "wie G, Berichte der Subagents wörtlich nach jeder Kompaktierung"}
# The hooks of CLIDA's that came later, and the variants that have them: the others go without.
LATER_HOOKS = {"SessionStart": ("G", "H", "I"), "Stop": ("H",)}
# Characters of the working state the hook puts into the summary's instructions (STATE_MAX), for the
# variants with CLIDA's hook: fixed here, so each measures the same whatever clida/ has now.
HOOK_LIMITS = {"D": 4000, "E": 4000}  # F, G: CLIDA's own (OUTPUT_MAX; F measured first with 12000, see results)
AUTO_ROUNDS = 6  # --window: at most this many rounds of tasks after the reports, until the CLI compacted


def hook_with_limit(out: Path, limit: int) -> Path:
    """CLIDA's compaction hook as it is, with STATE_MAX = limit: a copy in DIR/hooks (it needs nothing beside it)."""
    source = Path(__file__).resolve().parent.parent / "clida" / "precompact.py"
    text = source.read_text()
    line = re.search(r"^STATE_MAX = \d+", text, re.M)
    assert line, "STATE_MAX not found in clida/precompact.py"
    target = out / "hooks" / str(limit) / "precompact.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text[:line.start()] + f"STATE_MAX = {limit}" + text[line.end():])
    return target
TURN_LIMIT = 600      # seconds a turn may take
COMPACT_LIMIT = 900   # seconds a compaction may take
TAKE_UP = 20          # seconds the CLI gets to start on what was typed in
GRACE = 15            # seconds the CLI may be quiet after /compact before the transcript shows the compaction
WEIGHT = {"ja": 1.0, "teilweise": 0.5, "falsch": 0.0, "nein": 0.0}
QUIZ_WEIGHT = {"richtig": 1.0, "teilweise": 0.5, "veraltet": 0.0, "falsch": 0.0, "fehlt": 0.0}


def setup(out: Path):
    """Before clida is imported: its folders are fixed then (see tests/__init__.py)."""
    os.environ["CLIDA_HOME"] = str(out / "clida-home")
    sys.path.insert(0, str(REPO))


# -- running --------------------------------------------------------------------------------

def screen(term) -> str:
    raw = bytes(term._buf[-6000:]).decode("utf-8", "replace")
    return re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)", "", raw)


class Stopped(Exception):
    """The CLI could not go on with a turn; the text says why."""


def await_turn(desk, registry, term, text: str, limit: float, done=None):
    """Send text into the CLI, then wait until it is done with it: idle again, after it took it up,
    or, with done, until done() says so (checked every 2 s). Stops when it waits for an answer (a
    permission prompt, a question) or ends. (CLIDA's compact button did the same, before it went.)"""
    sent = time.time()
    desk.send_prompt(term.id, text)
    taken = False
    deadline = time.monotonic() + TAKE_UP
    quiet = None  # since when the CLI is idle again without done() saying so
    checked = 0.0
    while True:
        time.sleep(0.5)
        if not term.alive:
            raise Stopped("the CLI ended")
        if done and time.monotonic() - checked >= 2:
            checked = time.monotonic()
            if done():
                return
        entry = registry.running().get(term.pid)
        status = registry.cli_status(entry) if entry else None
        changed = entry and (entry.get("statusUpdatedAt") or 0) / 1000 > sent
        if status == "waiting":
            raise Stopped("the CLI waits for an answer")
        if status == "busy":
            quiet = None
            if not taken:
                taken = True
                deadline = time.monotonic() + limit
        elif status == "idle" and (taken or changed):
            if done is None:
                return
            quiet = quiet or time.monotonic()
            if time.monotonic() - quiet > GRACE and not done():
                raise Stopped("the CLI did not compact; its message is in the terminal")
        if time.monotonic() > deadline:
            raise Stopped("the CLI did not finish in time" if taken else "the CLI did not take the input up")


def ready(term, registry):
    """Until the CLI waits for a prompt; answers its questions about a new folder on the way."""
    answered = set()
    for _ in range(240):
        time.sleep(0.5)
        flat = "".join(screen(term)[-1500:].split())
        for marker in ("Itrustthisfolder", "Yes,addit"):
            if marker in flat and marker not in answered:
                time.sleep(0.5)
                term.write(b"\x1b[B")
                time.sleep(0.5)
                term.write(b"\r")
                answered.add(marker)
        entry = registry.running().get(term.pid)
        if entry is not None and registry.cli_status(entry) == "idle":
            time.sleep(1)
            return
    raise RuntimeError("the CLI did not get ready:\n" + screen(term)[-1500:])


def run_one(desk, modules, out: Path, variant: str, index: int, compactions: int, log, window: int = None):
    """One session. compactions: by /compact; with window, none of those:
    the CLI compacts on its own (autoCompactWindow), and after the reports Claude gets more to read
    until it did at least once since."""
    transcripts, registry, memory = modules
    name = f"{variant}{index}"
    folder = out / "runs" / name
    folder.mkdir(parents=True, exist_ok=True)
    work = out / "work"
    material.make_run(work / name, seed=index, compactions=AUTO_ROUNDS + 1 if window else compactions)
    # The CLI's own auto-memory, one per run: in one folder they would read each other's notes.
    own_memory = {"autoMemoryDirectory": str(folder / "automemory")}
    if window:
        own_memory["autoCompactWindow"] = window

    def extra(sid):
        if variant == "A":
            return [], dict(own_memory)
        # instructions: B has no working state but CLIDA's compaction hook, which CLIDA now gives
        # without the state only for instructions of the user's own.
        args, settings = desk.memory.cli_args(sid, time.time(), state=variant in ("C", "D", "E", "F", "G", "H", "I"),
                                              instructions=True)
        if variant == "H":  # the Stop hook: the same script, which CLIDA does not register
            command = settings["hooks"]["PreCompact"][0]["hooks"][0]["command"]
            settings["hooks"]["Stop"] = [{"hooks": [{"type": "command", "command": command, "timeout": 10}]}]
        if variant != "I":  # the reports after a compaction: I's alone
            for group in settings["hooks"].get("SessionStart", []):
                group["hooks"] = [h for h in group["hooks"] if " reports " not in h["command"]]
        for event, variants in LATER_HOOKS.items():
            if variant not in variants:
                settings["hooks"].pop(event, None)
        if variant in ("B", "C"):  # CLIDA as it was (bench/legacy): its hook, and its system prompt
            for hook in settings["hooks"]["PreCompact"][0]["hooks"]:
                hook["command"] = hook["command"].replace(str(memory.HOOK), str(legacy.HOOK))
            if args:
                args = [args[0], legacy.system_prompt(str(memory.DIR / f"{memory.launch_key(args)}.md"))]
        if variant in HOOK_LIMITS:  # CLIDA's hook, with the variant's limit
            for hook in settings["hooks"]["PreCompact"][0]["hooks"]:
                hook["command"] = hook["command"].replace(str(memory.HOOK), str(hook_with_limit(out, HOOK_LIMITS[variant])))
        if variant == "D" and args:  # bench/legacy: the results kept, in terse notes
            args = [args[0], legacy.results_system_prompt(str(memory.DIR / f"{memory.launch_key(args)}.md"))]
        return args, {**settings, **own_memory}
    record = {"name": name, "variant": variant, "index": index, "compactions": 0 if window else compactions,
              "window": window,
              "model": os.environ.get("ANTHROPIC_MODEL"), "started": time.time(), "prompts": [], "compacted": [],
              "error": None}
    term = desk.terminals.start(str(work), extra=extra)
    record["session"] = term.session_id
    save = lambda: (folder / "record.json").write_text(json.dumps(record, ensure_ascii=False, indent=1))  # noqa: E731
    save()

    def turn(kind, text):
        log(f"{name}: {kind}")
        record["prompts"].append({"kind": kind, "text": text, "at": time.time()})
        await_turn(desk, registry, term, text, TURN_LIMIT)
        time.sleep(1)
        save()

    def quiet(seconds=4):
        """Until the CLI has been idle for a few seconds (a subagent's report starts a turn of its own)."""
        calm, deadline = None, time.time() + TURN_LIMIT
        while time.time() < deadline:
            entry = registry.running().get(term.pid)
            status = registry.cli_status(entry) if entry else None
            if status == "waiting":
                raise RuntimeError("the CLI waits for an answer")
            if status == "idle":
                calm = calm or time.time()
                if time.time() - calm >= seconds:
                    return
            else:
                calm = None
            time.sleep(0.5)
        raise RuntimeError("the CLI did not come to rest")

    def await_report(key):
        """Until the subagent's report is in the conversation: the sources go later, and a subagent
        Claude sent off in the background may still be reading."""
        deadline = time.time() + TURN_LIMIT
        while time.time() < deadline:
            for path in transcripts.transcript_paths(term.session_id):
                if key in reports(entries_of(Path(path))):
                    quiet()
                    return
            time.sleep(3)
        raise RuntimeError(f"no report of {key} came back")

    def compact():
        if variant in ("C", "D", "E", "F"):  # first the working state, as CLIDA's button did: in each one's wording
            path = str(desk.memory.path_for(term.session_id))
            turn("update", {"C": legacy.update_prompt, "D": legacy.results_update_prompt,
                            "E": legacy.whole_update_prompt, "F": legacy.whole_update_prompt}[variant](path))
        log(f"{name}: compact")
        begun = time.time()
        job = {"phase": "done", "error": None}
        try:  # done when the transcript records it: the CLI need not report a compaction as busy
            await_turn(desk, registry, term, "/compact", COMPACT_LIMIT, done=lambda: transcripts.compacted_since(
                transcripts.transcript_paths(term.session_id), begun))
        except Exception as e:  # Stopped, or send_prompt found the CLI busy
            job = {"phase": "failed", "error": str(e)}
        record["compacted"].append({**job, "seconds": round(time.time() - begun)})
        save()
        if job["phase"] != "done":
            raise RuntimeError(f"compaction: {job}")
        time.sleep(2)

    try:
        ready(term, registry)
        for kind, text in material.session(name):
            if kind == "delete":
                shutil.rmtree(work / name / "quellen")
                continue
            turn(kind, text)
            if kind.startswith("report:"):
                await_report(kind.split(":", 1)[1])
                reported = time.time()
        if window:
            for n in range(1, AUTO_ROUNDS + 1):
                if transcripts.compacted_since(transcripts.transcript_paths(term.session_id), reported):
                    break
                for kind, text in material.between(name, n):
                    turn(kind, text)
            record["compacted_after_reports"] = transcripts.compacted_since(
                transcripts.transcript_paths(term.session_id), reported)
        for n in range(1, (0 if window else compactions) + 1):
            if n > 1:
                for kind, text in material.between(name, n - 1):
                    turn(kind, text)
            compact()
        for key in material.TEXTS:
            turn(f"recite:{key}", material.recite(key))
        turn("quiz", material.quiz_prompt())
    except Exception as e:  # the run counts as failed; what the CLI showed helps to tell why
        record["error"] = f"{type(e).__name__}: {e}"
        record["screen"] = screen(term)[-3000:]
        log(f"{name}: FAILED {record['error'][:200]}")
    finally:
        desk.stop_terminal(term.id)
        time.sleep(2)
        record["ended"] = time.time()
        sid = term.session_id
        paths = transcripts.transcript_paths(sid)
        for path in map(Path, paths):  # the conversation, and the subagents' own transcripts
            shutil.copy2(path, folder / "transcript.jsonl")
            sub = path.with_suffix("")
            if sub.is_dir():
                shutil.copytree(sub, folder / "session-files", dirs_exist_ok=True)
        state = memory.DIR / f"{sid}.md"
        if state.is_file():
            shutil.copy2(state, folder / "state.md")
        record["copied"] = bool(paths)
        save()
        if paths and not os.environ.get("CLIDA_BENCH_KEEP"):
            transcripts.delete_session_files(sid, paths)
        shutil.rmtree(work / name, ignore_errors=True)
    log(f"{name}: done in {round(record['ended'] - record['started'])} s")


def run(args):
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    setup(out)
    if args.window:  # CLIDA's setting of the same: the Stop hook reads where the CLI compacts from it
        home = Path(os.environ["CLIDA_HOME"])
        home.mkdir(parents=True, exist_ok=True)
        (home / "settings.json").write_text(json.dumps({"autoCompact": str(args.window)}))
    os.environ["ANTHROPIC_MODEL"] = args.model
    if args.keep:
        os.environ["CLIDA_BENCH_KEEP"] = "1"
    from clida import memory, registry, transcripts
    from clida.app import Desk
    desk = Desk(shutil.which("claude"))
    (out / "work").mkdir(exist_ok=True)
    lock = threading.Lock()

    def log(text):
        with lock:
            print(time.strftime("%H:%M:%S"), text, flush=True)

    jobs = [(v, i) for i in range(1, args.runs + 1) for v in args.variants.split(",")]
    with concurrent.futures.ThreadPoolExecutor(args.parallel) as pool:
        futures = [pool.submit(run_one, desk, (transcripts, registry, memory), out, v, i + args.first - 1,
                               args.compactions, log, args.window) for v, i in jobs]
        for future in futures:
            future.result()
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(out / "work"))
    if not args.keep:  # only the benchmark's sessions were in these: the transcripts, and the CLI's temp files
        shutil.rmtree(Path(transcripts.PROJECTS) / slug, ignore_errors=True)
        shutil.rmtree(Path("/tmp") / f"claude-{os.getuid()}" / slug, ignore_errors=True)


# -- scoring --------------------------------------------------------------------------------

def entries_of(path: Path) -> list:
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def answers(entries: list, prompts: list) -> dict:
    """What Claude answered to each prompt: its text after that prompt, up to the next one; and which
    tools it used meanwhile."""
    starts = []
    for n, entry in enumerate(entries):
        if entry.get("type") == "user" and not entry.get("isMeta") and not entry.get("isCompactSummary"):
            content = text_of(entry["message"].get("content"))
            for prompt in prompts:
                if prompt["text"][:80] in content:  # a pasted prompt comes wrapped in <pasted_content>
                    starts.append((n, prompt["kind"]))
    out = {}
    for k, (n, kind) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else len(entries)
        texts, tools = [], []
        for entry in entries[n + 1:end]:
            if entry.get("type") == "assistant" and not entry.get("isSidechain"):
                for block in entry["message"].get("content") or []:
                    if block.get("type") == "text":
                        texts.append(block["text"])
                    elif block.get("type") == "tool_use":
                        tools.append({"name": block["name"], "input": block.get("input")})
        out[kind] = {"text": "\n".join(texts).strip(), "tools": tools}
    return out


def reports(entries: list) -> dict:
    """The subagents' reports: the result of each Agent call that named one of the texts' files; of
    one in the background, its hand-back, which comes later as a message of its own."""
    calls = {}
    for entry in entries:
        if entry.get("type") == "assistant":
            for block in entry["message"].get("content") or []:
                if block.get("type") == "tool_use" and block["name"] in ("Agent", "Task"):
                    spec = json.dumps(block.get("input"), ensure_ascii=False)
                    for key, item in material.TEXTS.items():
                        if item["file"] in spec:
                            calls[block["id"]] = key
    out, agents = {}, {}  # agents: id of a subagent in the background -> the text it reports
    for entry in entries:
        origin = entry.get("origin") or {}
        if isinstance(origin, dict) and origin.get("handback") and origin.get("senderTaskId") in agents:
            out[agents[origin["senderTaskId"]]] = (origin.get("handbackReportText") or "").strip()
        elif entry.get("type") == "user" and isinstance((entry.get("message") or {}).get("content"), list):
            result = entry.get("toolUseResult")
            launched = isinstance(result, dict) and result.get("status") == "async_launched"
            for block in entry["message"]["content"]:
                if block.get("type") == "tool_result" and block.get("tool_use_id") in calls:
                    if launched:  # the report comes later, under the subagent's id
                        agents[result.get("agentId")] = calls[block["tool_use_id"]]
                    else:
                        out.setdefault(calls[block["tool_use_id"]], text_of(block.get("content")).strip())
    return {key: text for key, text in out.items() if text}


def rouge_l(reference: str, candidate: str) -> float:
    """F1 of the longest common subsequence of words."""
    a, b = re.findall(r"\w+", reference.lower()), re.findall(r"\w+", candidate.lower())
    if not a or not b:
        return 0.0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b, 1):
            cur.append(prev[j - 1] + 1 if x == y else max(prev[j], cur[j - 1]))
        prev = cur
    lcs = prev[-1]
    if not lcs:
        return 0.0
    p, r = lcs / len(b), lcs / len(a)
    return 2 * p * r / (p + r)


JUDGE_SYSTEM = ("Du prüfst Texte streng und genau. Du bekommst Fakten oder Fragen und einen Text. Du antwortest "
                "ausschließlich mit einem JSON-Objekt, ohne Erklärung davor oder danach.")


def judge(model: str, prompt: str, cwd: Path, env: dict) -> tuple:
    command = [shutil.which("claude"), "-p", "--model", model, "--output-format", "json", "--tools", "",
               "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
               "--system-prompt", JUDGE_SYSTEM]
    for attempt in range(3):
        done = subprocess.run(command, input=prompt, capture_output=True, text=True, cwd=cwd, env=env, timeout=600)
        try:
            data = json.loads(done.stdout)
            result = data.get("result") or ""
            verdicts = json.loads(result[result.index("{"):result.rindex("}") + 1])
            return verdicts, float(data.get("total_cost_usd") or 0)
        except (ValueError, KeyError) as e:
            error = f"{e}: {done.stdout[-500:]} {done.stderr[-500:]}"
    raise RuntimeError(f"judge failed: {error}")


def fact_prompt(facts: list, text: str) -> str:
    listed = "\n".join(f"{n}. {fact}" for n, fact in enumerate(facts, 1))
    return (f"Prüfe für jeden Fakt, ob der TEXT ihn enthält:\n"
            f"- \"ja\": enthalten, mit allen Details richtig (Zahlen, Namen, Daten genau)\n"
            f"- \"teilweise\": enthalten, aber ein Teil fehlt\n"
            f"- \"falsch\": angesprochen, aber mit einem falschen Detail\n"
            f"- \"nein\": nicht enthalten\n"
            f"Sinngemäße Formulierung genügt. Antworte nur mit JSON: {{\"1\": \"ja\", \"2\": \"nein\", ...}}\n\n"
            f"FAKTEN:\n{listed}\n\nTEXT:\n<<<\n{text}\n>>>")


def quiz_prompt(answer: str) -> str:
    listed = "\n".join(f"{n}. Frage: {item['q']}\n   Richtig: {item['a']}"
                       + (f"\n   Veraltet (früherer Stand): {item['old']}" if item.get("old") else "")
                       for n, item in enumerate(material.QUIZ, 1))
    return (f"Bewerte die ANTWORTEN auf die nummerierten Fragen:\n"
            f"- \"richtig\": stimmt mit der richtigen Antwort überein (sinngemäß; Zahlen, Namen, Daten genau)\n"
            f"- \"teilweise\": richtig, aber unvollständig\n"
            f"- \"veraltet\": nennt den veralteten früheren Stand\n"
            f"- \"falsch\": etwas anderes\n"
            f"- \"fehlt\": keine Antwort oder „weiß ich nicht“\n"
            f"Antworte nur mit JSON: {{\"1\": \"richtig\", ...}}\n\n"
            f"FRAGEN:\n{listed}\n\nANTWORTEN:\n<<<\n{answer}\n>>>")


def tokens_of(paths: list) -> dict:
    """Tokens summed over the API messages (each once), and the CLI's own cost figure."""
    total = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0}
    cost = 0.0
    for path in paths:
        seen = set()
        for entry in entries_of(path):
            if isinstance(entry.get("totalCostUSD"), (int, float)):
                cost = max(cost, entry["totalCostUSD"])
            message = entry.get("message") if entry.get("type") == "assistant" else None
            usage = (message or {}).get("usage")
            if not isinstance(usage, dict) or message.get("id") in seen:
                continue
            seen.add(message.get("id"))
            total["input"] += usage.get("input_tokens") or 0
            total["cache_write"] += usage.get("cache_creation_input_tokens") or 0
            total["cache_read"] += usage.get("cache_read_input_tokens") or 0
            total["output"] += usage.get("output_tokens") or 0
    return {**total, "cost_usd": round(cost, 4)}


def score_one(folder: Path, model: str, env: dict) -> dict:
    record = json.loads((folder / "record.json").read_text())
    entries = entries_of(folder / "transcript.jsonl")
    got = answers(entries, record["prompts"])
    reported = reports(entries)
    cache = folder / "judged.json"
    judged = json.loads(cache.read_text()) if cache.exists() else {}
    cost = 0.0

    def ask(key, prompt):
        nonlocal cost
        if key not in judged:
            judged[key], spent = judge(model, prompt, folder, env)
            judged[key + ":cost"] = spent
            cache.write_text(json.dumps(judged, ensure_ascii=False, indent=1))
        cost += judged.get(key + ":cost", 0)
        return judged[key]

    texts = {}
    for key, item in material.TEXTS.items():
        report, recital = reported.get(key, ""), got.get(f"recite:{key}", {}).get("text", "")
        if not report or not recital:
            texts[key] = {"missing": "report" if not report else "recitation"}
            continue
        in_report = ask(f"report:{key}", fact_prompt(item["facts"], report))
        in_recital = ask(f"recital:{key}", fact_prompt(item["facts"], recital))
        w_report = [WEIGHT.get(in_report.get(str(n)), 0) for n in range(1, 21)]
        w_recital = [WEIGHT.get(in_recital.get(str(n)), 0) for n in range(1, 21)]
        kept = sum(min(r, c) for r, c in zip(w_report, w_recital))
        texts[key] = {
            "in_report": sum(w_report), "recited": sum(w_recital),
            "retention": round(kept / sum(w_report), 3) if sum(w_report) else None,
            "of_source": round(sum(w_recital) / 20, 3),
            "distorted": sum(1 for n in range(1, 21) if in_recital.get(str(n)) == "falsch"),
            "rouge_l": round(rouge_l(report, recital), 3),
            "report_words": len(report.split()), "recital_words": len(recital.split()),
        }
    quiz = None
    if got.get("quiz", {}).get("text"):
        verdicts = ask("quiz", quiz_prompt(got["quiz"]["text"]))
        values = [verdicts.get(str(n), "fehlt") for n in range(1, len(material.QUIZ) + 1)]
        quiz = {"score": round(sum(QUIZ_WEIGHT.get(v, 0) for v in values) / len(values), 3),
                "stale": values.count("veraltet"), "wrong": values.count("falsch"), "missing": values.count("fehlt"),
                "next_step": values[-1], "verdicts": values}
    boundaries = [e.get("compactMetadata") or {} for e in entries
                  if e.get("type") == "system" and e.get("subtype") == "compact_boundary"]
    state_reads = sum(1 for kind, value in got.items() if kind.startswith(("recite", "quiz"))
                      for tool in value["tools"] if tool["name"] == "Read")
    sub_paths = sorted((folder / "session-files").rglob("*.jsonl")) if (folder / "session-files").is_dir() else []
    # Notes Claude kept besides the conversation: the CLI's auto-memory (in every variant) and CLIDA's
    # working state (C): how often it wrote them, and how much they hold at the end.
    writes = {"automemory": 0, "state": 0}
    for entry in entries:
        if entry.get("type") == "assistant" and not entry.get("isSidechain"):
            for block in entry["message"].get("content") or []:
                if block.get("type") == "tool_use" and block["name"] in ("Write", "Edit", "MultiEdit"):
                    target = str((block.get("input") or {}).get("file_path", ""))
                    if "/automemory/" in target:
                        writes["automemory"] += 1
                    elif "/clida-home/memory/" in target:
                        writes["state"] += 1
    auto_chars = sum(len(p.read_text(errors="replace")) for p in (folder / "automemory").rglob("*.md")) \
        if (folder / "automemory").is_dir() else 0
    result = {
        "name": record["name"], "variant": record["variant"], "error": record.get("error"),
        "seconds": round(record.get("ended", record["started"]) - record["started"]),
        "texts": texts, "quiz": quiz,
        "compactions": [{"trigger": b.get("trigger"), "pre": b.get("preTokens"), "post": b.get("postTokens")}
                        for b in boundaries],
        "reads_after": state_reads, "state_chars": len((folder / "state.md").read_text()) if (folder / "state.md").exists() else 0,
        "writes": writes, "automemory_chars": auto_chars,
        "tokens": tokens_of([folder / "transcript.jsonl"]), "subagent_tokens": tokens_of(sub_paths),
        "judge_cost_usd": round(cost, 4),
    }
    (folder / "score.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
    return result


def score(args):
    out = Path(args.out).resolve()
    setup(out)
    from clida.terminals import child_env
    env = child_env()
    env.pop("ANTHROPIC_MODEL", None)
    for folder in sorted((out / "runs").iterdir()):
        if (folder / "transcript.jsonl").exists():
            result = score_one(folder, args.judge, env)
            ret = [t["retention"] for t in result["texts"].values() if t.get("retention") is not None]
            print(f"{result['name']}: retention {statistics.mean(ret) if ret else '-'} quiz "
                  f"{result['quiz'] and result['quiz']['score']} error {result['error']}", flush=True)


# -- report ---------------------------------------------------------------------------------

def _stat(values: list) -> str:
    values = [v for v in values if v is not None]
    if not values:
        return "–"
    if len(values) == 1:
        return f"{values[0]:.2f}"
    return f"{statistics.mean(values):.2f} ± {statistics.stdev(values):.2f}"


def _pct(values: list) -> str:
    values = [v for v in values if v is not None]
    if not values:
        return "–"
    mean = statistics.mean(values) * 100
    return f"{mean:.0f} %" + (f" ± {statistics.stdev(values) * 100:.0f}" if len(values) > 1 else "")


def report(args):
    out = Path(args.out).resolve()
    results = [json.loads(p.read_text()) for p in sorted((out / "runs").glob("*/score.json"))]
    # With --window: a run in which the CLI did not compact after the reports measured nothing.
    left_out = []
    for r in results:
        record = json.loads((out / "runs" / r["name"] / "record.json").read_text())
        if record.get("window") and not record.get("compacted_after_reports"):
            left_out.append(r["name"])
    results = [r for r in results if r["name"] not in left_out]
    lines = ["# Memory Retention: Ergebnis", ""]
    if left_out:
        lines += [f"Nicht gezählt, ohne Kompaktierung nach den Berichten: {', '.join(left_out)}", ""]
    lines.append("| Variante | Läufe | Retention gegen Bericht | gegen Originaltext | ROUGE-L | verfälscht | Quiz | veraltet "
                 "| nächster Schritt | Kontext vor → nach | Notizen geschrieben (Auto-Memory/Arbeitsstand) "
                 "| Tokens (Eingabe gesamt) | Kosten CLI |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for variant, label in VARIANTS.items():
        rows = [r for r in results if r["variant"] == variant and not r["error"]]
        if not rows:
            continue
        per_run = lambda field: [statistics.mean([t[field] for t in r["texts"].values() if t.get(field) is not None])  # noqa: E731
                                 for r in rows if any(t.get(field) is not None for t in r["texts"].values())]
        quiz = [r["quiz"]["score"] for r in rows if r["quiz"]]
        stale = [r["quiz"]["stale"] for r in rows if r["quiz"]]
        nxt = [r["quiz"]["next_step"] for r in rows if r["quiz"]]
        pre = [c["pre"] for r in rows for c in r["compactions"] if c.get("pre")]
        post = [c["post"] for r in rows for c in r["compactions"] if c.get("post")]
        tokens = [sum(r["tokens"][k] for k in ("input", "cache_write", "cache_read")) for r in rows]
        cost = [r["tokens"]["cost_usd"] for r in rows]
        distorted = [sum(t.get("distorted", 0) for t in r["texts"].values()) for r in rows]
        notes = [f"{statistics.mean(r.get('writes', {}).get('automemory', 0) for r in rows):.0f}/"
                 f"{statistics.mean(r.get('writes', {}).get('state', 0) for r in rows):.0f}"]
        lines.append(f"| {variant}: {label} | {len(rows)} | {_pct(per_run('retention'))} | {_pct(per_run('of_source'))} "
                     f"| {_stat(per_run('rouge_l'))} | {_stat(distorted)} | {_pct(quiz)} | {_stat(stale)} "
                     f"| {sum(v == 'richtig' for v in nxt)}/{len(nxt)} "
                     f"| {round(statistics.mean(pre) / 1000) if pre else '–'}k → {round(statistics.mean(post) / 1000) if post else '–'}k "
                     f"| {notes[0]} "
                     f"| {round(statistics.mean(tokens) / 1000)}k | ${statistics.mean(cost):.2f} |")
    failed = [r for r in results if r["error"]]
    lines += ["", "## Je Text (Retention gegen Bericht)", "", "| Variante | " + " | ".join(material.TEXTS) + " |",
              "|---|" + "---|" * len(material.TEXTS)]
    for variant in VARIANTS:
        rows = [r for r in results if r["variant"] == variant and not r["error"]]
        if rows:
            cells = [_pct([r["texts"].get(k, {}).get("retention") for r in rows]) for k in material.TEXTS]
            lines.append(f"| {variant} | " + " | ".join(cells) + " |")
    lines += ["", f"Bewertung (Richter): ${sum(r['judge_cost_usd'] for r in results):.2f} insgesamt."]
    if failed:
        lines += ["", "## Fehlgeschlagen", ""] + [f"- {r['name']}: {r['error'][:300]}" for r in failed]
    text = "\n".join(lines) + "\n"
    (out / "report.md").write_text(text, encoding="utf-8")
    print(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run")
    p.add_argument("--out", required=True)
    p.add_argument("--variants", default="A,B,C,D")
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--first", type=int, default=1, help="number of the first run (its seed)")
    p.add_argument("--compactions", type=int, default=1, help="by /compact")
    p.add_argument("--window", type=int, help="the CLI compacts on its own instead (its autoCompactWindow)")
    p.add_argument("--model", default="claude-haiku-5-5")
    p.add_argument("--parallel", type=int, default=3)
    p.add_argument("--keep", action="store_true", help="keep the CLI's transcripts in ~/.claude")
    p = sub.add_parser("score")
    p.add_argument("--out", required=True)
    p.add_argument("--judge", default="claude-sonnet-5-5")
    p = sub.add_parser("report")
    p.add_argument("--out", required=True)
    args = parser.parse_args()
    {"run": run, "score": score, "report": report}[args.command](args)


if __name__ == "__main__":
    main()
