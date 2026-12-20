# StreamBlend auf `main` · Praxistest

Halte MA-Version, StreamBlend-Commit, Gerät und Ausgabeprotokoll fest. Starte mit
geringer Lautsprecherlautstärke und möglichst kurzen Titeln. Zum Vergleich die direkte
Wiedergabe derselben Datei auf demselben Lautsprecher prüfen.

- [ ] **Bose über DLNA** als bevorzugtes Protokoll am Player einstellen. In StreamBlend
  das automatische Ziel wählen und die Vorlage **Hörbuch und Musik** speichern.
- [ ] **Eingänge mit dem Mix starten** · Ein Hörbuch auf Kanal 1 und eine Playlist auf
  Kanal 2 einreihen. Nur den Mix am Lautsprecher starten. Beide Kanäle müssen spielen.
  Musik pausieren und einen zweiten Hörer verbinden. Die Musik bleibt pausiert.
  Alle Hörer trennen und den Mix neu auswählen. Beide Kanäle müssen weiterlaufen.
  Mit ausgeschaltetem Autostart und aktiver Trennpause bleiben beide pausiert.
- [ ] **Start** · Bei freiem Lautsprecher das Hörbuch auf Kanal 1 starten.
  Der Player wechselt selbst zu StreamBlend Mix Output. Eine andere laufende
  Wiedergabe bleibt bei deaktivierter Übernahme unangetastet.
- [ ] **Titelwechsel** · Mindestens drei kurze Titel auf Kanal 2 einreihen.
  Beide Übergänge abwarten. Die Musik darf dabei kurz pausieren und muss weiterlaufen.
  Im Protokoll darf kein `does not support enqueueing` erscheinen.
- [ ] **Sprache** · Prüfen, ob die Musik bei Sprache leiser wird und in kurzen
  Sprechpausen leise bleibt. Absenkung ändern und speichern. Die Ausgabe bleibt aktiv.
- [ ] **Fortschritt** · Hörbuch pausieren, nach 10 Sekunden fortsetzen, 30 Sekunden
  zurückspringen, Kapitel wechseln und die gespeicherte Position beim Neustart prüfen.
- [ ] **Kopplung** · Hintergrund mit Kanal 1 pausieren. Einen manuell pausierten
  Hintergrund beim Start von Kanal 1 pausiert lassen. Letzten kurzen Titel auf Kanal 1
  mit deaktiviertem Autoplay und aktivem Hintergrundstopp auslaufen lassen.
- [ ] **Timer** · Eine Minute mit 10 Sekunden Ausblendzeit wählen. Beide Kanäle
  müssen pausieren und die Ausgabe muss enden. Danach wieder auf 0 stellen.
- [ ] **Verbindung** · Zweiten Hörer verbinden, ersten trennen, dann letzten trennen.
  Das Hörbuch darf ohne Hörer nicht weiterlaufen. Manuelle Pause vor erneutem Start prüfen.
- [ ] **Speichern** · Pegel und Stummschaltung ändern. Dev-App neu starten und vergleichen.
- [ ] **Ausgabe** · Sendspin und AirPlay getrennt testen. Bei Störungen zum funktionierenden
  Protokoll zurückkehren. Die globale Lautstärke dabei nicht erhöhen.
- [ ] **Direktes AirPlay 1** · Mindestens zwei Minuten über RAOP hören. Bei Aussetzern
  die Uhrzeit festhalten. Ausgabe stoppen, `StreamBlend AirPlay RAOP closed` prüfen und den
  Vergleich mit ausgeschaltetem Puffer wiederholen.
- [ ] **Längere Pause** · Den Mix nach Freigabe beider Eingänge erneut auf demselben
  Lautsprecher starten. Ton und Hörbuchposition prüfen. Nach dem Stoppen `duration`,
  `live`, `signal` und `clock_resets` mit der ersten Wiedergabe vergleichen.
- [ ] **Dauerbetrieb** · Zwei Stunden mit Buch und Playlist hören. Im HA-App-Monitor
  CPU und RAM vor, während und nach der Wiedergabe vergleichen. Die Werte der gesamten
  App enthalten auch Decoder und andere Anbieter.

Bei einem Fehler reichen Uhrzeit, letzter Bedienvorgang und anonymisierte Debug-Zeilen.
Keine vollständigen Protokolle, Medienadressen oder Zugangsdaten veröffentlichen.

## Maintainer release checklist

- [ ] Review the hardware results, privacy, CI and [catalog rules](https://github.com/music-assistant/.github/blob/main/COMMUNITY_CATALOG_RULES.md).
- [ ] Confirm the release commit, update the version and release notes if necessary.
- [ ] Publish a regular GitHub release with a matching semantic version tag, e.g.
  `v0.4.0`. Include tested versions and remaining device limitations.
- [ ] The owner or code owner submits the [official form](https://github.com/music-assistant/community-catalog/issues/new?template=submit-provider.yml)
  for `vitals5/ma-provider-streamblend`, folder `streamblend`. Leave the prefix empty
  and moving from the server unchecked. Confirm ownership and reading the rules personally.
- [ ] Review the checks on the issue and update the installation guide after acceptance.
