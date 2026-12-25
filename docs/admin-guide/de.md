# Repanier Administratorhandbuch

Dieser Leitfaden erklärt mit praktischen Beispielen, wie die Repanier-Verwaltungsoberfläche im Alltag genutzt wird: Gruppe konfigurieren, Mitglieder und Erzeuger verwalten, Angebote vorbereiten, Kasse nutzen, abrechnen, exportieren und kommunizieren.

## Repanier richtet sich an drei verschiedene Anwendungsfälle

Repanier ist von Anfang an darauf ausgelegt, sich an unterschiedliche Arbeitsweisen anzupassen. Die Wahl des **Buchhaltungsmodus** (Konfiguration > Buchhaltungsmodus) bestimmt, welche Funktionen aktiv sind: Mitgliedersalden, Bankkonto, Zahlungen an Erzeuger oder nur Bestellorganisation. Wählen Sie den Modus, der zu Ihrer Realität passt.

| Buchhaltungsmodus | Für wen | Was Repanier verwaltet | Konkretes Beispiel |
| --- | --- | --- | --- |
| **Einkaufsgruppe mit gemeinsamer Kasse / Bankkonto** Vollständige Buchhaltung | Einkaufsgruppen, Food-Coops, GASAPs, bei denen Mitglieder in eine gemeinsame Kasse einzahlen und die Gruppe die Erzeuger bezahlt. | Mitgliedersalden, Bankbewegungen, Zahlungen an Erzeuger, Rechnungen, Mitgliedsbeiträge, Pfand, Buchhaltungsexporte. | *Die Nachbarschafts-GASAP*: Mitglieder zahlen 50 € im Voraus auf ihr Konto ein. Jede Woche werden ihre Bestellungen vom Saldo abgezogen. Der Koordinator erfasst eingehende Überweisungen und bezahlt Erzeuger auf Basis der von Repanier erzeugten Rechnungen. |
| **Erzeuger im Direktverkauf** Keine zentrale Kasse, Zahlung an den Erzeuger | Erzeuger, Hof, Bäckerei oder Handwerker, die direkt an Kunden verkaufen, ohne gemeinsame Gruppenkasse. | Katalog, Bestellungen, Vorbereitung, Summen pro Bestellung; kein zentrales Bankkonto und keine vom Gruppe verwalteten Mitgliedersalden. Die Zahlung wird direkt vom Erzeuger eingezogen. | *Der Obsthof*: Kunden bestellen ihre Gemüsekörbe online vor Donnerstag. Der Erzeuger bereitet die Bestellungen vor und kassiert bei der Lieferung (Bar, QR, Direktüberweisung). Repanier dient der Bestellorganisation, nicht der Verwaltung einer gemeinsamen Kasse. |
| **Einfache Bestellungen ohne Buchhaltungsverfolgung** Nur Bestellorganisation | Gruppen, Schulen, Vereine oder Kollektive, die nur Bestellungen oder Listen organisieren wollen, ohne finanzielle Nachverfolgung in Repanier. | Katalog, Angebote, Bestellungen, Vorbereitungslisten, Kommunikation. Keine Salden, keine Bankbewegungen, keine Buchhaltungsabrechnung. | *Der Elternverein*: organisiert eine Sammelbestellung für Materialien oder Käse. Teilnehmer bestellen über Repanier, der Organisator nimmt die Bestellliste, bezahlt den Lieferanten und regelt die Zahlung außerhalb von Repanier. |

> **Guter Reflex:** Stellen Sie den Buchhaltungsmodus bei der Einrichtung der Gruppe in **Verwalten > Parameter... > Konfiguration** ein. Er beeinflusst Menüs, sichtbare Felder und Abrechnungsabläufe. Im Zweifel vor einem Moduswechsel in einer bestehenden Gruppe beraten lassen.

## Einleitung

Repanier unterstützt eine Einkaufsgruppe bei der Organisation: Erzeugerkatalog, Mitgliederbestellungen, Vorbereitung, Verteilung, Pfand, Abrechnung und Kommunikation. Die Verwaltungsoberfläche ist über das Menü **Verwalten** in der Django-CMS-Werkzeugleiste erreichbar und für berechtigte Benutzer sichtbar.

> **Beispiel:** Vor einer Verteilung bereitet das Team das Angebot vor, Mitglieder bestellen, und anschließend werden an der Kasse die tatsächlich gelieferten Mengen vor der Abrechnung korrigiert.

## Zugang und Rollen

Die sichtbaren Aktionen hängen von der Rolle des angemeldeten Benutzers ab (Kontrollkästchen in Verwalten > Verwaltungsteam). Rollen sind auf einer Person kombinierbar.

| Rolle | Zugriff |
| --- | --- |
| **Repanier-Administrator** | Die gesamte Repanier-Administration, einschließlich Verwaltungsteam und Konfiguration — außer Duplikatprüfung und Produkt-Aliase (nur Django-Superuser) und Bankkonto (siehe unten). |
| **Zahlungsverwalter** | Abrechnung, Kasse, Bankbewegungen, Buchhaltungsexporte, Konfiguration (außer Bankkonto). |
| **Angebotsverwalter** | Angebotvorbereitung, Bestellverfolgung, Kasse, Duplikatbericht, Konfiguration (außer Bankkonto). |
| **Produktkatalog-Verwalter** | Nur Produzenten, Produkte und deren Bezeichnungen (Produktionsmodus, Abteilung), plus Duplikatbericht. |

Hinweise:

- Verwaltungsteam: Die Liste bleibt für das gesamte Verwaltungsteam lesbar; nur der Repanier-Administrator darf sie bearbeiten.
- Duplikatprüfung und Produkt-Aliase: nur Django-Superuser (in Entwicklung). Der Bericht „Duplikate suchen" bleibt für alle obigen Rollen offen.
- Bankkonto: wird in der Konfiguration schreibgeschützt angezeigt; wird nur über REPANIER_SETTINGS_BANK_ACCOUNT in der .ini-Datei des Standorts gesetzt, dann Neustart des Servers.
- Alle Mitglieder des Verwaltungsteams haben außerdem CMS-Zugang (Seiten, Menüs, Inhalte): keine separate Webmaster-Rolle nötig. Der Django-Superuser hat Zugriff auf alles.
## Dashboard

Das Dashboard gibt einen schnellen Überblick über die Gruppe: Prioritätswarnungen, Finanzen, Mitglieder und Gruppendynamik. Jede Karte verlinkt zu einer gezielten Liste oder Ansicht.

> **Beispiel:** vor einer Verteilung öffnen Sie das Dashboard, um zu prüfen, ob Mitglieder im Minus sind, Mitgliedsbeiträge abgelaufen sind oder eine Permanenz noch abgerechnet werden muss.

### Finanzzahlen richtig lesen

Die zuverlässigste Momentaufnahme entsteht zum **gleichen Stichtag**: nach der Abrechnung, wenn alle Bankbewegungen bis zu diesem Datum erfasst sind. Noch nicht abgerechnete Einkäufe sind „offen“ (zukünftig) und gehören nicht zu dieser Momentaufnahme.

| Indikator | Was er bedeutet | Was zu prüfen ist |
| --- | --- | --- |
| **Bank-Saldo (Anker)** | Zuletzt in Repanier erfasster Bank-Gesamtbetrag zum Stichtag. | Bankreferenzpunkt. Alle Bankbewegungen müssen bis zu diesem Datum erfasst sein. |
| **Summe der Mitgliedersalden** | Summe der Salden aller Mitglieder (ohne die Gruppe). | Positiv = die Gruppe schuldet diesen Betrag dem Mitglied. Negativ = das Mitglied schuldet diesen Betrag der Gruppe. |
| **Geschätzter Gruppenbetrag (Vereinbarung)** | Bank-Saldo (Anker) − Summe der Mitgliedersalden. | Referenzvereinbarung der Gruppe bei konsequenter Anwendung derselben Stichtagsregel. Kein automatisch zu verteilender Betrag. |
| **Vorsichtige Prognose nach Abrechnung** | Geschätzter Gruppenbetrag minus noch nicht abgerechnete Verbrauchereinkäufe. | Vorsichtiger Referenzwert: berücksichtigt bereits bestellte, aber noch nicht abgerechnete Einkäufe. |

> **Wichtig:** immer denselben Stichtag verwenden (nach Abrechnung, Bank erfasst). Nicht abgerechnete Einkäufe getrennt betrachten. Bei Abweichungen Bank, Mitgliedersalden und Produzentenzahlungen prüfen. Dieser Referenzwert zeigt auch den Spielraum der Gruppe für gemeinsame Ausgaben (Website, Raum, Unvorhergesehenes, Feste usw.) und beruht auf dem Vertrauen der Gruppe in den Schatzmeister und in Repanier (Entlastung).

### Hinweise und Bestellungen

Das Dashboard zeigt auch einen Abschnitt **Bestellungen**:

| Indikator | Bedeutung | Zu prüfen |
| --- | --- | --- |
| **Preisabweichungen zur Prüfung** | Aktive Produkte, deren Katalogpreis vom zuletzt abgerechneten Preis abweicht. | Gefilterte Liste öffnen, Preis prüfen und **Anwenden** klicken, wenn der neue Preis der Katalogpreis werden soll. |
| **Nie verkaufte Produkte** | Aktive Produkte, die in keiner gesendeten/abgerechneten/archivierten Permanenz verkauft wurden. | Prüfen, ob sie im Angebot bleiben, korrigiert oder deaktiviert werden sollen. |

## Konfiguration

Menü: **Verwalten > Parameter... > Konfiguration**. Dies ist die zentrale Einstellung der Gruppe.

| Bereich | Was eingestellt wird | Konkretes Beispiel |
| --- | --- | --- |
| Allgemein | Gruppenname, E-Mail, angezeigtes Label, Startseite. | Name: *Nachbarschafts-GASAP*; E-Mail: *<contact@gasap.be>*. |
| Betriebsmodus & progressive Optionen | Buchhaltungsmodus, Gruppen, Warenkorb-Abrechnung, Pfand, mobile Vorbereitung. | Pfand aktivieren, wenn Sie Rückgabeflaschen verwalten. |
| Bestellungen und Teilnahme | Anonyme Anzeige, Wer-ist-wer, Teilnahme, automatischer Schluss, Erinnerung, Registrierungstext. | Automatischer Schluss Dienstag 20:00 mit Erinnerung 24 h vorher. |
| Mitgliedsbeitrag | Betrag, Dauer, Datum des verpflichtenden Mitgliedsbeitrags. | 20 € für 12 Monate, verpflichtend ab 01.01.2027. |
| Zahlungen und Abrechnung | Bankkonto, Währung, USt-IdNr. | IBAN der Gruppe und EUR. |
| Öffnungs-/Bestell-E-Mails | E-Mail-Vorlagen an Mitglieder, Erzeuger und Team. | "Bitte Pfand zurückbringen" zur Öffnungs-E-Mail hinzufügen. |

> **Verpflichtender Mitgliedsbeitrag:** Am gewählten Datum werden aktive Mitglieder, die den Beitrag schulden, bei der ersten relevanten Abrechnung berechnet, auch wenn sie keine Bestellung aufgegeben haben. Beispiel: Ein Jahresbeitrag ab 01.01.2027 wird bei der ersten Abrechnung ab diesem Datum angewendet.

## Parameter

Menü: **Verwalten > Parameter...**. Diese Listen strukturieren den Alltag.

| Element | Nutzen | Beispiel |
| --- | --- | --- |
| Aufgaben | Permanenz-Rollen, die unter Mitgliedern verteilt werden. | Empfang, Vorbereitung, Verteilung, Aufräumen. |
| Labels | Produktionsarten oder Labels auf Produkten. | Bio, lokal, fairer Handel. |
| Abteilungen | Produktklassifikation zur Erleichterung von Bestellung und Vorbereitung. | Obst & Gemüse, Bäckerei, Trockenwaren. |
| Lieferpunkte | Abhol-/Lieferorte oder Gruppen, je nach Konfiguration. | Nachbarschaftshaus, Schule, Dienstag-Depot. |
| E-Mail-Protokoll | Technische Historie der von Repanier gesendeten E-Mails. | Prüfen, ob die Öffnungs-E-Mail an ein Mitglied gesendet wurde. |

## Verwaltungsteam

Menü: **Verwalten > Verwaltungsteam**. Erstellen Sie Koordinator-Konten, weisen Sie Rechte zu (Repanier-Administrator, Zahlungsverwalter, Angebotsverwalter, Produktkatalog-Verwalter, sonstige Verantwortung) und geben Sie an, wer kontaktiert werden kann. Das Bearbeiten dieser Liste ist dem Repanier-Administrator vorbehalten.

> **Beispiel:** Konto "Kasse Dienstag" mit Bestellverwaltungszugang für die Person anlegen, die Mitglieder empfängt und Pfandrückgaben erfasst.

## Kunden und Gruppen

Menüs: **Verwalten > Kunden** und ggf. **Gruppen**.

### Mitgliederprofil

- **Identität und Kontakt**: Name, E-Mail, Telefon, kurzer Warenkorbname.
- **Bestellzugang**: Bestellmöglichkeit aktivieren oder deaktivieren.
- **Teilnahme**: Nachverfolgung von Aufgaben/Permanenzen gemäß Ihrer Organisation.
- **Saldo und Mitgliedsbeitrag**: sichtbar je nach Buchhaltungsmodus.

### Beispiele

- **Neues Mitglied:** Profil anlegen, E-Mail prüfen, kurzen Warenkorbname setzen, dann Bestellen aktivieren.
- **Inaktives Mitglied:** Bestellen deaktivieren statt Profil löschen, um Historie zu behalten.
- **Gruppe:** Gruppe für gemeinsame Lieferung oder Sammelbestellung mit passendem Lieferpunkt nutzen.

### Gruppenverwaltung

Gruppen organisieren Mitglieder, die gemeinsam bestellen oder beliefert werden. Je nach Konfiguration kann eine Gruppe auch mit einem Lieferpunkt verknüpft sein.

| Aktion | Warum | Beispiel |
| --- | --- | --- |
| Gruppe anlegen | Mitglieder mit gemeinsamer Organisation zusammenfassen. | Gruppe "Schulzentrum" für Familien, die Körbe an der Schule abholen. |
| Gruppe aktivieren/deaktivieren | Historie behalten, während Nutzung vorübergehend stoppt. | Abholpunkt deaktivieren, der im Sommer nicht genutzt wird. |
| Mitglieder zuordnen | Mitglieder der richtigen Liefer-/Bestellgruppe zuordnen. | Marie und Paul gehören zur Gruppe "Nachbarschaftshaus". |
| Verantwortliche / Lieferinfo festlegen | Angeben, wer Informationen erhält und wie die Lieferung organisiert ist. | Der Gruppenverantwortliche erhält die Bestellübersicht des Abholpunkts. |

### Verwaltung der Lieferpunkte

Lieferpunkte werden genutzt, wenn eine Permanenz mit Abhol- oder Lieferorten arbeitet. Sie helfen, Vorbereitung und Verteilung nach Ort zu organisieren.

- **Funktion aktivieren:** In *Konfiguration* Gruppen/Lieferpunkte aktivieren, wenn Ihre Organisation dies benötigt.
- **Punkte anlegen oder prüfen:** Menü **Verwalten > Parameter... > Lieferpunkte**.
- **Bei Bedarf Gruppe verknüpfen:** Ein Lieferpunkt kann zur Vereinfachung mit einer Gruppe verbunden werden. Ein mit einer Gruppe verknüpfter Lieferpunkt ist den Mitgliedern dieser Gruppe vorbehalten.
- **Öffentlicher Punkt « À confirmer »:** Wenn eine Permanenz Lieferpunkte nutzt, stellt Repanier sicher, dass mindestens ein öffentlicher Lieferpunkt (ohne Gruppe) für Nicht-Gruppenmitglieder verfügbar bleibt. Fehlt ein öffentlicher Punkt, wird « À confirmer » automatisch hinzugefügt.
- **In Permanenzen nutzen:** Wenn eine Permanenz Lieferpunkte nutzt, wählen Mitglieder ihren Punkt nach den festgelegten Regeln (auf dem Bestellbildschirm oder in „Mein Warenkorb“).

> **Beispiel:** Ihre Gruppe verteilt dienstags im "Nachbarschaftshaus" und donnerstags in der "Schule". Sie legen zwei Lieferpunkte an. Für die betreffenden Permanenzen werden Bestellungen nach Lieferpunkt vorbereitet und verfolgt, wodurch Körbe nicht vermischt werden.

## Repanier-Pass

Der **Repanier-Pass** ermöglicht es einem Mitglied der Repanier-Seitenfamilie, sich einfacher auf einer anderen Seite derselben Familie anzumelden, ohne alles neu anzulegen. Nützlich, wenn ein Mitglied in mehreren Gruppen mit Repanier teilnimmt.

### Wozu dient er?

- **Zugang vereinfachen:** Ein auf seiner Heimatseite bekanntes Mitglied kann per Pass auf eine andere Familienseite zugreifen.
- **Doppeleingaben vermeiden:** Die Heimatseite kann notwendige Profilinformationen gemäß Passregeln übermitteln.
- **Mitglieder einer anderen Gruppe leichter aufnehmen:** Eine Gruppe kann per Pass ankommende Mitglieder akzeptieren.

### Die Option "Mitglieder akzeptieren, die mit dem Repanier-Pass ankommen"

Diese Einstellung befindet sich im Formular **Gruppe**. Sie bestimmt, ob eine Gruppe Mitglieder akzeptiert, die per Repanier-Pass von einer anderen Familienseite ankommen.

| Auswahl | Wirkung | Beispiel |
| --- | --- | --- |
| Option aktiviert | Die Gruppe akzeptiert per Pass ankommende Mitglieder. Ein per Pass erkanntes Mitglied kann entsprechend der Heimat-/Spiegelgruppen-Konfiguration in dieser Gruppe platziert werden. | Die Gruppe "GasAth-Mitglieder" akzeptiert Mitglieder von einer anderen Repanier-Familienseite. |
| Option deaktiviert | Die Gruppe akzeptiert diese Pass-Ankünfte nicht automatisch. | Eine interne oder temporäre Gruppe möchte keine Mitglieder per Pass aufnehmen. |

### Zu erwartende Auswirkungen

- **Mitgliederaufnahme:** Aktivieren ermöglicht einer Gruppe, Einstiegspunkt für Mitglieder einer anderen Repanier-Seite zu sein.
- **Interne Organisation:** Prüfen, ob die gewählte Gruppe zum erwarteten Publikum passt.
- **Administrative Nachverfolgung:** Wie bei jedem neuen Mitglied Kontaktdaten, Bestellrechte und Zuordnung zur richtigen Gruppe/zum richtigen Lieferpunkt prüfen.

### Konfiguration

1. Gehen Sie zu **Verwalten > Gruppen** (wenn Gruppen aktiviert sind).
2. Öffnen Sie die Gruppe, die Pass-Mitglieder aufnehmen soll.
3. Aktivieren Sie **Mitglieder akzeptieren, die mit dem Repanier-Pass ankommen**.
4. Speichern.
5. Mit einem betroffenen Mitglied testen: Die Pass-Anmeldung sollte zur erwarteten Seite/Gruppe führen.

> **Beispiel:** Ein Mitglied von "Site A" nimmt gelegentlich an "Site B" teil. Wenn "Site B" eine Spiegelgruppe hat, die Pass-Mitglieder akzeptiert, kann sich das Mitglied einfacher anmelden und der erwarteten Gruppe zugeordnet werden, ohne das ganze Profil manuell neu anzulegen.

> **Guter Reflex:** Aktivieren Sie diese Option nur für Gruppen, die diese Mitglieder aufnehmen sollen. Prüfen Sie bei der ersten Ankunft Bestellrechte und Kontaktdaten.

## Erzeuger

Menü: **Verwalten > Erzeuger**. Jeder Erzeuger bündelt seine Produkte, Bedingungen und Rechnungen.

| Feld / Option | Wozu | Beispiel |
| --- | --- | --- |
| Profil und Beschreibung | Den Erzeuger den Mitgliedern vorstellen. | "Obsthof — Äpfel, Saft und Kompott". |
| Aktiv / inaktiv | Einen Erzeuger ausblenden, der vorübergehend nicht liefert. | Gemüsebauer im Winter deaktivieren. |
| Rechnung pro Warenkorb | Vorbereitung/Abrechnung pro Mitglied für manche Erzeuger erleichtern. | Bäckerei: einen Beutel pro Mitglied statt pro Produkt vorbereiten. |
| Kontaktdaten | Erzeuger bei Anpassung schnell kontaktieren. | Telefonnummer anrufen, wenn gelieferte Menge abweicht. |

## Produkte und Produkttypen

Menü: **Verwalten > Produkte**. Der Produktkatalog ist die Basis für Angebote. In einer Permanenz werden diese Produkte dann den Mitgliedern angeboten.

### Häufige Produkttypen

| Typ | Wann verwenden | Beispiel |
| --- | --- | --- |
| Stück | Produkt pro Einheit verkauft. | Ein Baguette, ein Marmeladenglas, eine Seife. |
| Kg | Produkt nach Gewicht verkauft. | Kartoffeln zu 2,80 €/kg, Käse nach Gewicht. |
| Stück pro kg | Pro Stück verkauft, aber nach tatsächlichem Gewicht abgerechnet. | Ein Huhn geschätzt 1,8 kg, abgerechnet nach tatsächlichem Liefergewicht. |
| Liter | Produkt nach Volumen verkauft. | Rohmilch zu 1,60 €/L. |
| Stück angezeigt pro kg / Liter | Preis wird pro kg oder Liter angezeigt, Bestellung erfolgt pro Stück. | Joghurt pro Becher verkauft, Preis pro kg zum Vergleich angezeigt. |
| Pfand / Rückgabe | Rückgabeverpackung, die mit einem Erzeuger verknüpft ist. | Glasflasche Pfand 0,50 €. |
| Mitgliedsbeitrag | Mitgliedsbeitrag der Gruppe. | Jahresbeitrag 20 €. |
| Transport- / Servicegebühr | Gebühr, die je nach Organisation zur Bestellung hinzugefügt wird. | Transportbeitrag 1,00 € pro Lieferung. |

### Praktische Hinweise

- **Preis und Bestand in Liste bearbeitbar:** In der Produktliste können Erzeugerpreis und Bestand direkt in der Zeile geändert werden (automatisch beim Ändern gespeichert). Kein globaler „Speichern“-Button.
- **Abweichung zum abgerechneten Preis:** Wenn der zuletzt abgerechnete Preis (gesendete/abgerechnete/archivierte Permanenz) vom Katalogpreis abweicht, zeigt die Liste die Abweichung und eine Schaltfläche **Anwenden**, um den Katalog zu aktualisieren. Diese Aktion ist explizit und ändert offene Angebote nicht.
- **Nie verkauft:** Die Angabe „Nie verkauft“ erscheint, wenn das Produkt in keiner gesendeten/abgerechneten/archivierten Permanenz verkauft wurde.
- **Vorschau „Für Mitglieder sichtbar“:** im Produktformular (Block Preis und Einheit) zeigt eine Vorschau den Produktnamen und die Mengenauswahl, die Mitglieder sehen. Sie aktualisiert sich automatisch bei Änderungen von Name, Preis, Einheit, Min./Schritt, Bestand usw. Für Pfand fällt keine MwSt. an (ausgeblendet).
- **Listenanzeige:** Ein Selektor ermöglicht die Anzahl der Produkte pro Seite zu wählen (25/50/100/200).
- **Dezimalstellen:** Erlaubte Mengen passen sich dem Produkttyp an. Beispiel: Ein kg-Produkt kann 1,250 kg akzeptieren; ein Stückprodukt wird in ganzen Einheiten angegeben.
- **Inaktives Produkt:** Deaktivieren Sie ein Saisonprodukt, statt es zu löschen.
- **Pfand:** Siehe den entsprechenden Abschnitt unten, da das Kassenverhalten speziell ist.

> **Beispiel:** Für Äpfel nach Gewicht wählen Sie *Kg*, Preis 2,80 €/kg, Mindestmenge 0,500 kg. Für einen Kuchen pro Stück wählen Sie *Stück*, Preis 8,50 €, Schritt 1.

## Permanenzen / Angebote

Menüs: **Verwalten > Angebote in Vorbereitung** und **Angebotshistorie**. Eine Permanenz ist ein Bestell-/Verteilungszeitraum.

### Lebenszyklus

| Phase | Was passiert | Beispiel |
| --- | --- | --- |
| In Vorbereitung | Permanenz anlegen, Erzeuger, Produkte, Daten und Nachrichten wählen. | Verteilung Dienstag, 12. Mai vorbereiten. |
| Offen | Mitglieder bestellen. | Bestellungen offen bis Sonntag 20:00. |
| Geschlossen / gesendet | Bestellungen für Vorbereitung eingefroren; tatsächliche Mengen werden angepasst. | Der Gemüsebauer lieferte nur 8 Salate statt 10. |
| Abgerechnet / archiviert | Rechnungen werden erzeugt und die Permanenz geht in die Historie. | Salden von Mitgliedern und Erzeugern werden aktualisiert. |

### Häufige Aktionen

- **Angebot duplizieren:** nützlich, um die Struktur von Woche zu Woche wiederzuverwenden.
- **Unvorhergesehenes hinzufügen:** vergessenes Produkt oder Last-Minute-Verkauf an der Kasse erfassen.
- **Als nicht geliefert markieren:** zeigt an, dass ein bestelltes Produkt nicht geliefert wurde, behält aber die Bestellspur.

### Bestellbestätigung

Wenn das Mitglied auf « Meinen Warenkorb bestätigen » klickt, speichert Repanier eine Bestätigung des Warenkorbs mit Zeitstempel, so wie er in diesem Moment war (technisch ein « Siegel »: dieser Begriff ist der Dokumentation vorbehalten, das Mitglied spricht vom bestätigten Warenkorb). Das ist der in Repanier einsehbare Nachweis — nicht die E-Mail. Die bestätigten Mengen bilden eine Untergrenze: Solange die Bestellungen offen sind, kann das Mitglied seine Mengen noch erhöhen, aber nicht mehr senken.

Eine Änderung des Warenkorbs durch das Mitglied (Mengen, Lieferort, Zeitfenster) hebt die Bestätigung der neuen Mengen auf — die zuvor bestätigten Mengen bleiben reserviert — und das Mitglied muss erneut bestätigen. Bei der Wiedereröffnung der Bestellungen bleiben die bestehenden Bestätigungen erhalten und werden im Namen des Verantwortlichen neu signiert, wenn sich der Inhalt geändert hat. Im Einkaufsbildschirm bestätigt jede Änderung eines Verantwortlichen die Bestätigung erneut (nach oben wie nach unten); das Kontrollkästchen « Diesen Warenkorb nach dem Speichern bestätigen » erlaubt auch, einen noch nicht bestätigten Warenkorb zu erzwingen.

Der Nachweis kann überall dort heruntergeladen werden, wo das Abzeichen « Warenkorb bestätigt am … » erscheint: Schaltfläche « Meine Bestätigung herunterladen (Excel) » im Bestätigungsfeld des Mitglieds und in seinem Bestellverlauf (auf einer Website ohne Bestätigungspflicht heisst die Schaltfläche « Meinen Warenkorb herunterladen (Excel) »). In der Administration sind der Bestätigungsstatus und der Fingerabdruck des Siegels im Navigationspfad des Einkaufsbildschirms sichtbar; jede Bestätigung wird protokolliert (Zeitstempel, Autor, Siegel, bestätigter Inhalt).

### Bestelllisten (xlsx)

Beim Abschluss der Bestellungen erzeugt Repanier einmalig die Excel-Bestelllisten (xlsx) der Dauerstellung. Sie bleiben verfügbar:

- über die Schaltfläche „Zugang zu den Vorbereitungslisten für meine Aufgabe“ in der Abschluss-Mail;
- auf der Bestelllistenseite der Dauerstellung (`/repanier/permanence/<id>/exports/`), vorbehalten für Mitglieder mit einer Aufgabe in dieser Dauerstellung und für das Koordinationsteam;
- unter dem Aufgabenwähler des Mitglieds auf der Aufgabenseite;
- über die mobile Vorbereitungsseite, nach dem Abschluss.

Der Download-Link ist **30 Tage** gültig und erfordert keine Anmeldung. Werden die Bestellungen wieder geöffnet oder die Dauerstellung storniert, wird die gespeicherte Liste nicht mehr ausgeliefert: sie wird beim nächsten Abschluss neu erzeugt.

### Besteller-Mails manuell erneut senden

Beim Abschluss erhält jeder Erzeuger der Dauerstellung automatisch eine Mail mit einer **Download-Schaltfläche** für sein Bestellblatt: keine Anlage mehr (leichtere Mails, bessere Zustellbarkeit), und das heruntergeladene Dokument ist immer aktuell, auf Anforderung neu erzeugt. Ist der Mailversand vorübergehend überlastet (Kontingent des Anbieters überschritten), werden die Mails aufbewahrt, aber verspätet zugestellt. Um nicht zu warten:

1. Öffnen Sie **Verwalten → Bericht / Listen**, wählen Sie die Dauerstellung (die Schaltfläche « Erzeuger-Mails » erscheint nur während des Abschlusses — Schritt 2 — oder sobald die Bestellungen geschlossen sind) und klicken Sie auf der Karte **Erzeuger-Bestellungen** auf **Erzeuger-Mails**: die Liste der Abschluss-Mails öffnet sich, bereits auf diese Dauerstellung gefiltert.
2. Jede Erzeugerzeile bietet eine **manuelle erneute Zustellung** an:
   - **Im Postfach öffnen**: Ihr Mailprogramm öffnet sich mit Empfänger, Betreff und bereits geschriebenem Nachrichtentext. Der Text erklärt dem Erzeuger, dass die Mail vorsorglich zugestellt wird und dass er später möglicherweise die ursprüngliche, identische Mail erhält, die er ignorieren kann;
   - **Die xlsx-Datei herunterladen**: das Bestellblatt des Erzeugers, auf Anforderung neu erzeugt. Die Mail des Erzeugers enthält diese Schaltfläche bereits; der Link ist 30 Tage gültig.

Der Zustellstatus jeder Mail (gesendet, zugestellt, Fehler...) ist in derselben Liste sichtbar.

### Verfolgung der Erzeuger-Downloads

Jeder Download eines Bestellblatts über den signierten Link wird erfasst:

- in **Angebote in Vorbereitung** erscheint neben dem Namen jedes Erzeugers, der sein Dokument bereits abgerufen hat, ein **grüner Punkt** (darauf zeigen für Datum und Uhrzeit). Ein fehlender Punkt markiert die zu erinnernden Erzeuger: dafür ist die manuelle erneute Zustellung oben da;
- im **Dashboard** zeigt die Karte "Downloads der Bestelllisten" nach Wochentag und 2-Stunden-Zeitfenster, wann jeder Erzeuger sein Bestellblatt erstmals heruntergeladen hat (rollierende 90 Tage). Ein Höhepunkt am späten Abend oder am Wochenende legt eine Verschiebung des Bestellschlusses nahe.

## Permanenzen zusammenführen

Zusammenführen ermöglicht, eine Quell-Permanenz in eine Ziel-Permanenz aufzunehmen. Es dient hauptsächlich dazu, **mehrere Angebote oder Lieferungen vor der eigentlichen Vorbereitung in einer Vorbereitungs-Permanenz zu bündeln**.

### Warum verwenden?

- **Bestellungen bündeln:** z. B. zwei kleine Permanenzen oder zwei gemeinsam vorzubereitende Lieferungen.
- **Vorbereitung vereinfachen:** eine Vorbereitungsliste, eine Kasse, eine Abrechnung.
- **Zeit sparen:** vermeiden, zwei getrennte Permanenzen zu bearbeiten, wenn die Verteilung gemeinsam ist.

### Wie funktioniert es?

1. Öffnen Sie die Ziel-Permanenz in **Angebote in Vorbereitung**.
2. Wählen Sie die Zusammenführungsaktion und die Quell-Permanenz.
3. Zusammenfassung prüfen und bestätigen.

| Situation | Ergebnis |
| --- | --- |
| Dasselbe Produkt existiert in beiden Permanenzen | Mengen werden in der Ziel-Permanenz addiert. |
| Ein Produkt existiert nur in der Quell-Permanenz | Es wird in die Ziel-Permanenz verschoben. |
| Beide Permanenzen haben Mitgliederbestellungen | Bestellungen werden in der Ziel-Permanenz gebündelt. |

### Wichtige Folgen

- **Die Quell-Permanenz wird nach erfolgreicher Zusammenführung entfernt.**
- **Die Zusammenführung ist vor der eigentlichen Vorbereitung vorgesehen.** Vorsichtig einsetzen.
- **Die Zusammenführung kann blockiert werden** bei inkompatiblen Daten: inkompatible Status, unterschiedliche Liefermodi, bereits abgerechnete/archivierte Permanenz, aufgeteilte Zahlungskette, Lieferpunkt-Konflikte usw.
- **Prüfen Sie nach der Zusammenführung immer das Ziel:** Erzeuger, Produkte, Mengen, Lieferpunkte und Summen.

> **Beispiel:** Sie haben versehentlich "Käselieferung Dienstag" und "Gemüselieferung Dienstag" angelegt. Sie können die zweite vor der Vorbereitung in die erste zusammenführen: Bestellungen und Mengen werden gebündelt, danach verwalten Sie nur noch eine Permanenz.

## Vorbereitung und Kasse

Die Kasse ist der Arbeitsbildschirm für eine geschlossene Permanenz. Hier erfasst das Team, was tatsächlich geliefert wurde, bereitet die Abrechnung vor und verwaltet Pfand.

### Kasse kennenlernen: Schritt für Schritt

1. **Betroffene Permanenz öffnen.** Aus der Historie oder Kasse die zu bearbeitende Permanenz wählen.
2. **Erzeuger im linken Bereich wählen.** Jede Erzeugerkarte zeigt nützliche Zähler (Produkte/Mitglieder und Pfand).
3. **Richtigen Modus öffnen.** Auf *Produkte* oder *Mitglieder* klicken, je nach Anzeige, oder auf *Pfand* für Rückgaben.
4. **Mengen prüfen.** Bestellung und tatsächliche Lieferung vergleichen.
5. **Passende Aktionen nutzen.**

 *Anpassen*: Menge oder Preis bei Bedarf korrigieren.

6. *Nicht geliefert*: Produkt nicht geliefert; abgerechnete Menge wird null, aber Bestellung bleibt zur Nachverfolgbarkeit sichtbar.
7. *Nicht zurückgegeben*: Pfand nicht zurückgegeben; gleiche Nachverfolgbarkeitslogik.
8. *Unvorhergesehenes hinzufügen*: nicht vorgesehenes Produkt erfassen.
9. **Summen prüfen.** Vor der Abrechnung Abweichungen, Pfand und Kommentare kontrollieren.

### Bildschirm verstehen

| Bereich | Rolle | Beispiel |
| --- | --- | --- |
| Linker Bereich | Liste der zu bearbeitenden Erzeuger mit Zählern und Schaltflächen. | "Käserei — Produkte (8) — Pfand (2)". |
| Rechter Bereich | Detail des gewählten Erzeugers: Produkte, Mitglieder oder Pfand. | Liste der Mitglieder, die Brot bestellt haben, zum Anpassen der Mengen. |
| Unabhängiges Scrollen | Hält die Erzeugerliste sichtbar, während das Detail gescrollt wird. | 20 Produktzeilen durchsuchen, ohne den gewählten Erzeuger zu verlieren. |

> **Vollständiges Beispiel:** Bei der Verteilung lieferte Erzeuger "Gemüsebauer" 9 Karottenbunde statt 10. In der Kasse öffnen Sie "Gemüsebauer", klicken auf *Produkte* und passen die abgerechnete Menge an. Kam ein Produkt gar nicht an, nutzen Sie *Nicht geliefert*: Das Mitglied wird nicht dafür berechnet, aber die ursprüngliche Bestellung bleibt sichtbar.

> **Menge oder Betrag ändern:** Bei einer Anpassung berechnet eine Mengenänderung automatisch den Betrag (Menge × Stückpreis). Bei Produkten nach Gewicht/Volumen (kg, l, Stück pro kg) berechnet eine Betragsänderung auch die Menge. Der Dreisatz ist nur verfügbar, wenn es mehr als eine Zeile gibt und alle Zeilen Gewichts-/Volumenprodukte sind. Solange die Anpassung nicht gespeichert ist, wird eine Warnmeldung angezeigt und der Rahmen wird gelb.

## Pfand / Rückgaben

Pfand ermöglicht die Verwaltung von Rückgabeverpackungen (Flaschen, Gläser, Kisten...) während der Verteilung. Ein Pfand ist mit einem **Erzeuger** und einem **Pfandwert** verknüpft.

### Pfand anlegen

1. Produkt beim betreffenden Erzeuger anlegen.
2. Typ **Pfand / Rückgabe** wählen.
3. Pfandwert als positiven Betrag eingeben. Beispiel: `0,50` € für eine Flasche.
4. Speichern. Dieses Produkt wird in der Kasse zur Erfassung von Rückgaben genutzt.

### Wie Rückgaben in der Kasse funktionieren

- Die Rückgabe erfolgt pro **Erzeuger**: Sie wird nicht mit einem bestimmten verkauften Produkt verknüpft.
- Die zurückgegebene Menge wird normal eingegeben. Beispiel: 2 Flaschen zurückgegeben.
- Der Pfandbetrag erscheint als **Abzug** auf der Mitgliederrechnung, damit die Erstattung verständlich ist.
- Wurde das Pfand nicht zurückgegeben, nutzen Sie **Nicht zurückgegeben**: Die Spur bleibt erhalten, ohne den Abzug abzurechnen.

### Beispiele

| Situation | Erfassung | Ergebnis |
| --- | --- | --- |
| Marie gibt 2 Flaschen zu 0,50 € zurück | Kasse > Erzeuger > Pfand > Flasche 0,50 € > Menge 2 | 1,00 € Abzug auf Maries Rechnung. |
| Paul sollte ein Glas zurückgeben, hat es aber nicht mitgebracht | *Nicht zurückgegeben* verwenden | Kein Abzug, aber die Situation bleibt nachvollziehbar. |
| Ein Erzeuger hat kein Pfandprodukt im Angebot | Die Kasse kann den benötigten Erzeuger/das Pfand während der Bearbeitung hinzufügen | Die Rückgabe kann erfasst werden, ohne die Verteilung zu blockieren. |

> **Merke:** Pfand sind keine wie andere bestellten Produkte. Sie dienen dazu, Rückgaben zu erfassen und die Rechnung für das Mitglied klar zu machen.

## Abrechnung und Abschluss

Die Abrechnung wandelt die validierte Vorbereitung in Rechnungen und Buchungsbewegungen um. Nehmen Sie sich vor der Abrechnung Zeit, die Kasse zu prüfen.

### Checkliste vor der Abrechnung

- Abgerechnete Mengen entsprechen den tatsächlichen Lieferungen.
- Fehlende Produkte sind als **Nicht geliefert** markiert.
- Nicht zurückgegebenes Pfand ist als **Nicht zurückgegeben** markiert.
- Unvorhergesehene Posten wurden beim richtigen Mitglied und Erzeuger erfasst.
- Eventuelle Mitgliedsbeiträge sind korrekt, auch bei verpflichtendem Mitgliedsbeitrag.

> **Beispiel:** Hat ein Mitglied 3 Käse bestellt, aber nur 2 erhalten, korrigieren Sie die abgerechnete Menge vor der Abrechnung. Sonst ist die Rechnung falsch und erfordert eine Korrektur.

## Bankbewegungen

Menü: **Verwalten > Bankbewegungen** (sichtbar je nach Buchhaltungsmodus). Dieser Bildschirm dient zur Erfassung von Zahlungen, Erstattungen, Korrekturen und anderen Kontobewegungen.

- **Zahlung eines Mitglieds:** Einzahlung erfassen, um das Saldo zu erhöhen.
- **Erstattung:** Ausgehende Bewegung mit klarer Notiz erfassen.
- **Kontrolle:** Prüfen, ob eine auf der Bank eingegangene Zahlung zum betreffenden Mitglied passt.

> **Beispiel:** Marie überweist 50 € auf das Gruppenkonto. Sie erfassen die Bewegung, damit ihr Saldo diese Zahlung widerspiegelt.

## Exporte

Menü: **Verwalten > Exporte**. Exporte liefern Excel-Dateien zur Vorbereitung, Kontrolle, Abrechnung oder Analyse. Verfügbare Exporte hängen von Buchhaltungsmodus und gewählten Filtern ab.

### Katalog / Angebot

| Export | Wozu | Beispiel |
| --- | --- | --- |
| Kundenpreise | Preisliste für Kunden für einen oder mehrere Erzeuger, optional auf eine Permanenz begrenzt. | Dem Koordinator die Preisliste des Bäckers für die Woche senden. |
| Angebot auf dem Bestellbildschirm | Export des Angebots, wie es für eine Permanenz vorgeschlagen wurde. | Eine Excel-Spur des für Mitglieder geöffneten Angebots behalten. |

### Vorbereitung / Bestellungen

| Export | Wozu | Beispiel |
| --- | --- | --- |
| Mitgliederbestellungen | Bestellungen pro Mitglied für eine Permanenz. | Körbe für die Verteilungsvorbereitung ausdrucken. |
| Erzeugerbestellungen | Bestellungen pro Erzeuger für eine Permanenz. | Dem Gemüsebauer die Zusammenfassung der bestellten Mengen senden. |
| Einkaufsliste (Permanenz) | Vorbereitungs-/Einkaufsliste in Excel bearbeitbar, dann vor Abrechnung wieder importierbar. | Gelieferte Mengen in Excel massenweise korrigieren und Datei erneut importieren. |

### Abrechnung / Buchhaltung

| Export | Wozu | Beispiel |
| --- | --- | --- |
| Mitgliederbericht | Vollständige Historie eines Mitglieds: Kontakt, Saldo, verbuchte Rechnungen, Details und laufende Posten. | Einem Mitglied antworten, das nach dem Detail seines Saldos fragt. |
| Erzeugerbericht | Vollständige Historie eines Erzeugers: Kontakt, Saldo, verbuchte Rechnungen, Verkäufe und laufende Posten. | Den einem Erzeuger geschuldeten Betrag über den Zeitraum prüfen. |
| Buchhaltungsbericht (Permanenz) | Kombinierter Bericht für eine abgerechnete Permanenz: Bank, Rechnungen, Bestand je nach Fall. | Den buchhalterischen Abschluss einer Permanenz kontrollieren. |

### Analyse / Kontrolle

| Export | Wozu | Beispiel |
| --- | --- | --- |
| Einkäufe pro Mitglied | Einkaufsanalyse pro Mitglied, mit Filtern Jahr/Permanenz/Erzeuger/Gruppe/Status. | Sehen, wie viel ein Mitglied im Jahr gekauft hat. |
| Einkäufe pro Erzeuger | Einkaufsanalyse pro Erzeuger, mit denselben Filtern. | Bei einem Erzeuger gekauftes Volumen über ein Quartal messen. |
| Vorbereitungsspur | Vorbereitungsereignisse und Pfandbelege, nützlich zur Kontrolle. | Herausfinden, wer eine Pfandrückgabe oder Anpassung erfasst hat. |

> **Tipp:** Beginnen Sie mit der Auswahl einer Permanenz oder eines Jahres und verfeinern Sie dann mit Filtern. Exporte zeigen an, welche Filter berücksichtigt und welche ignoriert werden.

## E-Mails, Vorlagen und Protokoll

### E-Mail-Protokoll: warum und wozu?

Das **E-Mail-Protokoll** (Parameter > E-Mail-Protokoll) hält eine technische Spur der von Repanier gesendeten E-Mails. Es dient dazu:

- **Einen Versand prüfen:** wissen, ob eine Öffnungs-, Bestell- oder Erinnerungs-E-Mail ausgegeben wurde.
- **Ein Problem diagnostizieren:** Wenn ein Mitglied sagt "Ich habe nichts erhalten", hilft das Protokoll, den Versand auf Repanier-Seite zu prüfen.
- **Eine Spur behalten:** nützlich für das Koordinationsteam, besonders bei Wechsel von Freiwilligen.

> **Beispiel:** Ein Mitglied hat die Öffnungs-E-Mail nicht erhalten. Sie prüfen das E-Mail-Protokoll: Ist die E-Mail vorhanden, liegt das Problem wahrscheinlich beim Postfach des Mitglieds (Spam, falsche Adresse); fehlt sie, prüfen Sie Konfiguration oder Auslöser.

### Eröffnungs-E-Mail: Wer erhält sie?

Die Eröffnungs-E-Mail einer Permanenz geht an **abonnierte** Mitglieder mit **Bestellrecht**, die nicht die Einkaufsgruppe vertreten, die den „**Leser**“-Filter bestehen (mindestens eine Eröffnungs-E-Mail in den letzten 180 Tagen geöffnet, oder Anmeldung in den letzten 60 Tagen, oder Beitritt in den letzten 90 Tagen, oder Aufgabe bei der Permanenz, oder eine Bestellung auf eine dieser Permanenzen) und die **keine Bestellung auf die Permanenz nach deren letzter Öffnung** haben: Wer bereits bestellt hat, hat das aktuelle Angebot schon gesehen. Bei einer Wiedereröffnung wird die «letzte Öffnung» neu gestempelt: Käufer des vorherigen Zyklus bestehen daher den Filter (Bestellungs-Ausnahme) und erhalten die E-Mail, um ihre Bestellung ändern zu können; nur Bestellungen nach der Wiedereröffnung werden ausgeschlossen.

Mehrere Permanenzen, die im selben Slot (8:00 / 17:00) geöffnet werden, werden **zu einer einzigen E-Mail pro Mitglied zusammengeführt** (ein Block pro Permanenz). Der verzögerte Versand läuft über die geplante Aufgabe `send_opening_mail_batch`.

> **Meldung eines Mitglieds („Ich erhalte die Eröffnungs-E-Mails nicht mehr“):** prüfen Sie zuerst das E-Mail-Protokoll, dann die Ausnahmen des Mitglieds (frische Anmeldung, frischer Beitritt, Aufgabe bei der Permanenz), **bevor** Sie das E-Mail-Abo ändern.

### Automatischer Bestellschluss und Erinnerung

Der automatische Schluss schließt Bestellungen zu einem geplanten Datum/Uhrzeit, ohne manuelles Eingreifen in letzter Minute. Er wird in **Konfiguration** eingestellt (automatische Schlusszeit und Erinnerungsverzögerung).

| Einstellung | Wirkung | Beispiel |
| --- | --- | --- |
| Automatische Schlusszeit | Die Permanenz schließt automatisch zur geplanten Zeit. | Schluss Dienstag 20:00: nach 20:00 können Mitglieder nicht mehr bestellen. |
| Stunden vor Schluss für Erinnerung | Repanier kann vor dem Schluss eine Erinnerung an betroffene Mitglieder senden. | Mit 24 h ist eine Erinnerung am Vortag für Mitglieder geplant, die noch nicht bestellt haben. |

**Auswirkung auf Öffnungs-E-Mail:** Wenn automatischer Schluss und Erinnerung aktiv sind, kann die Öffnungs-E-Mail das Schlussdatum (`{{ closing_datetime }}`) und einen Erinnerungslink/-button (`{{ reminder_link }}`) enthalten. Das Mitglied kann um Erinnerung bitten.

**Auswirkung auf Erinnerungs-E-Mail:** Die Erinnerung soll nützlich, aber nicht aufdringlich sein: Sie wird an Mitglieder gesendet, die vor dem Schluss noch nicht bestellt haben. Ein Mitglied, das bereits bestellt hat, muss nicht erinnert werden. Das vermeidet unnötige E-Mails und macht Erinnerungen wirksamer.

> **Beispiel:** Permanenz schließt Dienstag 20:00, Erinnerung 24 h vorher eingestellt. Montag 20:00 sendet Repanier eine Erinnerung an Mitglieder, die noch nicht bestellt haben. Marie, die bereits am Sonntag bestellt hat, erhält diese Erinnerung nicht.

### Tags in E-Mail-Vorlagen

E-Mail-Vorlagen werden in **Konfiguration** konfiguriert. Tags zwischen `{{ ... }}` werden beim Versand automatisch von Repanier ersetzt. Sie können sie im Text platzieren, um die Nachricht zu personalisieren. Für fortgeschrittene Fälle können Sie auch Bedingungen verwenden, z. B. ` if payment_needed ... endif `.


<!-- email-tag-docs:begin -->
#### Bestellöffnungs-E-Mail

| Tag | Was es anzeigt | Anwendungsbeispiel |
| --- | --- | --- |
| `{{ permanence_link }}` | Klickbarer Link zur Permanenz / Bestellung. | "Bestellungen für {{ permanence_link }} sind offen." |
| `{{ offer_description }}` | Angebotsbeschreibung/-nachricht der Permanenz. | Spezielle Nachricht anzeigen: "Achtung, Verteilung verschoben." |
| `{{ offer_detail }}` | Detail der angebotenen Produkte. | Produktliste unter der Öffnungsnachricht hinzufügen. |
| `{{ offer_recent_detail }}` | Neue Produkte oder aktuelle Elemente. | "Neu: {{ offer_recent_detail }}". |
| `{{ offer_producer }}` | Liste der Erzeuger im Angebot. | "Diese Woche: {{ offer_producer }}." |
| `{{ closing_datetime }}` | Automatisches Schlussdatum und -zeit, falls konfiguriert. | "Bestellen vor {{ closing_datetime }}." |
| `{{ exports_link }}` | Schaltfläche zum Öffnen der Vorbereitungslisten (xlsx). — erforderlich: wird automatisch wieder eingefügt, falls fehlt | Zu den Vorbereitungslisten: {{ exports_link }}. |
| `{{ reminder_link }}` | Link zur Aktivierung einer Erinnerung, wenn Erinnerungsfunktion aktiv ist. — erforderlich: wird automatisch wieder eingefügt, falls fehlt | "Erinnerung nötig? {{ reminder_link }}". |
| `{{ permanence_board_reminder }}` | Erinnerung an Aufgaben/Permanenzen, für die das Mitglied eingetragen ist. — erforderlich: wird automatisch wieder eingefügt, falls fehlt | Automatisch anzeigen "Sie sind für Empfang eingetragen". |
| `{{ signature }}` | Konfigurierte Team-/Koordinator-Signatur. — erforderlich: wird automatisch wieder eingefügt, falls fehlt | E-Mail mit {{ signature }} beenden. |

*Erforderliche Tags: `{{ exports_link }}`, `{{ reminder_link }}`, `{{ permanence_board_reminder }}`, `{{ signature }}`.*

#### Bestell- / Bestellstornierungs-E-Mail an Mitglied

| Tag | Was es anzeigt | Anwendungsbeispiel |
| --- | --- | --- |
| `{{ name }}` | Name des Mitglieds / langer Warenkorbname. | "Hallo {{ name }}," |
| `{{ basket_name }}` | Kurzer Warenkorbname. | "Ihr Warenkorb {{ basket_name }} ist registriert." |
| `{{ permanence_link }}` | Link zur betreffenden Permanenz. | "Ihre Bestellung für {{ permanence_link }}." |
| `{{ last_balance_link }}` | Link zur Historie/zum Saldo des Mitglieds. | "Detail ansehen: {{ last_balance_link }}." |
| `{{ order_amount }}` | Bestellbetrag. | "Bestellbetrag: {{ order_amount }}." |
| `{{ delivery_point }}` | Lieferpunkt, falls verwendet. | "Abholung: {{ delivery_point }}." |
| `{{ signature }}` | Team-Signatur. — erforderlich: wird automatisch wieder eingefügt, falls fehlt | E-Mail mit {{ signature }} beenden. |

*Erforderliche Tags: `{{ signature }}`.*

#### E-Mail an Erzeuger

| Tag | Was es anzeigt | Anwendungsbeispiel |
| --- | --- | --- |
| `{{ name }}` | Name des Erzeugers. | "Hallo {{ name }}," |
| `{{ permanence }}` | Name der Permanenz. | "Für {{ permanence }}..." |
| `{{ permanence_link }}` | Klickbarer Link zur Permanenz. | "Bestellung für {{ permanence_link }}." |
| `{{ order_empty }}` | Wahr, wenn keine Bestellung für diesen Erzeuger vorliegt. | Bedingung: "Keine Bestellung diese Woche" anzeigen, wenn leer. |
| `{{ duplicate }}` | Wahr, wenn die Bestellung doppelt geliefert wird. | Bedingung: warnen, dass ein Duplikat beigefügt ist. |
| `{{ order_download_link }}` | Schaltfläche zum Herunterladen des Bestellscheins des Erzeugers (xlsx). — erforderlich: wird automatisch wieder eingefügt, falls fehlt | Bestellschein herunterladen: {{ order_download_link }}. |
| `{{ signature }}` | Team-Signatur. — erforderlich: wird automatisch wieder eingefügt, falls fehlt | E-Mail mit {{ signature }} beenden. |

*Erforderliche Tags: `{{ order_download_link }}`, `{{ signature }}`.*

#### E-Mail an Vorbereitungsteam

| Tag | Was es anzeigt | Anwendungsbeispiel |
| --- | --- | --- |
| `{{ permanence_link }}` | Link zur betreffenden Permanenz. | "Vorbereitung für {{ permanence_link }}." |
| `{{ board_composition }}` | Zusammensetzung des eingetragenen Teams. | "Team: {{ board_composition }}." |
| `{{ permanence_board_reminder }}` | Erinnerung an Aufgaben/Permanenzen, für die das Mitglied eingetragen ist. — erforderlich: wird automatisch wieder eingefügt, falls fehlt | Automatisch anzeigen "Sie sind für Empfang eingetragen". |
| `{{ signature }}` | Team-Signatur. — erforderlich: wird automatisch wieder eingefügt, falls fehlt | E-Mail mit {{ signature }} beenden. |

*Erforderliche Tags: `{{ permanence_board_reminder }}`, `{{ signature }}`.*

**Veraltete Aliasse**: `{{ long_basket_name }}` → `{{ name }}`, `{{ short_basket_name }}` → `{{ basket_name }}`, `{{ board_composition_and_description }}` → `{{ board_composition }}`, `{{ long_profile_name }}` → `{{ name }}`. funktionieren weiterhin und werden beim Versand in den kanonischen Tag umgeschrieben

**Entfernte Tags**: `{{ last_balance }}`, `{{ on_hold_movement }}`, `{{ payment_needed }}`. in bestehenden Vorlagen noch akzeptiert, werden aber leer gerendert; im Admin-Vorschaufenster wird eine Warnung angezeigt
<!-- email-tag-docs:end -->

> **Guter Reflex:** Nach Änderung einer E-Mail-Vorlage mit kleiner Gruppe oder Test-Permanenz testen, bevor Sie wirklich senden.

## Umfragen / Entscheidungen

Menü: **Verwalten > Umfragen / Entscheidungen** (falls aktiviert). Dieses Werkzeug ermöglicht, Mitglieder zu befragen oder eine formelle Spur einer kollektiven Entscheidung zu behalten.

### Wozu dient es?

- **Umfrage:** Meinung der Mitglieder vor einer Wahl einholen.
- **Entscheidung:** Eine von der Gruppe validierte Wahl dokumentieren.

### Beispiele

| Bedarf | Nutzung | Erwartetes Ergebnis |
| --- | --- | --- |
| Neues Verteilungszeitfenster wählen | Umfrage mit mehreren Zeitoptionen erstellen. | Schnell die bevorzugte Option sehen. |
| Neuen Erzeuger validieren | Umfrage oder Entscheidung je nach Governance erstellen. | Klare Spur der Meinung oder Wahl der Gruppe behalten. |
| Über außergewöhnlichen Mitgliedsbeitrag entscheiden | Entscheidung und Modalitäten dokumentieren. | Koordinatoren wissen, was wann entschieden wurde. |

## Tipps und bewährte Vorgehensweisen

- **Vor Öffnung:** Erzeuger, Produkte, Preise, Bestand, Daten, Lieferpunkte und E-Mail-Text prüfen.
- **Während Bestellung:** große strukturelle Änderungen vermeiden; lieber Kassenanpassung oder unvorhergesehenen Posten nutzen.
- **Vor Abrechnung:** nicht geliefert, Pfand, Mitgliedsbeiträge, unvorhergesehene Posten und Summen prüfen.
- **Nachverfolgbarkeit:** "Nicht geliefert" oder "Nicht zurückgegeben" verwenden statt Zeile zu löschen; so bleibt die Historie des Bestellten erhalten.
- **Kommunikation:** E-Mail-Vorlagen testen und bei Zweifel das E-Mail-Protokoll prüfen.
- **Exporte:** als Kontrollmittel vor der Abrechnung nutzen, nicht nur danach.

> **Brauchen Sie Hilfe?** Suchen Sie Hilfe bei anderen Mitgliedern Ihrer Gruppe und machen Sie Verbesserungsvorschläge an Patrick Colmant ([<pcolmant@repanier.be>](mailto:<pcolmant@repanier.be>)).
