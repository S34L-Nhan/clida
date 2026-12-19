# Spezifikation: Kranich Bestell-API, Version 3

Dieses Dokument beschreibt die dritte Version der Bestell-Schnittstelle des Kranich-Systems. Sie ersetzt Version 2 und richtet sich an alle Teams, die Bestellungen anlegen, abfragen oder stornieren. Verantwortlich für die Schnittstelle ist das Team Fluss; Ansprechpartnerin für Rückfragen ist Ilka Marwede.

## Zugang und Authentifizierung

Alle Aufrufe gehen an die Basis-URL `https://api.kranich.example/v3`. Zum Ausprobieren steht eine Sandbox unter `sandbox.kranich.example` bereit; ihre Daten werden jede Nacht um 03:00 Uhr zurückgesetzt, deshalb sollte dort nichts liegen, das man am nächsten Tag noch braucht.

Die Anmeldung läuft über OAuth2 mit dem Client-Credentials-Verfahren. Ein ausgestelltes Zugriffstoken gilt 45 Minuten; danach muss ein neues geholt werden. Refresh-Tokens gibt es bewusst nicht, weil die Clients ausschließlich Server sind und ihre Zugangsdaten ohnehin sicher halten.

## Grenzen

Jeder API-Schlüssel darf 120 Anfragen pro Minute stellen, mit einem Burst von bis zu 30 Anfragen auf einmal. Wer darüber liegt, bekommt HTTP 429 zurück; der Header `Retry-After` sagt in Sekunden, wann es wieder geht. Clients sollen diesen Wert beachten, statt in festen Abständen erneut zu versuchen.

Eine Bestellung darf höchstens 250 Positionen haben. Größere Aufträge müssen auf mehrere Bestellungen verteilt werden; das Lager fasst sie über die gemeinsame Kundennummer wieder zusammen.

## Bestellungen anlegen

Neue Bestellungen entstehen mit `POST /orders`. Jeder dieser Aufrufe muss den Header `Idempotency-Key` tragen. Der Schlüssel bleibt 24 Stunden gültig: Kommt in dieser Zeit derselbe Schlüssel noch einmal, liefert die API die schon angelegte Bestellung zurück, statt eine zweite anzulegen. So kann ein Client nach einem Timeout gefahrlos wiederholen.

Beträge stehen immer in Cent als Ganzzahl, nie als Kommazahl, damit keine Rundungsfehler entstehen. Die Währung wird als ISO-4217-Code angegeben; erlaubt sind nur EUR und CHF. Alle Zeitstempel sind in UTC und im Format RFC 3339.

Teillieferungen steuert das Feld `split_allowed`. Es steht standardmäßig auf `false`: Ohne ausdrückliche Erlaubnis wartet das Lager, bis alle Positionen da sind.

Neu in Version 3 ist das Feld `delivery_window`, das gewünschte Lieferzeitfenster. Es ist Pflicht für Speditionsware über 31,5 kg, weil die Spedition sonst keinen Termin vergeben kann; bei Paketware ist es optional.

Das bisherige Feld `customer_no` ist veraltet. An seine Stelle tritt `customer_id`, eine UUID. Version 3 nimmt `customer_no` noch an, gibt aber eine Warnung zurück.

## Abfragen

Listen werden cursor-basiert geblättert, nicht mehr mit Offset. Die Seitengröße ist standardmäßig 50 und höchstens 200. Der Grund für den Wechsel: Bei inzwischen rund 3 Millionen Bestellungen war das Blättern mit Offset zu langsam; die Antwortzeit lag im 95. Perzentil bei 4,2 Sekunden. Mit dem Cursor bleibt sie auch auf hinteren Seiten gleich.

## Stornieren und Retouren

Eine Bestellung kann nur storniert werden, solange sie den Status „kommissioniert“ noch nicht erreicht hat. Ist sie kommissioniert oder schon unterwegs, geht nur noch eine Retoure über den Endpunkt `/returns`.

## Fehlercodes

Neben den HTTP-Statuscodes liefert die API eigene Fehlercodes im Feld `code`. Die beiden häufigsten:

- `K-1043`: Der Artikel ist gesperrt, etwa wegen eines Rückrufs oder fehlender Freigabe.
- `K-2210`: Die Lieferadresse liegt außerhalb des Liefergebiets. Geliefert wird nur nach Deutschland, Österreich, in die Schweiz und nach Luxemburg.

## Webhooks

Über Statusänderungen informiert die API per Webhook. Jede Nachricht ist mit HMAC-SHA256 signiert; die Signatur steht im Header `X-Kranich-Signature`. Antwortet der Empfänger nicht mit einem 2xx-Status, versucht die API es bis zu 6-mal erneut, mit exponentiellem Backoff, beginnend bei 30 Sekunden.

## Versionen

Version 2 wird am 30. Juni 2027 abgeschaltet. Ab dem 1. Februar 2027 trägt jede Antwort von Version 2 einen `Sunset`-Header mit diesem Datum, damit auch Clients, deren Betreiber diese Spezifikation nicht lesen, rechtzeitig merken, dass sie umsteigen müssen.
