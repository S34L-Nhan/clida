"""CLIDA's texts as they were before, for the variants of bench/retention.py that measure them.

B, C: before the benchmark's first finding (commit ff4d1fe): the summary was told to leave tool output out,
and the working state to hold references rather than contents, so a subagent's report, which is only
in the conversation, was lost. precompact.py here is that hook, unchanged (git show ff4d1fe:clida/precompact.py);
the texts below are the German ones of clida/memory.py and clida/app.py then, word for word.

D: commit 8ab2009, which kept such results with their particulars (results_*), in terse notes still: of
what came back wrong, most had been squeezed wrong into them. Its hook is CLIDA's now, unchanged since.

E, F: what CLIDA's compact button had Claude do first from commit 76187ac on (whole_update_prompt), in
the German of clida/memory.py, until the button went.
"""

from pathlib import Path

HOOK = Path(__file__).resolve().with_name("precompact.py")


def system_prompt(path: str) -> str:
    return (
        f"# Arbeitsstand (CLIDA)\n"
        f"CLIDA hebt für diesen Chat einen Arbeitsstand auf: {path}\n"
        f"Damit geht es nach einer Kompaktierung des Kontexts (/compact oder automatisch) ohne Verlust weiter.\n"
        f"- Bei Aufgaben mit mehreren Schritten: anlegen und nach jedem Meilenstein aktualisieren (Lesen und "
        f"Bearbeiten dieser Datei sind ohne Rückfrage erlaubt). Für eine einzelne Frage nicht nötig.\n"
        f"- Höchstens etwa 40 Zeilen in Stichpunkten: Ziel · Entscheidungen (mit Grund) · Erledigt · "
        f"Nächste Schritte · Offene Fragen.\n"
        f"- Verweise statt Inhalte (Pfad:Zeile, Commit, Ticket); nichts, was im Code, in git oder in CLAUDE.md "
        f"steht. Bestehende Punkte ändern statt anhängen, Erledigtes kürzen.\n"
        f"- Gehört der Stand zu einer anderen Aufgabe (etwa nach /clear), ersetze ihn.\n"
        f"- Nach einer Kompaktierung: lies ihn zuerst, dann mach weiter.\n"
        f"Der Nutzer sieht die Datei in CLIDA.")


def update_prompt(path: str) -> str:
    """What CLIDA's compact button had Claude do first."""
    return (f"Bitte bring vor dem Kompaktieren deinen Arbeitsstand in {path} auf den neuesten Stand (Ziel, "
            f"Entscheidungen mit Grund, Erledigt, nächste Schritte, offene Fragen; höchstens etwa 40 Zeilen). "
            f"Ändere sonst nichts und antworte danach nur mit „Arbeitsstand aktualisiert“.")


def results_system_prompt(path: str) -> str:
    return (
        '# Arbeitsstand (CLIDA)\n'
        'CLIDA hebt für diesen Chat einen Arbeitsstand auf: {path}\n'
        'Damit geht es nach einer Kompaktierung des Kontexts (/compact oder automatisch) ohne Verlust weiter.\n'
        '- Bei Aufgaben mit mehreren Schritten: anlegen und nach jedem Meilenstein aktualisieren (Lesen und Bearbeiten dieser Datei sind ohne Rückfrage erlaubt). Für eine einzelne Frage nicht nötig.\n'
        '- In Stichpunkten, etwa 40 Zeilen: Ziel · Entscheidungen (mit Grund) · Erledigt · Ergebnisse · Nächste Schritte · Offene Fragen.\n'
        '- Verweise statt Inhalte, wo es sich nachlesen lässt (Pfad:Zeile, Commit, Ticket); nichts, was im Code, in git oder in CLAUDE.md steht. Bestehende Punkte ändern statt anhängen, Erledigtes kürzen.\n'
        '- Was nur im Gespräch steht und sich nicht nachlesen lässt (Ergebnisse von Subagents oder Recherchen, Auskünfte des Nutzers): unter Ergebnisse mit den wichtigsten konkreten Angaben festhalten (Zahlen, Namen, Daten, Gründe), nicht nur, dass es sie gab; dafür darf der Stand länger werden.\n'
        '- Gehört der Stand zu einer anderen Aufgabe (etwa nach /clear), ersetze ihn.\n'
        '- Nach einer Kompaktierung: lies ihn zuerst, dann mach weiter.\n'
        'Der Nutzer sieht die Datei in CLIDA.'
    ).replace("{path}", path)


def results_update_prompt(path: str) -> str:
    return (
        'Bitte bring vor dem Kompaktieren deinen Arbeitsstand in {path} auf den neuesten Stand (Ziel, Entscheidungen mit Grund, Erledigt, Ergebnisse, nächste Schritte, offene Fragen). Halte unter Ergebnisse fest, was nur im Gespräch steht und danach fehlen würde (etwa Berichte von Subagents), mit den konkreten Angaben. Ändere sonst nichts und antworte danach nur mit „Arbeitsstand aktualisiert“.'
    ).replace("{path}", path)


def whole_update_prompt(path: str) -> str:
    return (
        'Bitte bring vor dem Kompaktieren deinen Arbeitsstand in {path} auf den neuesten Stand (Ziel, Entscheidungen mit Grund, Erledigt, Ergebnisse, nächste Schritte, offene Fragen). Halte unter Ergebnisse fest, was nur im Gespräch steht und danach fehlen würde (etwa Berichte von Subagents), mit den konkreten Angaben. Schreib jeden Punkt als ganze Aussage mit einem Sachverhalt, und behalte, ob etwas erledigt, offen oder geplant ist. Ändere sonst nichts und antworte danach nur mit „Arbeitsstand aktualisiert“.'
    ).replace("{path}", path)
