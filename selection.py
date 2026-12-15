"""Interaktive Bereichsauswahl mit Seitenverhältnis und Pixellupe."""
from fractions import Fraction
import re
from time import monotonic

from PyQt5.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QPainter, QPen, QPolygon, QRegion
from PyQt5.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from angles import degree_text, live_angles, paint_angles

DELAY = 5
SEPARATOR = r"(?:\s*[/x×:]\s*|\s+)"


def parse_pixels(text, bounds):
    """Feste Bildgröße, z. B. 300px 400px."""
    match = re.fullmatch(rf"\s*([0-9]+)(?:\s*px)?{SEPARATOR}([0-9]+)\s*px\s*", text, re.I)
    if not match:
        return None
    w, h = map(int, match.groups())
    if not (2 <= w <= bounds.width() and 2 <= h <= bounds.height()):
        raise ValueError(f"2px x 2px bis {bounds.width()}px x {bounds.height()}px")
    return QSize(w, h)


def parse_ratio(text):
    """Breite / Höhe als gekürzter Bruch, auch für Dezimaleingaben."""
    if not text.strip():
        return None
    number = r"([0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)"
    match = re.fullmatch(rf"\s*{number}(?:{SEPARATOR}{number})?\s*", text, re.I)
    if not match:
        raise ValueError
    width, height = (Fraction(value.replace(",", ".")) for value in match.groups("1"))
    if not width or not height:
        raise ValueError
    ratio = width / height
    return ratio.numerator, ratio.denominator


def constrained_rect(bounds, base, edges, w, h, ratio):
    """Gegenkante bzw. Gegenecke fixieren, freie Achsen mittig ausrichten."""
    a, b = ratio
    left, top = "w" in edges, "n" in edges
    horizontal, vertical = left or "e" in edges, top or "s" in edges
    max_w, max_h = bounds.width(), bounds.height()
    if horizontal:
        max_w = base.right() + 1 if left else bounds.width() - base.left()
    if vertical:
        max_h = base.bottom() + 1 if top else bounds.height() - base.top()

    if not edges:
        scale = min(w / a, h / b)
    elif horizontal and vertical:
        # Projektion des Mauszeigers auf die Diagonale des Formats.
        scale = (w * a + h * b) / (a * a + b * b)
    else:
        scale = w / a if horizontal else h / b

    limit = min(max_w / a, max_h / b)
    minimum = 2 / min(a, b)
    if limit < minimum:
        return QRect()
    scale = min(limit, max(minimum, scale))
    # Gängige Formate exakt einrasten lassen. Bei großen Zahlen
    # vermeiden wir große Sprünge und runden auf den nächsten Pixel.
    if max(a, b) <= 16 and limit >= 1:
        scale = min(int(limit), max(1, round(scale), round(minimum)))
    w, h = round(a * scale), round(b * scale)
    x = base.x() + (base.width() - w) // 2
    y = base.y() + (base.height() - h) // 2
    if horizontal:
        x = base.right() + 1 - w if left else base.left()
    if vertical:
        y = base.bottom() + 1 - h if top else base.top()
    return QRect(max(0, min(x, bounds.width() - w)), max(0, min(y, bounds.height() - h)), w, h)


class Selection(QWidget):
    chosen = pyqtSignal(QRect)
    EDGE_MARGIN = 4
    CURSORS = {
        "draw": Qt.CrossCursor, "move": Qt.SizeAllCursor,
        "w": Qt.SizeHorCursor, "e": Qt.SizeHorCursor,
        "n": Qt.SizeVerCursor, "s": Qt.SizeVerCursor,
        "nw": Qt.SizeFDiagCursor, "se": Qt.SizeFDiagCursor,
        "ne": Qt.SizeBDiagCursor, "sw": Qt.SizeBDiagCursor,
    }

    MODES = {Qt.Key_F: "Lasso", Qt.Key_P: "Polygon", Qt.Key_A: "Automatik"}

    def __init__(self, desktop, last, mask=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.X11BypassWindowManagerHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setGeometry(0, 0, desktop.width(), desktop.height())
        self.setMouseTracking(True)
        self.desktop = desktop
        self.last = last
        self.start = None
        self.drag = None
        self.square = False
        self.area = last
        self.mask = mask
        self.show_angles = True
        self.hover_angle = None
        self.segment = None
        self.auto_active = False
        self.adding = False
        self.fill_inside = False
        self.color_mask = None
        self.inverse_source = None
        self.fill_inverse = False
        self.mode = None
        self.points = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.seconds = 0
        self.ratio = None
        self.fixed_size = None
        self.format_text = ""
        self.editing = False
        self.loupe_key = False
        self.wait_for_release = False
        self.zoom = 8
        self.pointer = QPoint()
        self.make_bar()
        self.update_field()

    @property
    def loupe(self):
        return self.loupe_key or self.mode == "Polygon"

    def make_bar(self):
        self.bar = QFrame(self)
        self.bar.setObjectName("bar")
        self.bar.setCursor(Qt.ArrowCursor)
        self.bar.setStyleSheet("""
            QFrame#bar { background: #087447; border: 1px solid #62f5a6; border-radius: 8px; }
            QLabel { color: white; }
            QLineEdit, QPushButton { color: white; border: 1px solid #61be96;
                background: #095838; border-radius: 5px; padding: 4px 8px; }
            QLineEdit:focus { background: #13382c; border-color: white; }
            QPushButton:hover { background: #098654; }
        """)
        layout = QHBoxLayout(self.bar)
        layout.setContentsMargins(14, 7, 14, 7)
        layout.setSpacing(9)
        self.format_label = QLabel("Format")
        layout.addWidget(self.format_label)
        self.field = QLineEdit()
        self.field.setFocusPolicy(Qt.ClickFocus)
        self.field.setContextMenuPolicy(Qt.NoContextMenu)
        self.field.setMaxLength(32)
        self.field.setPlaceholderText("Breite Höhe")
        self.field.setAlignment(Qt.AlignCenter)
        self.field.setFixedWidth(156)
        self.field.installEventFilter(self)
        self.format_label.installEventFilter(self)
        layout.addWidget(self.field)
        clear = QPushButton("Frei")
        clear.setFocusPolicy(Qt.NoFocus)
        clear.setCursor(Qt.PointingHandCursor)
        clear.clicked.connect(lambda: self.set_format(""))
        layout.addWidget(clear)
        layout.addSpacing(6)
        self.status = QLabel()
        self.status.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status, 1)
        self.hint = QLabel()
        layout.addWidget(self.hint)
        self.bar.setFixedSize(min(940, self.width() - 12), self.bar.sizeHint().height())
        self.place_bar()

    def place_bar(self):
        bottom = self.last.isValid() and self.last.top() < self.bar.height() + 30
        y = self.height() - self.bar.height() - 12 if bottom else 12
        self.bar.move((self.width() - self.bar.width()) // 2, y)

    def show_status(self):
        if self.editing:
            self.status.setText("Beispiele   4/3, 16:9, 1.5, 300 400, 100px 200px")
            self.hint.setText("Enter bestätigen   ·   Esc zurück")
            return
        if self.mode:
            message = {"Lasso": "Umriss ziehen und loslassen",
                       "Polygon": "Doppelklick oder Enter schließt",
                       "Automatik": "Rahmen anklicken" if self.fill_inside else "Fläche anklicken"}
            self.status.setText(message[self.mode])
            hints = {"Polygon": "Mausrad zoomt   ·   ⌫ zurück   ·   Esc",
                     "Automatik": "F Füllung   ·   L Lupe   ·   Esc abbrechen",
                     "Lasso": "L Lupe   ·   R Rechteck   ·   Esc abbrechen"}
            self.hint.setText(hints[self.mode])
            return
        size = f"{self.area.width()}px x {self.area.height()}px"
        if self.inverse_source and not self.area.isValid():
            message = "Maske leer · I zurück"
        elif self.start is not None:
            message = f"X {self.area.x()}   Y {self.area.y()}   ·   {size}"
            if self.square:
                message = f"1:1   ·   {size}"
        elif self.wait_for_release:
            message = f"{size}   ·   Maustaste loslassen"
        elif self.adding:
            message = f"{size}   ·   Countdown pausiert"
        elif self.last.isValid():
            if self.mask and self.show_angles and self.hover_angle is not None:
                message = f"Innenwinkel {degree_text(self.hover_angle)}   ·   {self.seconds}s"
            else:
                message = f"{size}   ·   Aufnahme in {self.seconds}s"
        else:
            message = "Bereich aufziehen"
        self.status.setText(message)
        if self.inverse_source and not self.area.isValid():
            hint = "I zurück   ·   Esc abbrechen"
        elif self.auto_active:
            action = f"Rad {self.segment.threshold}" if self.segment else "R Rechteck"
            invert = "I zurück" if self.inverse_source else "I umkehren"
            hint = f"{invert} · F füllen · Strg+Klick · {action}"
        elif self.inverse_source:
            hint = "I zurück   ·   R Rechteck   ·   Enter sofort"
        elif self.mask and self.mask.angles:
            hint = "W Winkel · I umkehren · R Rechteck"
        elif self.mask:
            hint = "I umkehren · R Rechteck · Enter sofort"
        else:
            hint = "F Lasso · P Polygon · A Auto · I Invers · L Lupe"
        self.hint.setText(hint if self.width() >= 880 else "L Lupe")

    def eventFilter(self, obj, event):
        if obj is self.field or obj is self.format_label:
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                if self.field.isEnabled() and not self.editing:
                    self.timer.stop()
                    self.editing = True
                    self.field.setFocus()
                    self.field.grabKeyboard()
                    self.show_status()
                    QTimer.singleShot(0, self.field.selectAll)
            elif event.type() == QEvent.KeyPress:
                if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                    self.set_format(self.field.text())
                    return True
                if event.key() == Qt.Key_Escape:
                    self.set_format(self.format_text)
                    return True
        return super().eventFilter(obj, event)

    def placed_rect(self, origin, size):
        x = max(0, min(origin.x(), self.width() - size.width()))
        y = max(0, min(origin.y(), self.height() - size.height()))
        return QRect(QPoint(x, y), size)

    def set_format(self, text):
        try:
            pixels = parse_pixels(text, self.size())
            ratio = None if pixels else parse_ratio(text)
            if pixels:
                base = self.last if self.last.isValid() else self.rect()
                origin = base.topLeft() + QPoint((base.width() - pixels.width()) // 2,
                                                 (base.height() - pixels.height()) // 2)
                self.area = self.last = self.placed_rect(origin, pixels)
            elif ratio:
                a, b = ratio
                if 2 * a > self.width() * b or 2 * b > self.height() * a:
                    raise ValueError
                if self.last.isValid() and ratio != self.ratio:
                    self.area = self.last = constrained_rect(
                        self.rect(), self.last, "", self.last.width(), self.last.height(), ratio)
        except ValueError as exc:
            self.status.setText(str(exc) or "Ungültiges Format · Breite und Höhe prüfen")
            self.field.selectAll()
            return False
        self.mask = self.segment = self.mode = None
        self.inverse_source = None
        self.fill_inverse = False
        self.auto_active = self.adding = False
        self.color_mask = None
        self.fill_inside = False
        self.points.clear()
        self.area = self.last
        self.update_field()
        self.ratio = ratio
        self.fixed_size = pixels
        self.format_text = text.strip()
        self.field.setText(self.format_text)
        self.editing = False
        self.field.clearFocus()
        self.grabKeyboard()
        self.place_bar()
        self.countdown()
        return True

    def begin(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()
        self.grabKeyboard()
        self.pointer = self.mapFromGlobal(QCursor.pos())
        self.hover(self.pointer)
        self.countdown()

    def ready_for_countdown(self):
        return (self.last.isValid() and self.start is None and not self.mode and not self.adding
                and not self.wait_for_release and not self.loupe and not self.editing)

    def countdown(self):
        self.timer.stop()
        if self.ready_for_countdown():
            self.deadline = monotonic() + DELAY
            self.seconds = DELAY
            self.timer.start(50)
        self.show_status()
        self.update()

    def tick(self):
        if not self.ready_for_countdown():
            self.timer.stop()
            return
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            self.finish()
        elif self.seconds != int(remaining) + 1:
            self.seconds = int(remaining) + 1
            self.show_status()

    def finish(self):
        if self.isVisible() and not self.mode and (self.mask or min(self.area.width(), self.area.height()) >= 2):
            self.timer.stop()
            self.hide()
            self.chosen.emit(self.area)
            self.close()

    def closeEvent(self, event):
        self.timer.stop()
        super().closeEvent(event)

    def hit_test(self, pos):
        r = self.last
        if self.mode:
            return "draw"
        if self.mask:
            if r.contains(pos) and self.mask.alpha[pos.y() - r.y(), pos.x() - r.x()]:
                return "move"
            return "draw"
        m = self.EDGE_MARGIN
        if not r.isValid() or not r.adjusted(-m, -m, m, m).contains(pos):
            return "draw"
        if self.fixed_size:
            return "move"
        # Bei schmalen Rahmen gewinnt die nähere Kante.
        left, right = abs(pos.x() - r.left()), abs(pos.x() - r.right())
        top, bottom = abs(pos.y() - r.top()), abs(pos.y() - r.bottom())
        edge = ""
        if min(top, bottom) <= m:
            edge += "n" if top <= bottom else "s"
        if min(left, right) <= m:
            edge += "w" if left <= right else "e"
        return edge or "move"

    def hover(self, pos):
        self.setCursor(self.CURSORS[self.hit_test(pos)])
        angle = None
        if self.mask and self.mask.angles:
            local = pos - self.area.topLeft()
            distance, angle = min(((vertex - local).manhattanLength(), abs(sweep))
                                  for vertex, _, sweep in self.mask.angles)
            if distance > 14:
                angle = None
        if angle != self.hover_angle:
            self.hover_angle = angle
            self.show_status()

    def resize_delta(self, pos):
        # Am Bildschirmrand kann die Maus nicht weiter. Dort den Abstand
        # zum Griffpunkt aufheben, auch für den ersten Pixel zurück.
        r = self.last
        if "w" in self.drag and pos.x() <= 0:
            self.start.setX(r.left())
        elif "e" in self.drag and pos.x() >= self.width() - 1:
            self.start.setX(r.right())
        if "n" in self.drag and pos.y() <= 0:
            self.start.setY(r.top())
        elif "s" in self.drag and pos.y() >= self.height() - 1:
            self.start.setY(r.bottom())
        return pos - self.start

    def resize_area(self, delta):
        # Vom ursprünglichen Rahmen aus rechnen, damit beim Greifen nichts springt.
        r = QRect(self.last)
        if self.ratio:
            w = r.width() + (-delta.x() if "w" in self.drag else delta.x())
            h = r.height() + (-delta.y() if "n" in self.drag else delta.y())
            self.area = constrained_rect(self.rect(), r, self.drag, w, h, self.ratio)
            return
        if "w" in self.drag:
            r.setLeft(max(0, min(r.left() + delta.x(), r.right() - 1)))
        elif "e" in self.drag:
            r.setRight(min(self.width() - 1, max(r.right() + delta.x(), r.left() + 1)))
        if "n" in self.drag:
            r.setTop(max(0, min(r.top() + delta.y(), r.bottom() - 1)))
        elif "s" in self.drag:
            r.setBottom(min(self.height() - 1, max(r.bottom() + delta.y(), r.top() + 1)))
        self.area = r

    def paintEvent(self, event):
        p = QPainter(self)
        p.drawPixmap(0, 0, self.desktop)
        p.save()
        p.setClipRegion(QRegion(self.rect()).subtracted(QRegion(self.area)))
        p.fillRect(self.rect(), QColor(7, 15, 25, 115))
        if self.area.isValid() and not self.mask:
            # Der Rahmen liegt vollständig außerhalb der aufgenommenen Pixel.
            p.fillRect(self.area.adjusted(-2, -2, 2, 2), QColor("#42e3cf"))
        p.restore()
        if self.mask:
            self.mask.paint(p, self.area)
            if self.mask.angles and self.show_angles and not self.loupe:
                paint_angles(p, self.area.topLeft(), self.mask.angles, self.rect(), self.bar.geometry())
        if self.points:
            p.save()
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor("#42e3cf"), 2))
            p.setBrush(QColor(66, 227, 207, 42))
            p.drawPolygon(QPolygon(self.points + [self.pointer]))
            if self.mode == "Polygon":
                p.setBrush(QColor("#42e3cf"))
                for pos in self.points:
                    p.drawEllipse(pos, 3, 3)
            p.restore()
        if self.loupe:
            self.paint_loupe(p)

    def target_pixel(self):
        pos = QPoint(self.pointer)
        if self.mode or self.start is None or self.drag == "move" or not self.area.isValid():
            return pos
        # Beim Greifen neben dem Rand und bei festem Format zählt die
        # tatsächliche Kante, die vom Mauszeiger abweichen kann.
        r = self.area
        if self.drag == "draw":
            pos.setX(r.left() if pos.x() < self.start.x() else r.right())
            pos.setY(r.top() if pos.y() < self.start.y() else r.bottom())
        else:
            pos.setX(r.left() if "w" in self.drag else r.right() if "e" in self.drag
                     else max(r.left(), min(pos.x(), r.right())))
            pos.setY(r.top() if "n" in self.drag else r.bottom() if "s" in self.drag
                     else max(r.top(), min(pos.y(), r.bottom())))
        return pos

    def paint_loupe(self, p):
        pos = self.target_pixel()
        z = self.zoom
        radius = 100 // z
        side = (2 * radius + 1) * z
        angles = live_angles(self.points, pos) if self.mode == "Polygon" else ""
        frame = QRect(0, 0, side + 8, side + 34 + (24 if angles else 0))
        for anchor in (self.pointer, pos):
            x = anchor.x() + 26
            if x + frame.width() > self.width() - 6:
                x = anchor.x() - frame.width() - 26
            y = max(6, min(anchor.y() - frame.height() // 2, self.height() - frame.height() - 6))
            frame.moveTo(x, y)
            if not frame.contains(pos):
                break
        bar = self.bar.geometry()
        if self.bar.isVisible() and frame.intersects(bar):
            if bar.top() < self.height() // 2:
                frame.moveTop(bar.bottom() + 7)
            else:
                frame.moveBottom(bar.top() - 7)
        p.fillRect(frame, QColor("#161a20"))
        p.setPen(QColor("#62f5a6"))
        p.drawRect(frame.adjusted(0, 0, -1, -1))
        p.drawText(frame.adjusted(0, frame.height() - 30, 0, 0), Qt.AlignCenter,
                   f"{z}×   ·   X {pos.x()}   Y {pos.y()}")
        if angles:
            p.save()
            font = p.font()
            font.setPixelSize(13)
            p.setFont(font)
            p.setPen(Qt.white)
            p.drawText(frame.adjusted(0, side + 7, 0, -27), Qt.AlignCenter, angles)
            p.restore()
        view = QRect(frame.x() + 4, frame.y() + 4, side, side)
        # Nur Originalpixel vergrößern. Am Bildschirmrand bleibt der Rest dunkel.
        src = QRect(pos.x() - radius, pos.y() - radius, 2 * radius + 1, 2 * radius + 1)
        origin = view.topLeft() - src.topLeft() * z
        src = src.intersected(self.rect())
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.drawPixmap(QRect(origin + src.topLeft() * z, src.size() * z), self.desktop, src)
        p.setClipRect(view)
        if self.mask:
            visible = self.area.intersected(src)
            if visible.isValid():
                target = QRect(origin + visible.topLeft() * z, visible.size() * z)
                p.drawImage(target, self.mask.shade, visible.translated(-self.area.topLeft()))
        elif self.area.isValid():
            selection = QRect(origin + self.area.topLeft() * z, self.area.size() * z)
            p.setPen(QPen(QColor("#42e3cf"), 2))
            p.drawRect(selection)
        pixel = QRect(origin + pos * z, QSize(z, z))
        # Helle und dunkle Kontur, das Zielpixel selbst bleibt sichtbar.
        p.setPen(QPen(Qt.black, 3))
        p.drawRect(pixel)
        p.setPen(Qt.white)
        p.drawRect(pixel)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            direction = QPoint(dx, dy)
            a = pixel.center() + direction * (z // 2 + 4)
            b = a + direction * 11
            p.setPen(QPen(Qt.black, 3))
            p.drawLine(a, b)
            p.setPen(Qt.white)
            p.drawLine(a, b)

    def update_field(self):
        self.field.setEnabled(not (self.mode or self.mask or self.inverse_source))
        self.format_label.setCursor(Qt.PointingHandCursor if self.field.isEnabled() else Qt.ArrowCursor)
        if self.inverse_source:
            self.field.setPlaceholderText("Invertiert + F" if self.fill_inverse else "Invertiert")
        elif self.auto_active:
            self.field.setPlaceholderText("A · Gefüllt" if self.fill_inside else "A · Farbauswahl")
        else:
            self.field.setPlaceholderText(self.mode or ("Freigestellt" if self.mask else "Breite Höhe"))

    def begin_shape(self, mode):
        self.timer.stop()
        self.auto_active = mode == "Automatik"
        self.adding = False
        self.color_mask = None
        self.fill_inside = False
        self.inverse_source = None
        self.fill_inverse = False
        self.wait_for_release = False
        self.mode = mode
        self.pointer = self.mapFromGlobal(QCursor.pos())
        self.points.clear()
        self.mask = self.segment = None
        self.ratio = self.fixed_size = None
        self.format_text = ""
        self.field.clear()
        self.update_field()
        self.area = QRect()
        self.setCursor(Qt.CrossCursor)
        self.show_status()
        self.update()

    def render_inverse(self):
        from shapes import invert_selection
        self.last, self.mask = invert_selection(self.rect(), *self.inverse_source)
        if self.fill_inverse and self.mask:
            self.mask = self.mask.filled()

    def toggle_inverse(self):
        if self.inverse_source:
            self.last, self.mask = self.inverse_source
            self.inverse_source = None
            self.field.setText(self.format_text)
        elif self.last.isValid():
            self.inverse_source = (self.last, self.mask)
            self.field.clear()
            self.render_inverse()
        else:
            return
        self.fill_inverse = False
        self.refresh_selection()

    def refresh_selection(self):
        self.area = QRect() if self.mode else self.last
        self.update_field()
        self.place_bar()
        self.hover(self.pointer)
        self.countdown()

    def accept_shape(self, result):
        self.points.clear()
        if result is None:
            self.status.setText("Größere Fläche auswählen")
            self.update()
            return
        self.last, self.mask = result
        if self.auto_active:
            # Nur die Anzeige und Aufnahme füllen. Das Original bleibt für
            # Strg+Klick, Mausrad und das Zurückschalten mit F erhalten.
            self.color_mask = self.mask
            if self.fill_inside:
                self.mask = self.color_mask.filled()
        if self.inverse_source:
            # Das Mausrad bearbeitet weiter die ursprüngliche Farbauswahl.
            self.inverse_source = (self.last, self.mask)
            self.render_inverse()
        self.mode = None
        self.wait_for_release = bool(QApplication.mouseButtons() & Qt.LeftButton)
        self.refresh_selection()

    def close_polygon(self):
        from shapes import polygon_mask
        if len(self.points) < 3:
            self.status.setText("Mindestens drei Punkte setzen")
            return
        self.show_angles = True
        self.accept_shape(polygon_mask(self.points, self.rect(), measure=True))

    def shape_click(self, pos):
        if self.auto_active:
            from shapes import Segment
            if self.inverse_source:
                # Strg+Klick addiert immer zur gerade sichtbaren Maske.
                self.color_mask = self.mask
                self.inverse_source = None
                self.fill_inside = self.fill_inverse = False
            previous = (self.last, self.color_mask.alpha) if self.adding and self.color_mask else None
            self.segment = Segment(self.desktop, pos, previous)
            self.accept_shape(self.segment.select())
        elif self.mode == "Polygon":
            if not self.points or self.points[-1] != pos:
                self.points.append(pos)
                self.show_status()
        else:
            self.points = [pos]
        self.update()

    def mouseDoubleClickEvent(self, event):
        if self.mode == "Polygon" and event.button() == Qt.LeftButton:
            self.close_polygon()
        else:
            self.mousePressEvent(event)

    def wheelEvent(self, event):
        if self.loupe and event.angleDelta().y():
            step = 2 if event.angleDelta().y() > 0 else -2
            self.zoom = min(20, max(4, self.zoom + step))
            self.update()
        elif self.segment and self.start is None and event.angleDelta().y():
            step = 1 if event.modifiers() & Qt.ShiftModifier else 4
            change = step if event.angleDelta().y() > 0 else -step
            self.segment.threshold = min(255, max(0, self.segment.threshold + change))
            self.accept_shape(self.segment.select())

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.close()
        elif event.button() == Qt.LeftButton:
            if self.bar.isVisible() and self.bar.geometry().contains(event.pos()):
                return
            if self.editing and not self.set_format(self.field.text()):
                return
            self.timer.stop()
            self.pointer = event.pos()
            if self.auto_active:
                self.adding = bool(event.modifiers() & Qt.ControlModifier)
                if self.adding or (not event.modifiers() & Qt.ShiftModifier
                                   and self.hit_test(self.pointer) == "draw"):
                    self.shape_click(self.pointer)
                    return
            if self.mode:
                self.shape_click(self.pointer)
                return
            self.start = QPoint(self.pointer)
            self.square = bool(event.modifiers() & Qt.ShiftModifier)
            redraw = self.square or event.modifiers() & Qt.ControlModifier
            self.drag = "draw" if redraw else self.hit_test(self.start)
            if (self.mask or self.inverse_source) and self.drag == "draw":
                self.begin_shape(None)
                self.last = QRect()
            if self.fixed_size and self.drag == "draw" and not self.square:
                # Außenklick setzt die linke obere Ecke, Ziehen verschiebt den Rahmen.
                self.area = self.last = self.placed_rect(self.start, self.fixed_size)
                self.drag = "move"
            self.setCursor(Qt.ClosedHandCursor if self.drag == "move" else self.CURSORS[self.drag])
            if self.drag == "draw":
                self.area = QRect(self.start, self.start)
            self.show_status()
            self.update()

    def draw_area(self):
        delta = self.pointer - self.start
        ratio = (1, 1) if self.square else self.ratio
        if ratio and not delta.isNull():
            edges = ("w" if delta.x() < 0 else "e") + ("n" if delta.y() < 0 else "s")
            self.area = constrained_rect(self.rect(), QRect(self.start, self.start), edges,
                                         abs(delta.x()) + 1, abs(delta.y()) + 1, ratio)
        elif self.fixed_size and not self.square:
            self.area = self.placed_rect(self.pointer, self.fixed_size)
        else:
            self.area = QRect(self.start, self.pointer).normalized().intersected(self.rect())

    def mouseMoveEvent(self, event):
        self.pointer = event.pos()
        if self.mode == "Polygon" or (self.mode == "Lasso" and self.points):
            if self.mode == "Lasso" and self.points[-1] != self.pointer:
                self.points.append(self.pointer)
            if self.bar.geometry().contains(self.pointer):
                self.bar.move(self.bar.x(), self.height() - self.bar.geometry().bottom() - 1)
            self.update()
            return
        if self.start is None:
            self.hover(event.pos())
            if self.loupe:
                self.update()
            return
        if self.drag == "move":
            # Der Griffpunkt bleibt unter der Maus, auch beim Zurückziehen vom Rand.
            origin = self.last.topLeft() + (event.pos() - self.start)
            self.area = self.placed_rect(origin, self.last.size())
        elif self.drag == "draw":
            self.square = bool(event.modifiers() & Qt.ShiftModifier)
            self.draw_area()
        else:
            self.resize_area(self.resize_delta(event.pos()))
        if self.bar.geometry().adjusted(-8, -8, 8, 8).contains(event.pos()):
            self.bar.move(self.bar.x(), self.height() - self.bar.geometry().bottom() - 1)
        self.show_status()
        self.update()

    def mouseReleaseEvent(self, event):
        if self.wait_for_release and event.button() == Qt.LeftButton:
            self.wait_for_release = False
            self.countdown()
            return
        if self.mode == "Lasso" and self.points and event.button() == Qt.LeftButton:
            from shapes import polygon_mask
            self.pointer = event.pos()
            self.accept_shape(polygon_mask(self.points + [self.pointer], self.rect()))
            return
        if self.start is None or event.button() != Qt.LeftButton:
            return
        self.mouseMoveEvent(event)
        if self.mask or min(self.area.width(), self.area.height()) >= 2:
            if self.area != self.last:
                self.segment = None
                if self.inverse_source:
                    # Nach Verschieben ist die neue Position maßgeblich.
                    self.inverse_source = None
                    self.fill_inverse = self.fill_inside = False
                    self.ratio = self.fixed_size = None
                    self.format_text = ""
                    if self.auto_active:
                        self.color_mask = self.mask
                    self.update_field()
            self.last = self.area
            if self.square and self.format_text and self.ratio != (1, 1):
                self.set_format("")
        else:
            self.area = self.last
        self.start = None
        self.drag = None
        self.square = False
        self.place_bar()
        self.hover(event.pos())
        self.countdown()

    def toggle_square(self, held):
        if self.drag == "draw" and self.square != held:
            self.square = held
            self.draw_area()
            self.show_status()
            self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        elif event.key() == Qt.Key_I and not event.isAutoRepeat() and self.start is None and not self.mode:
            self.toggle_inverse()
        elif event.key() == Qt.Key_Control and self.auto_active and not event.isAutoRepeat():
            self.adding = True
            self.countdown()
        elif event.key() == Qt.Key_F and self.auto_active and not event.isAutoRepeat() and self.start is None:
            if self.inverse_source:
                self.fill_inverse = not self.fill_inverse
                self.render_inverse()
            else:
                self.fill_inside = not self.fill_inside
                if self.color_mask is not None:
                    self.mask = self.color_mask.filled() if self.fill_inside else self.color_mask
            self.refresh_selection()
        elif event.key() in self.MODES and not event.isAutoRepeat() and self.start is None:
            self.begin_shape(self.MODES[event.key()])
        elif event.key() == Qt.Key_R and self.start is None and (self.mode or self.mask):
            self.set_format("")
        elif event.key() == Qt.Key_W and self.mask and self.mask.angles and not event.isAutoRepeat():
            self.show_angles = not self.show_angles
            self.countdown()
        elif event.key() == Qt.Key_Backspace and self.mode == "Polygon" and self.points:
            self.points.pop()
            self.update()
        elif event.key() == Qt.Key_Shift and not event.isAutoRepeat():
            self.toggle_square(True)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if event.isAutoRepeat():
                return
            if self.mode == "Polygon":
                self.close_polygon()
            else:
                self.finish()
        elif event.key() == Qt.Key_L and not event.isAutoRepeat():
            self.timer.stop()
            self.pointer = self.mapFromGlobal(QCursor.pos())
            self.loupe_key = True
            self.bar.hide()
            self.update()

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key_Control and self.adding and not event.isAutoRepeat():
            self.adding = False
            self.countdown()
        elif event.key() == Qt.Key_Shift and not event.isAutoRepeat():
            self.toggle_square(False)
        elif event.key() == Qt.Key_L and not event.isAutoRepeat() and self.loupe_key:
            self.loupe_key = False
            self.bar.show()
            self.countdown()
