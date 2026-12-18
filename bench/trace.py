#!/usr/bin/env python3
"""Where the reports' facts go, compaction by compaction, in the runs of bench/retention.py.

For each run in DIR/runs: what of each report the CLI's summary holds after each compaction, and the
working state before each one (rebuilt from Claude's Write and Edit calls on it in the transcript),
judged as retention.py judges a recitation, against what the report had. With the state there, a
recitation held what the state held (bench/results-2026-12-18.md); without, the summary is all.

  python3 bench/trace.py --out DIR [--judge claude-sonnet-5-5]

Verdicts are kept in each run's folder (judged_summary_<n>.json, judged_state_v<n>.json); it costs a
judge call per text and version that has none yet.
"""

import argparse
import concurrent.futures
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import material  # noqa: E402
import retention  # noqa: E402


def states(entries: list) -> list:
    """The working state as it was at each compaction: Claude's own edits of it, replayed."""
    state, out = None, []
    for entry in entries:
        if entry.get("type") == "system" and entry.get("subtype") == "compact_boundary":
            out.append(state)
        if entry.get("type") != "assistant" or entry.get("isSidechain"):
            continue
        for block in entry["message"].get("content") or []:
            spec = block.get("input") or {} if block.get("type") == "tool_use" else {}
            if "/clida-home/memory/" not in str(spec.get("file_path", "")):
                continue
            if block["name"] == "Write":
                state = spec.get("content", "")
            elif block["name"] == "Edit" and state is not None and spec.get("old_string") in state:
                state = state.replace(spec["old_string"], spec.get("new_string", ""),
                                      -1 if spec.get("replace_all") else 1)
    return out


def share(report: dict, held: dict) -> float:
    """What of the report the text holds, as retention.py counts it."""
    kept, total = 0.0, 0.0
    for key in material.TEXTS:
        rep = [retention.WEIGHT.get(report[f"report:{key}"].get(str(n)), 0) for n in range(1, 21)]
        got = [retention.WEIGHT.get(held[key].get(str(n)), 0) for n in range(1, 21)]
        kept += sum(min(a, b) for a, b in zip(rep, got))
        total += sum(rep)
    return kept / total if total else 0.0


def trace_one(folder: Path, model: str, env: dict) -> dict:
    entries = retention.entries_of(folder / "transcript.jsonl")
    judged = json.loads((folder / "judged.json").read_text())

    def held(name, text):
        cache = folder / f"{name}.json"
        if cache.exists():
            return json.loads(cache.read_text())
        verdicts = {key: retention.judge(model, retention.fact_prompt(item["facts"], text), folder, env)[0]
                    for key, item in material.TEXTS.items()}
        cache.write_text(json.dumps(verdicts, ensure_ascii=False))
        return verdicts

    summaries = [retention.text_of(e["message"]["content"]) for e in entries if e.get("isCompactSummary")]
    return {
        "name": folder.name,
        "summaries": [round(share(judged, held(f"judged_summary_{n}", text)), 3)
                      for n, text in enumerate(summaries, 1)],
        "states": [round(share(judged, held(f"judged_state_v{n}", text)), 3) if text else None
                   for n, text in enumerate(states(entries), 1)],
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--judge", default="claude-sonnet-5-5")
    args = p.parse_args()
    out = Path(args.out).resolve()
    retention.setup(out)
    from clida.terminals import child_env
    env = child_env()
    env.pop("ANTHROPIC_MODEL", None)
    folders = [f for f in sorted((out / "runs").iterdir()) if (f / "judged.json").exists()]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        rows = list(pool.map(lambda f: trace_one(f, args.judge, env), folders))
    pct = lambda v: "–" if v is None else f"{round(100 * v)} %"
    print("| Lauf | Zusammenfassung nach Kompaktierung 1, 2, … | Arbeitsstand vor Kompaktierung 1, 2, … |")
    print("|---|---|---|")
    for row in rows:
        print(f"| {row['name']} | {' → '.join(map(pct, row['summaries']))} | {' → '.join(map(pct, row['states']))} |")
    for variant in sorted({r["name"].rstrip("0123456789") for r in rows}):
        mine = [r for r in rows if r["name"].rstrip("0123456789") == variant]
        for kind in ("summaries", "states"):
            columns = list(zip(*[r[kind] for r in mine if r[kind] and None not in r[kind]]))
            if columns:
                print(f"{variant} {kind}: " + " → ".join(pct(statistics.mean(c)) for c in columns))


if __name__ == "__main__":
    main()
