# HZ-Shot

HZ-Shot ist ein Screenshot-Werkzeug für Linux mit X11. Es merkt sich den letzten Ausschnitt samt Position und Freistellmaske. So lässt sich dieselbe Stelle nach einer Änderung erneut aufnehmen.

Ein Klick auf das Symbol in der Systemleiste öffnet die Auswahl. Ziehe einen Rahmen auf und drücke **Enter**, um sofort aufzunehmen. Nach dem Loslassen hast du **5s** Zeit für Korrekturen. Bei einer gespeicherten Auswahl beginnt der Countdown direkt beim Öffnen.

## Voraussetzungen

- Linux mit X11, einem Bildschirm und 100% Skalierung
- D-Bus-Sitzung und Systemleiste mit Unterstützung für Tray-Symbole
- Python ab 3.9, PyQt5 mit SVG-Unterstützung, NumPy und SciPy

HZ-Shot wurde für Cinnamon entwickelt. Wayland und mehrere Bildschirme werden derzeit nicht unterstützt.

## Starten

Führe die Befehle im Projektordner aus. Unter Linux Mint oder Ubuntu kannst du die Bibliotheken über die Paketverwaltung installieren.

```bash
sudo apt install python3-pyqt5 libqt5svg5 python3-numpy python3-scipy
python3 hz_shot.py
```

Alternativ kannst du die Python-Pakete in einer virtuellen Umgebung installieren.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python hz_shot.py
```

Mit `--tray` startet HZ-Shot nur als Symbol. Mit `--repeat` öffnet es die letzte Auswahl zur Kontrolle. Weitere Aufrufe erreichen über D-Bus die bereits laufende Instanz.

## Menü und Autostart

`python3 install.py` erstellt einen Menüeintrag für den aktuellen Benutzer. Für einen zusätzlichen Start bei der Anmeldung verwende

```bash
python3 install.py --autostart
```

Die Einträge verweisen auf den Projektordner und den verwendeten Python-Interpreter. Verwende bei einer virtuellen Umgebung auch hier `.venv/bin/python`. Führe das Skript nach einem Umzug erneut aus.

Zum Entfernen der Einträge lösche die erzeugten Dateien `hz-shot.desktop`. Sie liegen standardmäßig in `~/.local/share/applications/` und bei aktiviertem Autostart in `~/.config/autostart/`. Das Skript gibt die tatsächlichen Pfade aus.

## Bedienung

| Aktion | Bedienung |
| --- | --- |
| Auswahl verschieben | Im Rahmen ziehen |
| Größe ändern | Eine Kante oder Ecke ziehen |
| Neu aufziehen | Außen ziehen oder Strg beim Ziehen halten |
| Quadrat | Shift beim Ziehen halten und erst nach der Maustaste loslassen |
| Lupe | L halten, mit dem Mausrad zwischen 4× und 20× zoomen |
| Sofort aufnehmen oder abbrechen | Enter oder Esc |
| Frühere Aufnahme kopieren | Rechtsklick auf das Symbol, **Gallery** öffnen und Bild anklicken |
| Aufnahme öffnen | In der **Gallery** oben den Bildbetrachter wählen und eine Vorschau doppelt anklicken |

Ein Doppelklick öffnet die Originaldatei und lässt beide Zwischenablagen unverändert. Beim ersten Mal ist der Systemstandard eingestellt. HZ-Shot merkt sich deine Wahl über Neustarts hinweg, ohne die Zuordnung für PNG-Dateien zu ändern. Unter **Anderes Programm …** kannst du eine ausführbare Datei auswählen. Ein Einzelklick kopiert nach Ablauf der Doppelklickzeit, **Enter** kopiert sofort.

Bei **feh** startet die Ansicht mit dem angeklickten Bild. Mit **←** und **→** blätterst du durch alle Bilder im selben Ordner, nach Änderungszeit sortiert wie in der Gallery.

Im Feld **Format** legen `4/3`, `16:9`, `1.5` oder `300 400` das Seitenverhältnis fest. Auch Dezimalkommas sind möglich. Mit `100px 200px` fixierst du die Größe auf `100px x 200px`. **Enter** bestätigt die Eingabe, **Frei** hebt die Bindung auf.

### Freistellen

- **F** öffnet das Lasso. Zeichne einen Umriss und lass die Maustaste los.
- **P** öffnet das Polygon mit automatischer Lupe. Setze Punkte per Klick. Die Rücktaste entfernt den letzten Punkt. Erst Doppelklick oder Enter schließt die Form und startet den Countdown. **W** blendet die Innenwinkel ein oder aus.
- **A** wählt nach einem Klick eine zusammenhängende Fläche ähnlicher Farbe aus. Mit **Strg + Klick** fügst du weitere Flächen hinzu, auch in anderen Farben. Solange du Strg hältst, pausiert der Countdown. Das Mausrad ändert nur die Farbtoleranz der zuletzt gewählten Fläche, mit Shift in feineren Schritten.
- **F im A-Modus** füllt die eingeschlossenen Flächen. Klicke zum Beispiel auf einen geschlossenen Fensterrahmen und drücke F, um den Inhalt samt abgerundeten Ecken aufzunehmen. Ein weiteres F zeigt wieder die reine Farbauswahl. Bei einer Lücke im Rahmen kannst du die Toleranz erhöhen oder mit Strg + Klick weitere Rahmenteile hinzufügen.
- **I** kehrt jede fertige Auswahl auf dem gesamten Bildschirm um. Klicke mit **A** auf einen gleichmäßigen Hintergrund und drücke **I**, um das Motiv freizustellen. Vollständig transparente Außenränder entfallen. Ein zweites **I** stellt die ursprüngliche Auswahl wieder her. Eine leere Maske löst keine Aufnahme aus.
- **R** wechselt zum umgebenden Rechteck.

Die PNG bleibt außerhalb der Kontur transparent. Waagerechte und senkrechte Polygonkanten schließen beide Endpunkte vollständig ein. Schräge Kanten und Freihandkonturen werden geglättet.

## Dateien und Zwischenablage

Die Bilder liegen unter `~/Bilder/HZ-Shot/`. Die letzte Auswahl wird in `~/.config/bereichshot/bereich.json` gespeichert. Bei gesetztem `XDG_CONFIG_HOME` liegt die Konfiguration dort.

**Strg+V** fügt das Bild in Anwendungen ein, die Bilddaten akzeptieren. **Mittelklick** fügt den Dateipfad über die X11-Primärauswahl als Text ein. Ein Zwischenablage-Manager, der beide Auswahlen synchronisiert, kann diese Trennung aufheben.

HZ-Shot ändert keine systemweiten Tastenkürzel. Die Belegung von Druck und Alt+Druck sowie der Speicherort für diese Aufnahmen hängen von der Desktop-Konfiguration ab.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Die Tests verwenden synthetische Bilddaten und benötigen keinen Zugriff auf den Desktop.
