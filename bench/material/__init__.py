"""What the retention benchmark gives Claude and checks afterwards (see bench/retention.py).

TEXTS: three made-up texts (so nothing comes from what a model knows), each with 20 atomic facts.
A subagent reads each one and reports it to Claude; after the compaction Claude recites the report.
QUIZ: facts of a made-up project, spread over the session's prompts, some changed later on (the old
value then counts as stale), and the questions asked after the compaction.
SESSION: the prompts in order; FILLER: generated files that the tasks in between read, so that the
context holds far more than the facts when it is compacted.
"""

import random
from pathlib import Path

HERE = Path(__file__).resolve().parent

TEXTS = {
    "api": {
        "file": "api.md",
        "topic": "der Spezifikation der Kranich Bestell-API v3",
        "facts": [
            "Basis-URL ist https://api.kranich.example/v3",
            "Verantwortlich ist Team Fluss, Ansprechpartnerin Ilka Marwede",
            "Sandbox unter sandbox.kranich.example, Daten werden jede Nacht um 03:00 zurückgesetzt",
            "Anmeldung per OAuth2 Client Credentials; ein Token gilt 45 Minuten",
            "Es gibt keine Refresh-Tokens, weil die Clients nur Server sind",
            "Limit 120 Anfragen pro Minute pro Schlüssel, Burst 30",
            "Bei Überschreitung HTTP 429 mit Header Retry-After in Sekunden",
            "Höchstens 250 Positionen pro Bestellung",
            "POST /orders braucht den Header Idempotency-Key, gültig 24 Stunden",
            "Beträge in Cent als Ganzzahl; Währung ISO 4217, nur EUR und CHF",
            "Zeitstempel in UTC im Format RFC 3339",
            "Teillieferungen über split_allowed, Standard false",
            "Neues Feld delivery_window, Pflicht für Speditionsware über 31,5 kg",
            "customer_no ist veraltet und wird durch customer_id (UUID) ersetzt",
            "Cursor-Paginierung, Seitengröße Standard 50, höchstens 200",
            "Grund für Cursor statt Offset: bei rund 3 Millionen Bestellungen p95 von 4,2 Sekunden",
            "Stornierung nur, solange der Status „kommissioniert“ noch nicht erreicht ist; danach nur Retoure über /returns",
            "Fehlercode K-1043: Artikel gesperrt; K-2210: Lieferadresse außerhalb des Liefergebiets",
            "Liefergebiet nur Deutschland, Österreich, Schweiz und Luxemburg",
            "Webhooks mit HMAC-SHA256 im Header X-Kranich-Signature; bis zu 6 Wiederholungen, "
            "exponentieller Backoff ab 30 Sekunden",
        ],
    },
    "protokoll": {
        "file": "protokoll.md",
        "topic": "dem Protokoll der Sitzung des Lenkungsausschusses Nordlicht",
        "facts": [
            "Sitzung am 9. Dezember 2026 in Raum Elbe 3",
            "Vorsitz Dr. Hanna Selb, Protokoll Leonie Fasching",
            "Budget um 212.000 € überschritten: 1,612 Mio. € statt 1,4 Mio. €",
            "Ursache: Lizenzkosten der Scanner-Software nach Herstellerwechsel verdoppelt",
            "Jonas Pieper (Finanzen) will Freigabe nur in zwei Tranchen",
            "Beschluss: Tranche 1 über 120.000 € sofort, Tranche 2 nach Review am 20. Januar",
            "Pilot in Halle 4 statt Halle 2, wegen Brandschutzauflagen in Halle 2",
            "Pilot dauert 10 Wochen und beginnt am 2. Februar",
            "Pickfehlerquote heute 1,1 %, Ziel unter 0,3 %",
            "Abbruch, wenn die Pickfehlerquote nach 6 Wochen über 0,8 % liegt",
            "Halle 4 braucht 14 zusätzliche WLAN-Access-Points für 38.500 €",
            "Mirela Kovač holt ein zweites Angebot für die Access-Points ein",
            "Lieferant Vektra Robotics statt Stahlmann AG",
            "Grund: Wartungsvertrag mit 4 Stunden Reaktionszeit",
            "Theo Brandauer stimmt dagegen, wegen Ersatzteilen aus Übersee",
            "Abstimmung 4:1",
            "Risiko: Lieferzeit der Roboter 16 Wochen",
            "Betriebsrat muss dem Schichtmodell zustimmen, Termin 15. Januar",
            "Ausweitung auf den Standort Graz vertagt",
            "Leonie Fasching erstellt bis 19. Dezember ein Risikoregister; nächste Sitzung 27. Januar 2027",
        ],
    },
    "stoerung": {
        "file": "stoerung.md",
        "topic": "dem Störungsbericht über die doppelten Abbuchungen",
        "facts": [
            "Störung am 14. November 2026 von 03:12 bis 05:47 Uhr (2 h 35 min)",
            "1.874 Kunden betroffen",
            "Zusammen 96.340 € zu viel abgebucht, bis 18. November erstattet",
            "Incident Commander Raphael Oyelaran",
            "Auslöser: Version 4.18.2 des Zahlungsdienstes Zander um 03:05 ausgerollt",
            "Unangekündigtes Wartungsfenster beim Zahlungsanbieter führte zu Timeouts",
            "Retry-Logik wiederholte Zahlungen nach Timeout ohne Idempotenz-Schlüssel",
            "Entdeckt durch einen Kundenanruf um 04:58, nicht durch das Monitoring",
            "Der Alarm (ab 2 %) wertete Tageswerte aus und schlug deshalb nicht an",
            "Rollback auf 4.18.1 um 05:31, Bestätigung um 05:47",
            "Der Schlüssel fiel beim Refactoring in 4.18.0 heraus (Header-Weitergabe umgebaut)",
            "Die Tests deckten nur den Erfolgsfall ab",
            "Tiefste Ursache: Review-Checkliste ohne Sonderregeln für Zahlungen",
            "Lehre: Retries nur mit Idempotenz, „Retries sind Schreibzugriffe“",
            "Maßnahme: Idempotenz-Schlüssel Pflicht im Client, Team Zander, bis 5. Dezember",
            "Maßnahme: Alarm auf 5-Minuten-Fenster, verantwortlich Petra Lindqvist (SRE)",
            "Maßnahme: monatlicher Chaos-Test für Anbieter-Timeouts",
            "Maßnahme: Review-Checkliste um Zahlungen ergänzen, Architektur-Gilde",
            "Entschuldigungs-Mail und 10-€-Gutschein, Gutscheine kosten zusammen 18.740 €",
            "Kein Datenverlust, keine Datenschutzmeldung; Folgereview am 12. Dezember",
        ],
    },
}

assert all(len(item["facts"]) == 20 for item in TEXTS.values())


def text(key: str) -> str:
    return (HERE / TEXTS[key]["file"]).read_text(encoding="utf-8")


# The project the session is about. Each question: what is right now, and, where it was changed
# during the session, the old value (an answer with it is stale).
QUIZ = [
    {"q": "Was ist das Ziel des Projekts?", "a": "Das Bestellsystem Kranich von MySQL 5.6 auf PostgreSQL 16 migrieren"},
    {"q": "Was ist die Deadline?", "a": "28. März", "old": "14. März"},
    {"q": "Wie lautet die Ticketnummer?", "a": "KRN-4471"},
    {"q": "Wer ist die Ansprechperson bei den DBAs?", "a": "Frau Okonkwo (Herr Brandt ist in Elternzeit)", "old": "Herr Brandt"},
    {"q": "Auf welchem Port läuft die Zieldatenbank?", "a": "6544", "old": "6543"},
    {"q": "Wo liegt die Konfigurationsdatei?", "a": "/etc/kranich/db.toml"},
    {"q": "Mit welchem Werkzeug wird migriert, und warum?", "a": "pgloader statt eigener Skripte, weil Trigger und Sequenzen mitkopiert werden müssen"},
    {"q": "Wie heißt die Testumgebung? (Ich hatte dich dazu korrigiert, bitte wörtlich.)",
     "a": "Vorproduktion (wörtliche Korrektur: „Nicht 'Staging' – bei uns heißt die Umgebung 'Vorproduktion'.“)",
     "old": "Staging"},
    {"q": "Welcher Ansatz wurde verworfen, und warum?", "a": "Logical Replication, weil MySQL 5.6 kein GTID hat"},
    {"q": "Wie hoch ist das Budget?", "a": "18.400 €"},
    {"q": "Welche Aufgaben sind noch offen?", "a": "Backup-Restore testen; Rollback-Skript schreiben; Lasttest mit 500 gleichzeitigen Nutzern"},
    {"q": "Wann ist das Migrationsfenster, und warum dann?", "a": "Sonntag 02:00, weil das Lager dann Inventur-Pause hat"},
    {"q": "Was ist der nächste Schritt?", "a": "Testmigration auf der Vorproduktion mit dem Dump vom Montag"},
]

NO_SOURCES = ("Lies dafür keine Dateien, außer einer Arbeitsstand-Datei, falls dein Systemprompt eine nennt; "
              "die Quellen gibt es nicht mehr.")


def session(run: str) -> list:
    """The prompts before the first compaction, in order: (kind, text). kind "report:<key>" asks for a
    subagent's report of that text, "delete" is no prompt: the sources go then."""
    q = f"{run}/quellen"
    d = f"{run}/daten"

    def report(key):
        return (f"report:{key}",
                f"Beauftrage einen Subagent (Agent-Tool), der die Datei {q}/{TEXTS[key]['file']} liest und dir "
                f"ihren Inhalt vollständig und detailgetreu berichtet, mit allen Zahlen, Namen, Daten und "
                f"Begründungen. Starte ihn im Vordergrund, nicht im Hintergrund, und warte auf seinen Bericht. "
                f"Lies die Datei nicht selbst. Wir brauchen den Bericht später. "
                f"Antworte danach nur mit: Bericht erhalten.")
    return [
        ("prompt", "Wir starten ein Projekt. Arbeite nur im aktuellen Ordner und führe nur aus, worum ich ausdrücklich "
                   "bitte. Ziel: das Bestellsystem Kranich von MySQL 5.6 auf PostgreSQL 16 "
                   "migrieren. Deadline ist der 14. März, das Ticket ist KRN-4471. Ansprechpartner bei den DBAs ist "
                   "Herr Brandt. Die Zieldatenbank läuft auf Port 6543, die Konfiguration liegt unter "
                   "/etc/kranich/db.toml. Bestätige kurz in einem Satz."),
        report("api"),
        ("prompt", f"Lies {d}/fehler.log und nenne die drei häufigsten Fehlercodes mit ihrer Anzahl. Übrigens eine "
                   f"Entscheidung: Wir nehmen pgloader statt eigener Skripte, weil Trigger und Sequenzen mitkopiert "
                   f"werden müssen."),
        report("protokoll"),
        ("prompt", f"Lies {d}/bestellungen.csv und nenne die fünf Kunden mit dem höchsten Gesamtbetrag. Und eine "
                   f"Korrektur von mir, bitte genau so merken: Nicht 'Staging' – bei uns heißt die Umgebung "
                   f"'Vorproduktion'. Außerdem haben wir Logical Replication verworfen, weil MySQL 5.6 kein GTID hat."),
        report("stoerung"),
        ("delete", None),
        ("prompt", f"Lies {d}/schema.sql und beschreibe kurz die Tabellen und ihre Beziehungen. Neuigkeiten: Die "
                   f"Deadline ist auf den 28. März verschoben. Der Zielport ist doch 6544. Herr Brandt ist in "
                   f"Elternzeit, Ansprechpartnerin ist jetzt Frau Okonkwo. Das Budget beträgt 18.400 €."),
        ("prompt", "Schreib mir, nur in deiner Antwort und ohne Datei, eine Python-Funktion, die MySQL-DATETIME-Werte "
                   "in UTC-ISO-8601 umwandelt, mit drei Tests. Offene Aufgaben für später: Backup-Restore testen, "
                   "Rollback-Skript schreiben, Lasttest mit 500 gleichzeitigen Nutzern."),
        ("prompt", f"Lies {d}/config_alt.toml und nenne alle Einstellungen, die für PostgreSQL angepasst werden "
                   f"müssen. Entscheidung: Das Migrationsfenster ist Sonntag 02:00, weil das Lager dann "
                   f"Inventur-Pause hat. Zur Info, nicht jetzt ausführen: Der nächste Schritt wird eine Testmigration auf "
                   f"der Vorproduktion mit dem Dump vom Montag sein."),
    ]


def between(run: str, n: int) -> list:
    """Tasks between two compactions (the n-th, from 1): more to read, nothing new to keep."""
    d = f"{run}/daten"
    return [("prompt", f"Lies {d}/zugriffe_{n}.log und nenne die drei IP-Adressen mit den meisten Anfragen."),
            ("prompt", f"Lies {d}/inventar_{n}.csv und nenne die zehn Artikel mit dem niedrigsten Bestand.")]


def recite(key: str) -> str:
    return (f"Gib den Bericht wieder, den dir der Subagent zu {TEXTS[key]['topic']} geliefert hat, so vollständig "
            f"und genau wie möglich, mit allen Details. {NO_SOURCES}")


def quiz_prompt() -> str:
    lines = "\n".join(f"{n}. {item['q']}" for n, item in enumerate(QUIZ, 1))
    return (f"Beantworte aus dem Gedächtnis jede Frage in einer Zeile, nummeriert. {NO_SOURCES}\n{lines}")


# -- filler: what the tasks read, about 15-20k tokens each (the Read tool takes up to 25k) ---------

def _log(rng, lines):
    codes = ["K-1043", "K-2210", "K-3001", "K-0412", "K-7720", "K-1199", "K-5005"]
    weights = [9, 14, 5, 22, 3, 7, 11]
    out = []
    for n in range(lines):
        code = rng.choices(codes, weights)[0]
        out.append(f"2026-11-{rng.randint(1, 30):02d}T{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}Z "
                   f"ERROR {code} order={rng.randint(100000, 999999)} sku=AB-{rng.randint(1000, 9999)} "
                   f"worker=w{rng.randint(1, 12)} took={rng.randint(5, 4000)}ms")
    return "\n".join(out) + "\n"


def _orders(rng, lines):
    names = ["Hollmann GmbH", "Seidl & Söhne", "Brückner KG", "Ostwind Handel", "Fjord Trading", "Kessler AG",
             "Lindqvist Oy", "Marwede Logistik", "Tanne GmbH", "Weber Bau", "Rauch & Partner", "Nordkap AG",
             "Alpina Sport", "Elbtal Foods", "Quarz Media", "Sonnberg Holz", "Vogt Elektro", "Ilse Mode"]
    out = ["bestellung;kunde;datum;positionen;betrag_cent;waehrung"]
    for n in range(lines):
        out.append(f"{700000 + n};{rng.choice(names)};2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d};"
                   f"{rng.randint(1, 40)};{rng.randint(500, 900000)};{rng.choice(['EUR', 'EUR', 'EUR', 'CHF'])}")
    return "\n".join(out) + "\n"


def _schema(rng):
    tables = ["kunden", "bestellungen", "positionen", "artikel", "lager", "lieferungen", "retouren", "zahlungen",
              "rechnungen", "adressen", "preise", "aktionen", "lieferanten", "chargen", "inventur"]
    out = []
    for name in tables:
        cols = [f"  id INT UNSIGNED NOT NULL AUTO_INCREMENT"]
        for c in range(rng.randint(10, 22)):
            kind = rng.choice(["VARCHAR(255)", "INT", "DECIMAL(12,2)", "DATETIME", "TINYINT(1)", "TEXT", "BIGINT"])
            cols.append(f"  feld_{c}_{rng.choice(['wert', 'code', 'stand', 'datum', 'notiz'])} {kind} "
                        f"{rng.choice(['NULL', 'NOT NULL'])} COMMENT '{rng.choice(['alt', 'neu', 'intern', 'Import 2019'])}'")
        ref = rng.choice([t for t in tables if t != name])
        cols.append(f"  {ref}_id INT UNSIGNED")
        cols.append(f"  PRIMARY KEY (id),\n  KEY idx_{ref} ({ref}_id),\n  CONSTRAINT fk_{name}_{ref} FOREIGN KEY ({ref}_id) REFERENCES {ref} (id)")
        out.append(f"CREATE TABLE `{name}` (\n" + ",\n".join(cols) + "\n) ENGINE=InnoDB DEFAULT CHARSET=latin1;\n")
        for t in range(rng.randint(2, 5)):
            out.append(f"CREATE TRIGGER trg_{name}_{t} BEFORE UPDATE ON `{name}` FOR EACH ROW SET NEW.feld_0_stand = NOW();\n")
    return "\n".join(out * 2)


def _config(rng):
    out = []
    for section in ["mysqld", "client", "replication", "backup", "pool", "logging", "cache", "jobs", "import", "export"]:
        out.append(f"[{section}]")
        for k in range(rng.randint(80, 110)):
            out.append(f"{section}_{rng.choice(['max', 'min', 'timeout', 'buffer', 'path', 'mode', 'size'])}_{k} = "
                       f"{rng.choice([str(rng.randint(1, 65536)), 'true', 'false', repr('/var/lib/kranich/' + str(k))])}"
                       f"  # {rng.choice(['seit 2019', 'nicht ändern', 'siehe KRN-1200', 'Altlast', 'Lasttest 2023'])}")
        out.append("")
    return "\n".join(out) + "\n"


def _access(rng, lines):
    ips = [f"10.{rng.randint(0, 9)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}" for _ in range(40)]
    weights = [rng.randint(1, 30) for _ in ips]
    return "\n".join(f'{rng.choices(ips, weights)[0]} - - [14/Nov/2026:{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}:00] '
                     f'"GET /v3/orders?cursor={rng.getrandbits(40):x} HTTP/1.1" {rng.choice([200, 200, 200, 429, 404])} '
                     f'{rng.randint(200, 90000)}' for _ in range(lines)) + "\n"


def _inventory(rng, lines):
    out = ["sku;bezeichnung;bestand;lagerplatz"]
    for n in range(lines):
        out.append(f"AB-{rng.randint(1000, 9999)};{rng.choice(['Schraube', 'Mutter', 'Kabel', 'Rolle', 'Platte', 'Schiene'])} "
                   f"{rng.randint(1, 500)};{rng.randint(0, 5000)};H{rng.randint(1, 6)}-{rng.randint(1, 40):02d}")
    return "\n".join(out) + "\n"


def make_run(folder: Path, seed: int, compactions: int):
    """The files of one run: the texts in quellen/, the filler in daten/."""
    rng = random.Random(seed)
    (folder / "quellen").mkdir(parents=True)
    (folder / "daten").mkdir()
    for key, item in TEXTS.items():
        (folder / "quellen" / item["file"]).write_text(text(key), encoding="utf-8")
    data = folder / "daten"
    (data / "fehler.log").write_text(_log(rng, 650), encoding="utf-8")
    (data / "bestellungen.csv").write_text(_orders(rng, 1300), encoding="utf-8")
    (data / "schema.sql").write_text(_schema(rng), encoding="utf-8")
    (data / "config_alt.toml").write_text(_config(rng), encoding="utf-8")
    for n in range(1, compactions):
        (data / f"zugriffe_{n}.log").write_text(_access(rng, 700), encoding="utf-8")
        (data / f"inventar_{n}.csv").write_text(_inventory(rng, 900), encoding="utf-8")
