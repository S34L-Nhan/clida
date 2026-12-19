# Störungsbericht: Doppelte Abbuchungen am 14. November 2026

## Zusammenfassung

Am 14. November 2026 wurden zwischen 03:12 und 05:47 Uhr, also 2 Stunden und 35 Minuten lang, Zahlungen doppelt abgebucht. Betroffen waren 1.874 Kunden; zusammen wurden ihnen 96.340 € zu viel belastet. Alle doppelten Beträge waren bis zum 18. November erstattet. Es gingen keine Daten verloren, und eine Meldung an die Datenschutzbehörde war nicht nötig. Incident Commander war Raphael Oyelaran.

## Ablauf

Um 03:05 Uhr wurde Version 4.18.2 des Zahlungsdienstes „Zander“ ausgerollt. Kurz darauf begann beim Zahlungsanbieter ein Wartungsfenster, das nicht angekündigt war; Aufrufe dort liefen ab 03:12 Uhr in Timeouts.

Die Retry-Logik von Zander wiederholte jeden Zahlungsaufruf nach einem Timeout. Der Anbieter hatte die erste Zahlung aber meist schon ausgeführt, nur die Antwort kam nicht mehr an. Weil die Wiederholung keinen Idempotenz-Schlüssel trug, buchte der Anbieter ein zweites Mal ab.

Entdeckt wurde die Störung nicht vom Monitoring, sondern durch den Anruf eines Kunden um 04:58 Uhr. Einen Alarm für Doppelbuchungen gab es zwar, er hätte ab einem Anteil von 2 % ausgelöst; er wertete aber Tageswerte aus, und über den ganzen Tag gerechnet blieb der Anteil darunter.

Um 05:31 Uhr wurde auf Version 4.18.1 zurückgerollt. Um 05:47 Uhr war bestätigt, dass keine weiteren Doppelbuchungen entstanden.

## Ursachen

Warum fehlte der Idempotenz-Schlüssel? Beim Refactoring in Version 4.18.0 wurde die Weitergabe der Header umgebaut, und dabei fiel der Schlüssel heraus. Die Tests deckten nur den Erfolgsfall ab, in dem keine Wiederholung nötig ist, und bemerkten es deshalb nicht.

Die Analyse mit fünf Warum-Fragen führte zur tiefsten Ursache: Die Checkliste für Code-Reviews enthält keine Sonderregeln für Zahlungen. Niemand im Review musste prüfen, ob Wiederholungen von Zahlungen abgesichert sind.

Die wichtigste Lehre fasst das Team so zusammen: Retries nur mit Idempotenz, denn „Retries sind Schreibzugriffe“.

## Maßnahmen

1. Der Client von Zander macht den Idempotenz-Schlüssel zur Pflicht und verweigert Zahlungsaufrufe ohne ihn. Verantwortlich: Team Zander, bis 5. Dezember.
2. Der Alarm für Doppelbuchungen wertet künftig 5-Minuten-Fenster statt Tageswerte aus. Verantwortlich: SRE, Petra Lindqvist.
3. Einmal im Monat läuft ein Chaos-Test, der Timeouts des Zahlungsanbieters simuliert.
4. Die Checkliste für Code-Reviews bekommt einen Abschnitt für Zahlungen. Verantwortlich: Architektur-Gilde.

## Kommunikation

Alle betroffenen Kunden erhielten eine Entschuldigungs-Mail und einen Gutschein über 10 €. Die Gutscheine kosten zusammen 18.740 €.

## Weiteres Vorgehen

Am 12. Dezember prüft ein Folgereview, ob die Maßnahmen umgesetzt sind.
