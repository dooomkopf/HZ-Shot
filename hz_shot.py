#!/usr/bin/python3
"""HZ-Shot für Cinnamon/X11. Aufnahme nach 5s, Enter sofort, Esc bricht ab."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys

from PyQt5.QtCore import QObject, QPoint, QRect, Qt, QTimer, QUrl, pyqtSlot
from PyQt5.QtDBus import QDBusConnection, QDBusMessage
from PyQt5.QtGui import QClipboard, QDesktopServices, QIcon
from PyQt5.QtWidgets import (QApplication, QDialog, QGridLayout, QLabel, QMenu,
                             QMessageBox, QPushButton, QSystemTrayIcon)

from gallery import Gallery
from selection import DELAY, Selection

FOLDER = Path.home() / "Bilder" / "HZ-Shot"
RESTART = 42
TRAY_DOUBLE_CLICK_MS = 180
STATE = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bereichshot" / "bereich.json"
SERVICE = "local.Bereichshot"
ICON = Path(__file__).resolve().with_name("bereichshot.svg")


def read_selection(size):
    try:
        data = json.loads(STATE.read_text())
        if data["screen"] == [size.width(), size.height()]:
            rect = QRect(*data["rect"])
            if rect.isValid() and QRect(QPoint(), size).contains(rect):
                if "mask" in data:
                    from shapes import Cutout
                    vertices = [QPoint(x, y) for x, y in data.get("vertices", [])]
                    return rect, Cutout.decode(data["mask"], rect, vertices)
                return rect, None
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        pass
    return QRect(), None


def remember(rect, size, mask=None):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    data = {"screen": [size.width(), size.height()], "rect": rect.getRect()}
    if mask is not None:
        data["mask"] = mask.encode()
        if mask.angles:
            data["vertices"] = [[pos.x(), pos.y()] for pos, _, _ in mask.angles]
    tmp.write_text(json.dumps(data) + "\n")
    tmp.replace(STATE)


def help_dialog():
    dialog = QDialog()
    dialog.setWindowTitle("HZ-Shot – Hilfe")
    dialog.setWindowIcon(QIcon(str(ICON)))
    dialog.setStyleSheet("""
        QDialog { background: #161a20; }
        QLabel { color: #eaf0f6; font-size: 14px; }
        QLabel#heading { color: #62f5a6; font-size: 17px; font-weight: bold; }
        QLabel#action { color: #b7c7d7; font-weight: bold; }
        QPushButton { color: white; background: #087447; border-radius: 6px;
                      padding: 8px 20px; font-size: 14px; }
        QPushButton:hover { background: #09623e; }
    """)
    grid = QGridLayout(dialog)
    grid.setContentsMargins(26, 22, 26, 20)
    grid.setHorizontalSpacing(24)
    grid.setVerticalSpacing(3 if QApplication.primaryScreen().availableGeometry().height() < 960 else 9)
    sections = [
        ("Aufnehmen", [
            ("Links- oder Mittelklick aufs Symbol", "Letzten Rahmen anzeigen oder neu aufziehen."),
            ("Im Rahmen ziehen", "Rahmen verschieben, Größe beibehalten."),
            ("Kante oder Ecke ziehen", "Beim Doppelpfeil links gedrückt halten und ziehen."),
            ("Außen ziehen oder Strg + Ziehen", "Neuen Bereich aufziehen."),
            ("Umschalt (Shift) + Ziehen", "Quadrat aufziehen. Zuerst die Maustaste loslassen."),
            ("Format · Seitenverhältnis", "4/3, 16:9, 1.5 oder 300 400. Enter bestätigt, Frei löst es."),
            ("100px 200px", "Größe fixieren. Außenklick setzt die linke obere Ecke."),
            ("L halten + Mausrad", "Lupe am Zielpixel einblenden und von 4× bis 20× zoomen."),
            ("Nach dem Loslassen", f"Der Countdown startet wieder bei {DELAY}s."),
            ("Enter  /  Esc", "Sofort aufnehmen  /  abbrechen."),
        ]),
        ("Freistellen mit transparentem Hintergrund", [
            ("F · Lasso", "Außerhalb des A-Modus einen Umriss ziehen und loslassen."),
            ("P · Polygon mit Lupe", "Mausrad zoomt. Rücktaste entfernt den letzten Punkt."),
            ("W · Innenwinkel", "Nach dem Schließen Winkel ein- oder ausblenden."),
            ("Polygon schließen", f"Doppelklick oder Enter startet den Countdown von {DELAY}s."),
            ("A · Automatik", "Fläche anklicken. Mausrad regelt die letzte Auswahl."),
            ("Strg + Klick im A-Modus", "Fläche hinzufügen. Strg hält den Countdown an."),
            ("F im A-Modus", "Geschlossene Flächen füllen. Erneut F hebt die Füllung auf."),
            ("I · Auswahl umkehren", "Bildschirm außerhalb der Auswahl nehmen. I schaltet zurück."),
            ("R · Rechteck", "Umgebendes Rechteck verwenden."),
        ]),
        ("Rechtsklick aufs Symbol", [
            ("Gallery", "Klick kopiert Bild und Pfad. Doppelklick öffnet im gewählten Betrachter."),
            ("Bilderordner", "~/Bilder/HZ-Shot/ öffnen."),
        ]),
        ("Einfügen nach Aufnahme oder Galerieauswahl", [
            ("Strg+V", "Bild einfügen, z. B. in Codex oder Claude Code."),
            ("Mittelklick im Terminal", "Dateipfad als Text einfügen."),
            ("Links + rechts gleichzeitig", "Entspricht bei aktivierter Emulation dem Mittelklick."),
        ]),
        ("Cinnamon-Tasten bei entsprechender Systemkonfiguration", [
            ("Druck  /  Alt+Druck", "Bildschirm  /  aktives Fenster speichern."),
            ("Umschalt+Druck", "Bereich auswählen und speichern."),
        ]),
    ]
    for heading, rows in sections:
        title = QLabel(heading)
        title.setObjectName("heading")
        title.setContentsMargins(0, 10 if grid.count() else 0, 0, 2)
        grid.addWidget(title, grid.rowCount(), 0, 1, 2)
        for action, description in rows:
            label = QLabel(action)
            label.setObjectName("action")
            row = grid.rowCount()
            grid.addWidget(label, row, 0)
            grid.addWidget(QLabel(description), row, 1)
    close = QPushButton("Schließen")
    close.clicked.connect(dialog.accept)
    grid.addWidget(close, grid.rowCount(), 0, 1, 2, Qt.AlignRight)
    return dialog


class Tool(QObject):
    def __init__(self):
        super().__init__()
        self.selection = None
        self.gallery = None
        self.double_click_interval = QApplication.doubleClickInterval()
        QApplication.setDoubleClickInterval(TRAY_DOUBLE_CLICK_MS)  # Rasche Wiederholungen im Tray einzeln erfassen.
        self.help_window = help_dialog()
        self.pending = False
        self.tray = QSystemTrayIcon(QIcon(str(ICON)), self)
        self.tray.setToolTip("HZ-Shot")
        self.menu = QMenu()
        self.menu.setStyleSheet("""
            QMenu { background-color: #161a20; color: #eaf0f6;
                    border: 1px solid #444d58; }
            QMenu::item:selected { background-color: #087447; color: white; }
            QMenu::separator { height: 1px; background: #39434e; margin: 2px 6px; }
        """)
        self.menu.addAction("Gallery", self.open_gallery)
        self.menu.addAction("Bilderordner", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(FOLDER))))
        self.menu.addAction("Hilfe", self.open_help)
        self.menu.addSeparator()
        self.menu.addAction("Neustart", lambda: QApplication.exit(RESTART))
        self.menu.addAction("Beenden", QApplication.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.activate)
        self.tray.show()

    def activate(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.select()
        elif reason == QSystemTrayIcon.MiddleClick:
            self.repeat()

    @pyqtSlot()
    def select(self):
        if self.pending or self.selection is not None:
            return
        self.help_window.hide()
        if self.gallery is not None:
            self.gallery.close()
        self.pending = True
        # Menü und Tooltip erst ausblenden lassen.
        QTimer.singleShot(240, self.show_selection)

    @pyqtSlot()
    def repeat(self):
        # Auch die Wiederholung zeigt den letzten Bereich für Korrekturen.
        self.select()

    def open_help(self):
        self.help_window.show()
        self.help_window.raise_()
        self.help_window.activateWindow()

    def open_gallery(self):
        if self.pending or self.selection is not None:
            return
        self.help_window.hide()
        if self.gallery is None:
            QApplication.setDoubleClickInterval(self.double_click_interval)
            self.gallery = Gallery(FOLDER, ICON)
            self.gallery.chosen.connect(self.copy_shot)
            self.gallery.destroyed.connect(self.gallery_closed)
        self.gallery.show()
        self.gallery.raise_()
        self.gallery.activateWindow()

    def gallery_closed(self):
        QApplication.setDoubleClickInterval(TRAY_DOUBLE_CLICK_MS)
        self.gallery = None

    def show_selection(self):
        self.pending = False
        screen = QApplication.primaryScreen()
        if screen is None or len(QApplication.screens()) != 1 or screen.devicePixelRatio() != 1:
            QMessageBox.warning(None, "HZ-Shot", "Für pixelgenaue Aufnahmen wird ein X11-Bildschirm mit Skalierung 1 benötigt.")
            return
        last, mask = read_selection(screen.size())
        desktop = screen.grabWindow(0)
        if desktop.isNull() or desktop.size() != screen.size():
            QMessageBox.warning(None, "HZ-Shot", "Der Bildschirm konnte nicht pixelgenau gelesen werden.")
            return
        self.selection = Selection(desktop, last, mask)
        self.selection.chosen.connect(self.capture)
        self.selection.destroyed.connect(self.reset)
        self.selection.begin()

    def reset(self):
        self.selection = None

    def capture(self, rect):
        # Erst nach dem Ausblenden den aktuellen Bildinhalt ohne Rahmen lesen.
        size = self.selection.size()
        mask = self.selection.mask
        self.pending = True
        QTimer.singleShot(100, lambda: self.grab(rect, size, mask))

    def grab(self, rect, size, mask):
        self.pending = False
        screen = QApplication.primaryScreen()
        if (screen is None or len(QApplication.screens()) != 1
                or screen.size() != size or screen.devicePixelRatio() != 1):
            self.tray.showMessage("HZ-Shot", "Bildschirm geändert. Bitte neu auswählen.", QSystemTrayIcon.Warning)
            return
        image = screen.grabWindow(0, *rect.getRect())
        if mask is not None and image.size() == rect.size():
            image = mask.apply(image)
        self.save(image, rect, size, mask)

    def save(self, image, rect, size, mask=None):
        if image.isNull() or image.size() != rect.size():
            self.tray.showMessage("HZ-Shot", "Aufnahme fehlgeschlagen. Bitte erneut auswählen.", QSystemTrayIcon.Warning)
            return
        try:
            FOLDER.mkdir(parents=True, exist_ok=True)
            stem = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-HZ-Shot")
            path = FOLDER / f"{stem}.png"
            number = 1
            while path.exists():
                number += 1
                path = FOLDER / f"{stem}-{number:02d}.png"
            if not image.save(str(path), "PNG"):
                raise OSError(f"PNG konnte nicht gespeichert werden – {path}")
            self.copy_shot(path, image)
            remember(rect, size, mask)
        except OSError as exc:
            QApplication.clipboard().setPixmap(image, QClipboard.Clipboard)
            self.tray.showMessage("HZ-Shot – Bild in Zwischenablage", str(exc), QSystemTrayIcon.Warning)

    def copy_shot(self, path, image):
        clipboard = QApplication.clipboard()
        clipboard.setPixmap(image, QClipboard.Clipboard)
        # Codex hängt absolute PNG-Pfade automatisch an. Mit ~/ bleibt der
        # Mittelklick im Terminal Text, Strg+V behält das Bild in CLIPBOARD.
        if clipboard.supportsSelection():
            clipboard.setText(f"~/{path.relative_to(Path.home())}", QClipboard.Selection)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--tray", action="store_true", help="Nur Symbol unten rechts starten")
    mode.add_argument("--repeat", action="store_true", help="Letzten Bereich aufnehmen, sonst auswählen")
    args = parser.parse_args()
    QApplication.setAttribute(Qt.AA_DisableHighDpiScaling)
    app = QApplication(["HZ-Shot"])
    app.setApplicationName("HZ-Shot")
    app.setQuitOnLastWindowClosed(False)
    if app.platformName() != "xcb" or os.getenv("XDG_SESSION_TYPE") == "wayland":
        sys.exit("HZ-Shot benötigt X11.")
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        sys.exit("Kein Sitzungsbus verfügbar.")
    method = "repeat" if args.repeat else "select"
    if not bus.registerService(SERVICE):
        if not args.tray:
            reply = bus.call(QDBusMessage.createMethodCall(SERVICE, "/Shot", "", method))
            if reply.type() == QDBusMessage.ErrorMessage:
                sys.exit(reply.errorMessage())
        return 0
    tool = Tool()
    if not bus.registerObject("/Shot", tool, QDBusConnection.ExportAllSlots):
        sys.exit(bus.lastError().message())
    if not args.tray:
        tool.select()
    result = app.exec_()
    if result == RESTART:
        # Erst den D-Bus-Namen freigeben. Der Neustart öffnet keine Auswahl.
        bus.unregisterService(SERVICE)
        tool.tray.hide()
        os.execv(sys.executable, [sys.executable, os.path.abspath(sys.argv[0]), "--tray"])
    return result


if __name__ == "__main__":
    sys.exit(main())
