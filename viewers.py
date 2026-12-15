"""Bildbetrachter für die Gallery, unabhängig von der systemweiten Zuordnung."""
from pathlib import Path
from shutil import which

from PyQt5.QtCore import QProcess, QSettings, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QComboBox, QFileDialog, QStyledItemDelegate

try:
    from gi.repository import Gio, GLib
except ImportError:  # Zum Beispiel in einer virtuellen Umgebung ohne PyGObject.
    Gio = None


VIEWERS = {
    "feh": "feh", "xviewer": "Xviewer", "eog": "Bildbetrachter (eog)",
    "pix": "Pix", "geeqie": "Geeqie", "gthumb": "gThumb", "nomacs": "nomacs",
    "shotwell": "Shotwell", "loupe": "Loupe", "gwenview": "Gwenview",
    "ristretto": "Ristretto", "eom": "Eye of MATE", "sxiv": "sxiv", "nsxiv": "nsxiv",
}


def viewer_name(app):
    return VIEWERS.get(Path(app.get_executable()).name, app.get_name())


class ViewerChoice(QComboBox):
    error = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setItemDelegate(QStyledItemDelegate(self))
        self.setAccessibleName("Bildbetrachter für Doppelklick")
        self.setToolTip("Bildbetrachter für HZ-Shot wählen")
        self.settings = QSettings("bereichshot", "gallery")
        self.apps = {}
        default = Gio.AppInfo.get_default_for_type("image/png", False) if Gio else None
        self.addItem("Systemstandard" + (f" ({viewer_name(default)})" if default else ""), "")
        found = set()
        if Gio:
            for app in Gio.AppInfo.get_all_for_type("image/png"):
                if not app.get_id() or "Viewer" not in (app.get_categories() or "").split(";"):
                    continue
                self.apps[app.get_id()] = app
                found.add(Path(app.get_executable()).name)
            for key, app in sorted(self.apps.items(), key=lambda pair: viewer_name(pair[1]).casefold()):
                self.addItem(viewer_name(app), key)
        for command, name in VIEWERS.items():
            if command not in found and (program := which(command)):
                self.addItem(name, program)
        self.custom_index = self.count()
        custom = self.settings.value("custom", "", type=str)
        if custom and Path(custom).is_absolute() and which(custom) and self.findData(custom) < 0:
            self.addItem(Path(custom).name, custom)
        self.addItem("Anderes Programm …", None)
        self.restore_choice()
        self.activated.connect(self.choose)

    def restore_choice(self):
        key = self.settings.value("viewer", "", type=str)
        self.setCurrentIndex(max(0, self.findData(key)))

    def choose(self, index):
        key = self.itemData(index)
        if key is None:
            self.restore_choice()
            path, _ = QFileDialog.getOpenFileName(self, "Ausführbaren Bildbetrachter wählen", "/usr/bin")
            if not path:
                return
            if not which(path):
                self.error.emit("Programm ist nicht ausführbar")
                return
            if self.findData(path) < 0:
                if self.custom_index < self.count() - 1:
                    self.removeItem(self.custom_index)
                self.insertItem(self.custom_index, Path(path).name, path)
                self.settings.setValue("custom", path)
            key = path
            self.setCurrentIndex(self.findData(key))
        self.settings.setValue("viewer", key)
        self.settings.sync()

    def open_image(self, path):
        key = self.currentData()
        app = self.apps.get(key)
        if not key and Gio:
            app = Gio.AppInfo.get_default_for_type("image/png", False)
        program = app.get_executable() if app else key
        if program and Path(program).name == "feh":
            # Ohne weitere Dateinamen lädt feh den ganzen Ordner ab dem gewählten Bild.
            return QProcess.startDetached(program, ["--sort", "mtime", "--start-at", str(path)])
        if not key:
            return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if app:
            try:
                return app.launch([Gio.File.new_for_path(str(path))], None)
            except GLib.Error:
                return False
        return QProcess.startDetached(key, [str(path)])
