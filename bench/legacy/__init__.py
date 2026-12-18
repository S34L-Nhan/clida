"""CLIDA's working state as it was before the benchmark's first finding (commit ff4d1fe), for the
variants that measure it (B, C in bench/retention.py): the summary was told to leave tool output out,
and the working state to hold references rather than contents, so a subagent's report, which is only
in the conversation, was lost. precompact.py here is that hook, unchanged (git show ff4d1fe:clida/precompact.py);
the texts below are the German ones of clida/memory.py and clida/app.py then, word for word.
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
