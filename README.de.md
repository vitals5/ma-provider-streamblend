# StreamBlend

[English](README.md) · [Testplan](docs/TEST.md) · [Änderungen](CHANGELOG.md)

StreamBlend mischt zwei bis vier Music-Assistant-Warteschlangen zu einer Live-Quelle.
Ein Hörbuch auf Kanal 1 kann so zusammen mit Musik auf Kanal 2 über einen Lautsprecher
oder eine Gruppe laufen. Beide Warteschlangen behalten ihre eigene Steuerung.

**Status** · [Version 0.4.0](https://github.com/vitals5/ma-provider-streamblend/releases/tag/v0.4.0) ist die erste öffentliche Version. In MA ist sie als Alpha gekennzeichnet.
Automatisiert getestet mit Music Assistant 2.11.1 und `2.12.0.dev2026121903` unter Python 3.14.
Das Projekt basiert auf der [offiziellen Community-Vorlage](https://github.com/music-assistant/community-provider-template).
Die Domain ist `streamblend`. Der Provider läuft im MA-Server und nutzt dessen NumPy und FFmpeg.

Bei bereits installierter Dev-App mit `@main` genügt ein Neustart. Prüfe danach die
[Autostart-Einstellung](#eingänge-mit-dem-mix-starten).

## Schnellstart mit der offiziellen Home-Assistant-Dev-App

Du kannst StreamBlend direkt aus GitHub laden. Als zweiten Weg gibt es unten die lokale Test-App.
**Verwende nur einen Testweg gleichzeitig.** Beide Testserver haben eigene Daten.

1. Öffne in Home Assistant das [offizielle Music-Assistant-App-Repository](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmusic-assistant%2Fhome-assistant-addon).
   Du kannst auch unter **Einstellungen → Apps → App installieren → ⋮ → Repositories**
   die URL `https://github.com/music-assistant/home-assistant-addon` hinzufügen.
2. Installiere **Music Assistant DEV SERVER**. Falls die experimentelle App fehlt,
   aktiviere im Benutzerprofil den erweiterten Modus und aktualisiere den App-Store.
3. Öffne die Konfiguration der Dev-App. Trage unter `provider_repo` genau
   `vitals5/ma-provider-streamblend@main` ein. Lasse `server_repo` und `frontend_repo`
   leer und den abgesicherten Modus aus. Speichere die Einstellungen.

   ```yaml
   log_level: info
   server_repo: ""
   frontend_repo: ""
   provider_repo: "vitals5/ma-provider-streamblend@main"
   safe_mode: false
   ```

4. Stoppe vor dem Start die normale Music-Assistant-App. Deaktiviere dort vorübergehend
   Watchdog und Autostart, damit sie dieselben Netzwerkports nicht erneut belegt.
   Starte **Music Assistant DEV SERVER**. Im Protokoll sollte
   `Provider repository fetched` mit der geladenen Commit-ID stehen.
5. Öffne die Weboberfläche der Dev-App, richte bei Bedarf das Administratorkonto ein
   und folge [Schritt 3 zur Einrichtung in Music Assistant](#3-streamblend-in-music-assistant-hinzufügen).
   Die Dev-App verwendet den mitgelieferten Nightly-Server. Bei jedem Neustart lädt
   sie den aktuellen Stand von `main`. Für einen festen Stand kannst du hinter dem
   `@` die vollständige Commit-ID angeben.
6. Stoppe nach dem Test die Dev-App und starte deine bisherige MA-App wieder.
   Stelle die bisherigen Watchdog- und Autostart-Einstellungen wieder her.

[Dokumentation der offiziellen Dev-App](https://github.com/music-assistant/home-assistant-addon/blob/main/music_assistant_dev/README.md)

## Alternative mit lokaler Test-App auf Home Assistant OS

**Für den ersten Test benötigst du die Datei `StreamBlend-HAOS-Test.zip`.** Sie enthält
eine lokale Home-Assistant-App mit dem offiziellen Music-Assistant-Server und StreamBlend.
Die App verwendet eigene Daten. Deine bisherige MA-Bibliothek, Konten und Einstellungen
werden weder übernommen noch ersetzt. StreamBlend ist noch nicht im Community-Katalog.
Die normale Music-Assistant-App kann dieses ZIP nicht direkt importieren.

### 1. Dateien auf Home Assistant kopieren

1. Entpacke `StreamBlend-HAOS-Test.zip` auf deinem Computer. Du erhältst den Ordner
   `streamblend_test`. Darin liegen `config.yaml`, `Dockerfile`, `DOCS.md`, `LICENSE`
   und der Unterordner `streamblend`.
2. Öffne in Home Assistant **Einstellungen → Apps → App installieren**. Installiere
   bei Bedarf **Samba share**. Lege in der Konfiguration einen Samba-Benutzernamen
   und ein Passwort fest, aktiviere die Freigabe `local_apps` und starte Samba.
3. Öffne im Windows-Explorer `\\homeassistant.local\local_apps` oder im Mac-Finder
   über **Gehe zu → Mit Server verbinden** die Adresse `smb://homeassistant.local/local_apps`.
   Ersetze bei Bedarf `homeassistant.local` durch die IP-Adresse deines Home Assistant.
   Melde dich mit den Samba-Zugangsdaten an. Bei älteren Versionen heißt die Freigabe
   `addons`. Die Freigabe `app_configs` ist für einen anderen Zweck bestimmt.
4. Kopiere den **gesamten Ordner** `streamblend_test` in die Freigabe.
   Prüfe anschließend diesen Pfad auf genau eine Ordnerebene.

   ```text
   local_apps/
   └── streamblend_test/
       ├── config.yaml
       ├── Dockerfile
       ├── DOCS.md
       ├── LICENSE
       └── streamblend/
           ├── manifest.json
           └── …
   ```

### 2. Test-App installieren und starten

1. Öffne **Einstellungen → Apps → App installieren → ⋮ → Nach Updates suchen**.
   Lade die Seite bei Bedarf neu. Unter **Lokale Apps** öffnest du
   **Music Assistant – StreamBlend Test** und klickst auf **Installieren**.
   Unterstützt werden 64-Bit-Systeme mit AMD64 oder ARM64. Der erste Download
   des Server-Images benötigt rund 750 MB und die Installation kann einige Minuten dauern.
2. **Vor dem Start** unter **Einstellungen → Apps** die normale Music-Assistant-App
   stoppen. Merke dir die bisherigen Schalter für Watchdog und automatischen Start
   und schalte beide während des Tests aus. Beide Server nutzen dieselben Ports.
   Die bisherige App bleibt installiert. Automationen mit MA können währenddessen ausfallen.
3. Starte **Music Assistant – StreamBlend Test** und öffne das **Protokoll**.
   Klicke auf **Weboberfläche öffnen** oder rufe im Heimnetz
   [Music Assistant auf Port 8095](http://homeassistant.local:8095) auf.
   Nutze bei Bedarf die IP-Adresse und ein privates Browserfenster.
   Richte beim ersten Start direkt das Administratorkonto der Testinstanz ein.
   Falls die Einrichtung abgelaufen ist, starte die Test-App neu.
4. Lass die vorhandene Home-Assistant-Integration unverändert. Für diesen Test
   steuerst du die Wiedergabe direkt in der Weboberfläche des Testservers.

### 3. StreamBlend in Music Assistant hinzufügen

1. Öffne **in Music Assistant** als Administrator **Einstellungen → Wiedergabegeräte →
   Wiedergabegeräte-Support** (englisch **Settings → Players → Player providers**).
2. Klicke auf **Unterstützung für Wiedergabegerät hinzufügen**, suche nach
   **StreamBlend** und füge den Anbieter einmal hinzu. Er ist ein Player-Provider.
   Die Live-Quelle erscheint automatisch. Ein zweiter Eintrag unter Plugins ist unnötig.
3. Prüfe in der Player-Auswahl, ob **StreamBlend Ch 1 (Primary)** und
   **StreamBlend Ch 2 (Background)** erscheinen. Für den ersten Test genügen die Vorgaben.
4. Richte auf dem Testserver deinen Lautsprecher und mindestens eine Musikquelle ein.
   Für eigene Dateien kannst du über Samba in `media` einen Ordner `StreamBlend`
   mit zwei eigenen Musikdateien anlegen. Füge in MA unter **Musikquellen** den Anbieter
   **Local files** mit dem Pfad `/media/StreamBlend` und dem Inhaltstyp Musik hinzu.
   Warte auf die Bibliothekssynchronisierung. Die Test-App liest `/media` nur lesend.
5. Wähle **zuerst den echten Lautsprecher** als aktiven Player. Öffne **Live Quellen**
   und starte **StreamBlend Mix Output**. Bei leeren Warteschlangen hörst du Stille.
   Wechsle dann in der Player-Auswahl zu Kanal 1 und starte die erste Datei.
   Wechsle zu Kanal 2 und starte die zweite Datei. Pausiere Kanal 1 zur Kontrolle.
   Die zweite Datei sollte weiterlaufen und nach kurzer Zeit lauter werden.

### Hilfe und Rückkehr zur normalen App

- **Lokale App fehlt** – Prüfe, ob `config.yaml` direkt unter `streamblend_test`
  liegt. Unter **Einstellungen → System → Protokolle → Supervisor** findest du Ladefehler.
- **Port belegt oder falsche Bibliothek** – Prüfe, ob die normale MA-App wirklich
  gestoppt ist. Öffne Port 8095 in einem neuen privaten Fenster.
- **StreamBlend fehlt** – Prüfe, ob die Test-App läuft und der Ordner mit
  `streamblend/manifest.json` beim Installieren vorhanden war. Nach Dateiänderungen
  die Test-App über ihr Menü neu bauen. Ein Neustart allein übernimmt keine neuen Dateien.
- **Kein Ton** – Prüfe zuerst die direkte Wiedergabe einer Datei auf dem Lautsprecher.
  Wähle dort den Mix erneut. Setze bei deaktiviertem Autostart die Eingänge von Hand fort.
  Lass bei moderater Lautsprecherlautstärke zunächst nur Kanal 1 mit einem hörbaren
  Musikstück mindestens 15 Sekunden laufen. Wähle beim Anbieter StreamBlend die
  Protokollstufe **Debug** und filtere das App-Protokoll nach `StreamBlend Mix Output`.
  Bei jedem neuen Abruf erscheint `opened`,
  nach fünf Sekunden die erste Pegelmeldung und danach nur noch ein Wechsel.
  - `signal` bedeutet, dass der Mixer in den letzten fünf Sekunden mindestens
    einen Spitzenwert über −60 dBFS an MA geliefert hat. Prüfe bei Stille denselben
    Mix auf einem zweiten Player und vergleiche die Wiedergabeprotokolle.
  - `near silence` bedeutet fast oder vollständig stille Audiodaten. Kontrolliere
    `muted`, `vol` und die verarbeitete Zeit `consumed` pro Kanal. Teste eine
    andere Datei auf demselben Eingang.
  - `closed` nennt die seit dem Laden verworfenen Ausgangsframes und Taktkorrekturen. Bei wiederholtem Öffnen und Schließen prüfe
    das MA-Protokoll auf Player- oder FFmpeg-Fehler.
- **Test beenden** – Stoppe die Test-App, starte die normale MA-App und stelle ihre
  ursprünglichen Watchdog- und Autostart-Einstellungen wieder her. Entferne bei Bedarf
  nur die Test-App und danach ihren Ordner aus `local_apps`.

Weitere Informationen findest du in den offiziellen Anleitungen für
[lokale Apps](https://contributors.home-assistant.io/apps/first-app/) und
[Samba share](https://github.com/home-assistant/apps/blob/master/samba/DOCS.md).

## Aus dem Quellcode starten

Für Home Assistant OS genügt das Test-ZIP. Um es selbst im Projektordner zu erzeugen,
verwende `python3 scripts/package_haos.py StreamBlend-HAOS-Test.zip`.

Öffne das Projekt im mitgelieferten Dev Container oder verwende unter Linux oder macOS
[uv](https://docs.astral.sh/uv/), Git, einen C/C++-Compiler und FFmpeg ab Version 8.
Der erste Start lädt den in `pyproject.toml` festgelegten Server und seine Abhängigkeiten.

```sh
uv sync --locked
scripts/run.sh
```

Der Befehl startet einen Entwicklungsserver mit eigenen Daten in `.data/`.
Öffne [Music Assistant](http://localhost:8095), lege beim ersten Start ein Konto an und
füge unter den Player-Providern **StreamBlend** hinzu. Änderungen der Kanalzahl oder der Namen
laden den Provider neu. Pegel, Timer und Absenkung kannst du während der Wiedergabe ändern.

## Ausgabeprotokoll einmal pro Lautsprecher festlegen

Wenn der Mix zuverlässig spielt, kannst du die bisherigen Einstellungen behalten.
Bleibt ein Lautsprecher stumm oder stockt die Wiedergabe, kannst du ein funktionierendes
Protokoll dauerhaft bevorzugen. Im Test mit 0.4.0 auf Home Assistant OS liefen Hörbuch und Musik auf einem
Bose SoundTouch über DLNA. Auch der Titelwechsel im Hintergrund wurde ausgelöst.
Über direktes AirPlay (RAOP) war der Mix mit 0.4.0 hörbar, stockte aber.
Nach der Rückkehr zu DLNA war die Wiedergabe wieder flüssig.
Bei 0.1.0 stockte der Ton über die Sendspin-Bridge. Der erneute Test dieser Route steht aus.

1. Öffne in Music Assistant **Einstellungen → Player** und wähle den echten Lautsprecher.
2. Suche unter **Protokolle** nach **Bevorzugtes Ausgabeprotokoll**
   (Preferred output protocol). Die Auswahl erscheint nur bei mehreren Ausgabemöglichkeiten.
3. Wähle das auf diesem Gerät getestete Protokoll, beim genannten Bose **DLNA**.
   Speichere die Einstellung.
4. Stoppe die laufende Ausgabe und starte **StreamBlend Mix Output** auf dem Lautsprecher
   erneut. Setze bei Bedarf die Eingänge fort.

Music Assistant berücksichtigt diese Wahl bei künftigen Starts für **alle Quellen auf
diesem Gerät**. Ist das Protokoll nicht verfügbar, kann MA ein anderes wählen. In einer
Gruppe hat das gemeinsame Protokoll Vorrang. Bei Stille oder Aussetzern kann MA eine
Verbindung weiterhin als verfügbar einstufen. Der Mixer selbst erhält keine Rückmeldung
darüber, was am Lautsprecher hörbar ist. Für die bisherige Auswahl stelle den vorherigen
Wert wieder ein, zum Beispiel **Automatisch**.

### AirPlay-Test auf dem Entwicklungszweig

Auf `main` ist **StreamBlend → Erweiterte Einstellungen anzeigen → Puffer für
AirPlay 1 (RAOP)** standardmäßig eingeschaltet. Version 0.4.0 enthält diese
Option noch nicht. Im letzten Bose-Test blieb die Ausgabe nach längerer Pause
stumm. Der Server lieferte in 35 Sekunden nur 28,42 Sekunden Mix. Die Korrektur
für kurz aufeinanderfolgende Verzögerungen muss am Gerät noch geprüft werden.

Bei direktem AirPlay 1 erhält der Sender zunächst 400 ms Stille. Das kann die
hörbare Reaktion um rund 400 ms verzögern. Stockt der Abruf kurz, bleiben bis zu
400 ms gemischter Ton verfügbar. Der Puffer muss vor dem Start nicht voll sein.
Gerät der gemeinsame Takt um bis zu 200 ms in Rückstand, liefert StreamBlend
bis zu vier bereits fällige 20-ms-Blöcke pro Durchlauf. Der Fortschritt des
Hörbuchs richtet sich weiterhin nach den tatsächlich gemischten Samples.
Bei längeren Unterbrechungen setzt der Takt neu an. DLNA, AirPlay 2 und die
Sendspin-Bridge bekommen keinen Vorlauf.

1. Starte den Mix auf dem Lautsprecher und lass ihn mindestens zwei Minuten laufen.
   Notiere bei Aussetzern die Uhrzeit und ob beide Kanäle gleichzeitig stocken.
2. **Stoppe die Ausgabe auf dem Lautsprecher.** Suche im normalen MA-Protokoll
   nach `StreamBlend AirPlay RAOP closed`. Bei mehreren Einträgen zeigt `duration`
   die Länge des jeweiligen Abrufs. `live` zählt den gelieferten Mix ohne Vorlauf.
3. Warte, bis MA die pausierten Eingänge freigegeben hat (standardmäßig nach
   30 Sekunden). Wähle auf demselben Lautsprecher den Mix erneut. Prüfe, ob beide
   Kanäle zu hören sind, und stoppe die Ausgabe für den zweiten Protokolleintrag.
4. Bei Stille oder Aussetzern hilft der Vergleich mit demselben Mix über DLNA.

| Wert im Protokoll | Bedeutung für diesen Abruf |
| --- | --- |
| `signal` | Dauer der gelieferten 20-ms-Blöcke mit einem Spitzenpegel über −60 dBFS. Bei `0.00s` kam nur Stille oder sehr leiser Ton bei MA an. |
| `max_gap_ms` | Längster Abstand zwischen zwei Lieferungen von StreamBlend an MA, einschließlich Wartezeiten beim Abnehmer |
| `dropped` | Wegen eines vollen Ausgangspuffers verworfene 20-ms-Frames |
| `flushed` | Bei einem Steuerbefehl oder Titelwechsel entfernte Frames |
| `clock_resets` | Anzahl der Neustarts des gemeinsamen Takts nach Verzögerungen |
| `input_empty_ms` | Fehlende Audiodaten je Eingang in Kanalreihenfolge, ohne Startwartezeit und Pause |

Diese Werte beschreiben die Datenlieferung innerhalb des Servers. Bei weiteren
Aussetzern kannst du für einen kurzen Vergleich den AirPlay-Anbieter auf **Debug**
stellen. Stelle danach die vorherige Protokollstufe wieder ein.

## Eingänge mit dem Mix starten

Auf `main` ist **Eingänge mit dem Mix starten** standardmäßig eingeschaltet.
Version 0.4.0 enthält diese Option noch nicht. Du findest sie unter **Einstellungen →
Wiedergabegeräte → Wiedergabegeräte-Support → StreamBlend**.

1. Wähle **StreamBlend Ch 1 (Primary)** und füge das Hörbuch zur Warteschlange hinzu.
2. Wähle **StreamBlend Ch 2 (Background)** und füge Musik zur Warteschlange hinzu.
   Probiere zunächst Lautstärke 40 für die Musik.
3. Wähle den echten Lautsprecher oder die Gruppe. Starte unter **Live Quellen** den
   **StreamBlend Mix Output**. Beide Kanäle beginnen automatisch.
4. Steuere Kapitel, Pause und Sprünge über Kanal 1. Die Lautstärke des Zielplayers
   regelt die gesamte Mischung.

Solange die Warteschlangen gefüllt sind, genügt künftig Schritt 3. Bei einer neuen
Auswahl des Mixes startet StreamBlend auch zuvor von Hand pausierte Kanäle. Leere und
bereits beendete Warteschlangen bleiben still. Laufende Kanäle spielen ohne Neustart
weiter. Das gilt auch, wenn ein Eingang den Mix auf dem Standardziel öffnet.
Möchtest du die Kanäle einzeln starten, schalte **Eingänge mit dem Mix starten** aus.

Ein zweiter Hörer ändert die Wiedergabe nicht. Sobald der letzte Hörer die Verbindung
trennt, stoppt der Takt. Verbindet sich der Lautsprecher in derselben MA-Sitzung
automatisch wieder, bleiben die Kanäle standardmäßig pausiert. Bei ausgeschalteter
Trennpause laufen zuvor aktive Eingänge dann von selbst weiter. Eine manuelle Pause
bleibt bei dieser Wiederverbindung erhalten. Stummschalten lässt die Position weiterlaufen.

Die Live-Quelle lässt sich weder auf einem eigenen Eingang noch über eine Gruppe mit
einem solchen Eingang wiedergeben. Für synchronisierte Lautsprecher verwende eine von
Music Assistant verwaltete Gruppe.

## Einmal einstellen und direkt vom Hörbuch starten

Öffne **Einstellungen → Wiedergabegeräte → Wiedergabegeräte-Support → StreamBlend**.
Wähle unter **Mix automatisch starten auf** einen freien Lautsprecher. Speichere und
starte das Hörbuch auf Kanal 1. Der Mix wird automatisch geöffnet. Starte die Musik auf
Kanal 2. Die Eingänge lassen sich unabhängig voneinander bedienen.

![Optionen mit Hörbuch und Musik sowie einem ausgewählten Demo-Lautsprecher](docs/einstellungen.png)

- **Manuell auswählen** ist voreingestellt. Wähle dafür am Lautsprecher unter
  **Live Quellen** den Eintrag **StreamBlend Mix Output**.
- Die Automatik startet nur, wenn niemand zuhört. Eine laufende oder pausierte
  Wiedergabe bleibt geschützt. Zum Übernehmen aktiviere unter **Erweiterte Einstellungen**
  die Option **Laufende Wiedergabe ersetzen**. Gruppenmitglieder werden nicht aus
  der Gruppe gelöst. Wähle direkt die Gruppe oder starte den Mix manuell.
- Bei belegtem oder unerreichbarem Ziel wartet der Eingang. Starte den Mix manuell
  oder drücke erneut auf Wiedergabe, sobald das Gerät frei ist. Ein Wechsel des
  Zielgeräts gilt ab dem nächsten Start. Alle Hörer teilen dieselbe Mischung.

![Live-Quelle StreamBlend Mix Output auf dem Demo-Player](docs/live-quelle.png)

## Voreinstellungen

Eine andere Vorlage wählen und speichern setzt einmalig die Pegel und die Absenkung.
Die Vorlage kann lauter werden. Stelle den Lautsprecher vorher leise.
Stummschaltung und Timer bleiben unverändert. Für eine erneute Anwendung der gleichen
Vorlage zunächst **Aktuelle Pegel behalten** speichern.

| Vorlage | Kanal 1 | Jeder Hintergrund | Absenkung |
| --- | ---: | ---: | ---: |
| Hörbuch und Musik | 100 | 40 | −12 dB |
| Hörbuch und Natur | 100 | 50 | −6 dB |
| Podcast und Musik | 100 | 35 | −18 dB |
| Freier Mix | 80 | 80 | Aus |
| Einschlafen | 80 | 30 | −8 dB |

Lautstärke und Stummschaltung speichert MA je Eingang. Bei **Hintergrund mit Kanal 1
pausieren** laufen beim Fortsetzen nur die dadurch pausierten Eingänge wieder an.
**Hintergrund am Ende von Kanal 1 stoppen** wartet nach dem natürlichen Ende drei
Sekunden auf einen Folgetitel. Deaktiviere für ein festes Ende Wiederholung und Autoplay.

Der **Einschlaftimer** zählt ab der ersten Wiedergabe mit Hörer, inklusive Pausen.
Die Einstellung gilt für jede Sitzung. Bei laufender Wiedergabe startet eine Änderung
der Dauer den Timer neu. Die letzte Trennung beendet den Countdown. Kurz vor Ablauf
wird die Mischung ausgeblendet. Danach pausieren alle Eingänge und der Mix endet auf
**allen** verbundenen Lautsprechern. Die Vorlage „Einschlafen“ aktiviert den Timer
nicht automatisch.

## Home Assistant

Verbinde die [Music-Assistant-Integration](https://www.home-assistant.io/integrations/music_assistant/)
mit dem Server, auf dem StreamBlend läuft. Wähle in StreamBlend einen Standardlautsprecher.
Lege in Home Assistant unter **Einstellungen → Automatisierungen & Szenen → Skripte**
ein neues Skript an und übernimm das [YAML-Beispiel](docs/home-assistant.yaml).
Ersetze beide Player-IDs an allen Stellen und die beiden Bibliotheks-URIs durch eigene
Werte. Das Skript ersetzt beide Warteschlangen. Es wartet bis zu 20 Sekunden auf die
Hörbuchwiedergabe und startet danach die Musik. Du kannst es einer Dashboard-Schaltfläche
oder einer Automation zuweisen.

## Einstellungen

| Schlüssel | Vorgabe | Wirkung |
| --- | --- | --- |
| `channel_count` | 2 | Anzahl der Eingänge von 2 bis 4 |
| `channel_names` | leer | Namen in Kanalreihenfolge, etwa `Hörbuch, Regen, , Wind`. Leere Felder behalten den Standardnamen. |
| `preset` | custom | Vorlage einmalig beim Wechsel anwenden |
| `target_player` | manual | Optionales Standardziel |
| `raop_preroll` | an | Vorlauf und Ausgleich kurzer Verzögerungen bei direktem AirPlay 1 |
| `auto_start_inputs` | an | Beim Start des Mixes gefüllte, nicht beendete Warteschlangen starten |
| `allow_takeover` | aus | Andere Wiedergabe auf dem Standardziel unterbrechen |
| `link_pause` | aus | Hintergrund mit Kanal 1 pausieren |
| `stop_background` | aus | Hintergrund nach dem Ende der ersten Warteschlange stoppen |
| `sleep_minutes` | 0 | 1 bis 480 Minuten, 0 schaltet den Timer aus |
| `fade_seconds` | 15 | 0 bis 120 Sekunden, 0 pausiert sofort |
| `ducking_enabled` | an | Kanal 1 senkt die übrigen Kanäle gemeinsam ab |
| `ducking_threshold_db` | −35 dBFS | RMS-Schwelle nach Lautstärke und Stummschaltung von Kanal 1 |
| `ducking_reduction_db` | −12 dB | Verbleibende Amplitude von etwa 25 % |
| `ducking_attack_ms` | 50 ms | Zeit bis zur vollen Absenkung |
| `ducking_hold_ms` | 400 ms | Haltezeit bei Sprechpausen |
| `ducking_release_ms` | 1000 ms | Zeit bis zur normalen Lautstärke |
| `pause_inputs_on_disconnect` | an | Bei Wiederverbindung in derselben Sitzung pausiert bleiben |

## Audiopfad

Der Provider kombiniert `PlayerProvider` und `AudioSourceMixin` nach dem
[Sendspin-Muster des verwendeten Servers](https://github.com/music-assistant/server/blob/2.12.0.dev2026121903/music_assistant/providers/sendspin/provider.py).
MA registriert für jedes `PlayerProtocol` einen Player mit Queue. Die Ausgabe ist eine
nicht exklusive `AudioSource` mit `ProviderFeature.AUDIO_SOURCE`.

- MA liefert 48 kHz Stereo als s16le. Pro Eingang begrenzen 15 Frames den aktiven
  Puffer auf 300 ms. Ein voller Puffer stoppt das Nachlesen. Fehlende Daten ergeben Stille.
- Ein gemeinsamer monotoner Takt verarbeitet alle 20 ms je 960 Stereo-Samplepaare in
  Float32. Die Verstärkung beträgt `(volume / 100) ** 2`. Das Ducking wird innerhalb des
  Frames interpoliert. Ein Stereo-Peak-Limiter begrenzt auf −0,5 dBFS vor der Ausgabe als s16le.
- Der Player zählt tatsächlich verbrauchte Samplepaare. MA berücksichtigt den
  Seek-Offset und die Abspielgeschwindigkeit. Bei Pause wird der aktive Puffer sofort
  geleert. Nur beim Fortsetzen desselben Decoders werden ungelesene Samples wieder
  eingesetzt. Stoppen, Titelwechsel und Seek verwerfen auch diesen Rest.
- Jeder Hörer puffert bis zu vier fertige Frames (80 ms), mit aktivem RAOP-Puffer
  bis zu 20 Frames (400 ms). Ein langsamer Hörer kann
  Frames verlieren. Puffer in MA, im Netzwerk und im Lautsprecher können die hörbare
  Reaktion verzögern. StreamBlend kann bereits übertragene Samples nicht zurückholen.

## Tests und Leistung

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run codespell
uv run python -m scripts.benchmark --channels 2 --seconds 60
uv run python -m scripts.benchmark --channels 4 --seconds 60
uv run python -m scripts.soak --hours 2
STREAMBLEND_SOAK_MINUTES=2 uv run pytest tests/test_soak.py --timeout=160
```

Die Integrationstests starten mit der offiziellen `mass`-Fixture einen lokalen MA-Server.
Die Hörbuchtests und der Test mit zwei Testtönen benötigen FFmpeg. Ohne FFmpeg markiert
pytest sie als übersprungen. Der Test mit zwei Tönen misst am Live-Ausgang 400 und 850 Hz.
Er prüft die Kapitelinformationen und vergleicht den Pegel der Musik während der Sprache
mit ihrem Pegel nach einer Pause.

Der Benchmark läuft mit vorberechneten Stereo-Eingängen, Ducking und einem Hörer.
Er zeigt die CPU-Zeit im Verhältnis zu einem Kern, die empfangenen Frames und die
Abweichung vom Sollzeitpunkt des letzten Frames. Der erste Frame wird sofort ausgegeben.
Decoder, Netzwerk und physische Player sind in dieser Messung nicht enthalten.

## Ergänzender Praxistest für Entwickler

1. Starte die beiden Benchmarks auf dem MA-Rechner. Für zwei Kanäle liegt das Ziel bei
   weniger als 5 % eines CPU-Kerns. Bei 60 Sekunden werden 3.000 Frames erwartet.
2. Öffne den Mix zunächst auf einem einzelnen Lautsprecher. Starte ein Hörbuch mit Kapiteln
   und Musik auf getrennten Eingängen. Prüfe, ob die Musik in kurzen Sprechpausen leise bleibt.
3. Pausiere das Hörbuch zehn Sekunden lang. Die Position auf Kanal 1 muss stehen bleiben,
   während die Musik weiterläuft. Setze das Hörbuch fort und springe 30 Sekunden zurück.
   Vergleiche die angezeigte Position mit dem gehörten Abschnitt.
4. Öffne den Mix auf einem zweiten Ziel. Beende die Ausgabe auf dem ersten Ziel.
   Die Wiedergabe auf dem zweiten Ziel muss weiterlaufen. Beende auch dort den Mix.
   Sobald MA den letzten Stream geschlossen hat, müssen beide Eingänge pausieren.
5. Wähle den Mix erneut. Bei aktiviertem Autostart müssen beide Eingänge weiterlaufen.
   Schalte den Autostart aus und wiederhole den Test mit aktivierter Trennpause.
   Beide Eingänge müssen jetzt pausiert bleiben.
6. Wiederhole die Prüfung bei Bedarf mit deiner Lautsprechergruppe. Halte die MA-Version,
   das Protokoll, die CPU und die beobachtete Verzögerung fest. Die hörbare Verzögerung
   kann je nach Ausgabegerät höher sein als die Reaktionszeit des Mixers.

Der Befehl `scripts.soak` simuliert zwei Stunden beschleunigt im Speicher. Für zwei Stunden
in Echtzeit mit MA und FFmpeg setze `STREAMBLEND_SOAK_MINUTES=120` und `--timeout=7300`.
Ein Lautsprecher ist an diesen Messungen nicht beteiligt.

## Veröffentlichung

Das GitHub-Repository heißt `vitals5/ma-provider-streamblend`. Die CI prüft den
Ordner `streamblend/`. Dieses Quellpaket ist für den lokalen Entwicklungsserver vorgesehen.
Für die Aufnahme gelten die [Regeln des Community-Katalogs](https://github.com/music-assistant/community-catalog/blob/main/MAINTAINING.md#what-a-provider-needs).

Lizenz · [Apache 2.0](LICENSE)
