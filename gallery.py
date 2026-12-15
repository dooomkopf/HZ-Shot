"""Scrollbare HZ-Shot-Galerie. Nur sichtbare Vorschaubilder werden dekodiert."""
from collections import OrderedDict
from datetime import datetime

from PyQt5.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QListView,
                             QListWidget, QListWidgetItem, QPushButton, QStyle,
                             QStyledItemDelegate, QVBoxLayout)

from viewers import ViewerChoice


class Result(QObject):
    ready = pyqtSignal(int, QImage, QSize)


class Thumbnail(QRunnable):
    def __init__(self, path, row, bounds):
        super().__init__()
        self.path, self.row, self.bounds = path, row, bounds
        self.result = Result()

    def run(self):
        reader = QImageReader(str(self.path))
        size = reader.size()
        if size.isValid() and self.bounds.expandedTo(size) != self.bounds:
            reader.setScaledSize(size.scaled(self.bounds, Qt.KeepAspectRatio))
        self.result.ready.emit(self.row, reader.read(), size)


class Tiles(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return self.parent().gridSize()

    def paint(self, painter, option, index):
        view = self.parent()
        row = index.row()
        tile = option.rect.adjusted(6, 6, -6, -6)
        photo = tile.adjusted(10, 10, -10, -39)
        label = tile.adjusted(12, tile.height() - 34, -12, -4)
        active = option.state & (QStyle.State_MouseOver | QStyle.State_HasFocus)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor("#24343b" if active else "#20252c"))
        painter.setPen(QPen(QColor("#51dbc7" if active else "#343b45"), 2 if active else 1))
        painter.drawRoundedRect(tile, 10, 10)
        painter.fillRect(photo, QColor("#101317"))
        preview = view.preview(row, photo.size())
        painter.setPen(QColor("#9aa9bb"))
        if preview is None:
            painter.drawText(photo, Qt.AlignCenter, "…")
        else:
            pixmap, size = preview
            if pixmap.isNull():
                painter.drawText(photo, Qt.AlignCenter, "Vorschau nicht verfügbar")
            else:
                target = pixmap.rect()
                target.moveCenter(photo.center())
                painter.drawPixmap(target.topLeft(), pixmap)
                painter.drawText(label, Qt.AlignRight | Qt.AlignVCenter, f"{size.width()}px x {size.height()}px")
        painter.setPen(QColor("#eaf0f6"))
        painter.drawText(label, Qt.AlignLeft | Qt.AlignVCenter, index.data())
        painter.restore()


class Grid(QListWidget):
    def __init__(self, shots, width):
        super().__init__()
        self.shots = shots
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.pending = set()
        self.cache = OrderedDict()
        self.setViewMode(QListView.IconMode)
        self.setMovement(QListView.Static)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.setItemDelegate(Tiles(self))
        usable = width - 18
        columns = max(1, usable // 300)
        cell = usable // columns
        self.setGridSize(QSize(cell, int(cell * 0.55) + 60))
        for stamp, path in shots:
            item = QListWidgetItem(datetime.fromtimestamp(stamp).strftime("%d.%m.%Y   %H:%M:%S"))
            item.setToolTip(path.name)
            self.addItem(item)

    def preview(self, row, bounds):
        if row in self.cache:
            self.cache.move_to_end(row)
            return self.cache[row]
        if row not in self.pending:
            task = Thumbnail(self.shots[row][1], row, bounds)
            task.result.ready.connect(self.loaded, Qt.QueuedConnection)
            self.pending.add(row)
            self.pool.start(task)
        return None

    @pyqtSlot(int, QImage, QSize)
    def loaded(self, row, image, size):
        self.pending.discard(row)
        self.cache[row] = (QPixmap.fromImage(image), size)
        if len(self.cache) > 128:
            self.cache.popitem(last=False)
        self.viewport().update(self.visualItemRect(self.item(row)))


class Gallery(QDialog):
    chosen = pyqtSignal(object, QPixmap)

    def __init__(self, folder, icon):
        super().__init__(None, Qt.Dialog | Qt.FramelessWindowHint)
        self.setWindowTitle("HZ-Shot – Gallery")
        self.setWindowIcon(QIcon(str(icon)))
        self.setAttribute(Qt.WA_DeleteOnClose)
        screen = QApplication.primaryScreen().availableGeometry()
        dx, dy = screen.width() // 32, screen.height() // 25
        self.setGeometry(screen.adjusted(dx, dy, -dx, -dy))
        self.setStyleSheet("""
            QDialog { background: #161a20; border: 1px solid #444d58; }
            QLabel { color: #aab6c6; font-size: 14px; }
            QLabel#title { color: #f1f5f9; font-size: 24px; font-weight: bold; }
            QPushButton { color: #e2e8ef; background: #2b323b; border: none;
                          border-radius: 6px; font-size: 20px; }
            QPushButton:hover { background: #435160; }
            QComboBox { combobox-popup: 0; color: #eaf0f6; background: #273139; border: 1px solid #48645d;
                        border-radius: 6px; padding: 6px 10px; font-size: 14px; }
            QComboBox:hover, QComboBox:focus { border-color: #51dbc7; }
            QComboBox QAbstractItemView { background: #20252c; color: #eaf0f6;
                        selection-background-color: #087447; selection-color: white;
                        border: 1px solid #48645d; outline: none; }
            QComboBox QAbstractItemView::item { padding: 5px 8px; }
            QListWidget { background: transparent; border: none; outline: none; font-size: 13px; }
            QScrollBar:vertical { width: 12px; background: #161a20; }
            QScrollBar::handle:vertical { background: #586574; border-radius: 5px; min-height: 36px; }
            QScrollBar::handle:vertical:hover { background: #70cfc0; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
        """)
        shots = []
        try:
            for path in folder.glob("*.png"):
                try:
                    if path.is_file():
                        shots.append((path.stat().st_mtime, path))
                except OSError:
                    continue
        except OSError:
            pass
        shots.sort(reverse=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)
        header = QHBoxLayout()
        header.setContentsMargins(6, 0, 6, 0)
        header.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(30, 30))
        header.addWidget(logo)
        title = QLabel("Gallery")
        title.setObjectName("title")
        header.addWidget(title)
        header.addWidget(QLabel(f"{len(shots)} " + ("Aufnahme" if len(shots) == 1 else "Aufnahmen")))
        header.addStretch()
        hint = "Doppelklick öffnet mit"
        if self.width() >= 920:
            hint = "Klick kopiert Bild und Pfad   ·   " + hint
        self.hint = QLabel(hint)
        header.addWidget(self.hint)
        self.viewer = ViewerChoice()
        self.viewer.setMaximumWidth(240)
        self.viewer.currentIndexChanged.connect(lambda: self.hint.setText(hint))
        self.viewer.error.connect(self.hint.setText)
        header.addWidget(self.viewer)
        close = QPushButton("×")
        close.setFixedSize(34, 34)
        close.setToolTip("Schließen (Esc)")
        close.setAccessibleName("Schließen")
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        header.addWidget(close)
        layout.addLayout(header)
        self.grid = Grid(shots, self.width() - 36)
        if shots:
            layout.addWidget(self.grid)
            # Erst nach Ablauf der Doppelklickzeit darf der Einzelklick kopieren.
            self.click_timer = QTimer(self, singleShot=True)
            self.click_timer.setTimerType(Qt.PreciseTimer)
            self.click_timer.timeout.connect(lambda: self.pick(self.clicked_item))
            self.grid.itemClicked.connect(self.schedule_pick)
            self.grid.itemDoubleClicked.connect(self.open_image)
            self.grid.setFocus()
        else:
            empty = QLabel("Noch keine Screenshots in Bilder/HZ-Shot")
            empty.setAlignment(Qt.AlignCenter)
            layout.addWidget(empty, 1)
            self.grid.setParent(self)
            self.grid.hide()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.grid.hasFocus():
            self.pick(self.grid.currentItem())
        else:
            super().keyPressEvent(event)

    def schedule_pick(self, item):
        self.clicked_item = item
        self.click_timer.start(QApplication.doubleClickInterval())

    def open_image(self, item):
        self.click_timer.stop()
        path = self.grid.shots[self.grid.row(item)][1]
        if not path.is_file() or not self.viewer.open_image(path):
            self.hint.setText("Öffnen fehlgeschlagen")
            return
        self.accept()

    def pick(self, item):
        if item is None:
            return
        path = self.grid.shots[self.grid.row(item)][1]
        # Immer das Original frisch laden. Die Vorschau dient nur zur Anzeige.
        image = QImageReader(str(path)).read()
        if image.isNull():
            self.hint.setText("Datei fehlt oder ist nicht lesbar")
            return
        self.chosen.emit(path, QPixmap.fromImage(image))
        self.accept()

    def done(self, result):
        if self.grid.shots:
            self.click_timer.stop()
        self.grid.pool.clear()
        super().done(result)
