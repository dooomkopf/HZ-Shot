"""Formen als lokale Alphamasken. Die Maske enthält keine Bildfarben."""
from base64 import b64decode, b64encode
import zlib

import numpy as np
from PyQt5.QtCore import QRect, Qt
from PyQt5.QtGui import QImage, QPainter, QPixmap, QPolygon

from angles import corners


def rgba(pixmap):
    image = pixmap.toImage().convertToFormat(QImage.Format_RGBA8888)
    data = image.constBits().asstring(image.width() * image.height() * 4)
    return np.frombuffer(data, np.uint8).reshape(image.height(), image.width(), 4)


def image_from_array(data):
    h, w, _ = data.shape
    return QImage(data.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()


def axis_aligned(a, b):
    return a.x() == b.x() or a.y() == b.y()


class Cutout:
    def __init__(self, alpha, vertices=()):
        # Auch bei gemischten Polygonen und alten Masken sind waagerechte
        # und senkrechte Kanten inklusive beider Endpunkte vollständig deckend.
        for i, end in enumerate(vertices):
            start = vertices[i - 1]
            if axis_aligned(start, end):
                x0, x1 = sorted((start.x(), end.x()))
                y0, y1 = sorted((start.y(), end.y()))
                alpha[max(0, y0):y1 + 1, max(0, x0):x1 + 1] = 255
        self.alpha = alpha
        self.angles = corners(vertices)
        # Im Auswahlfenster werden nur die ausgeschlossenen Pixel abgedunkelt.
        h, w = alpha.shape
        overlay = np.empty((h, w, 4), dtype=np.uint8)
        overlay[:, :, :3] = (7, 15, 25)
        overlay[:, :, 3] = 115 - (alpha.astype(np.uint16) * 115 // 255)
        self.shade = image_from_array(overlay)
        # Kontur außerhalb der Nutzpixel, auch an Löchern und Einbuchtungen.
        mask = np.pad(alpha > 0, 2)
        border = mask.copy()
        for axis in (0, 1):
            inner = border.copy()
            for step in (1, 2):
                if axis == 0:
                    border[step:] |= inner[:-step]
                    border[:-step] |= inner[step:]
                else:
                    border[:, step:] |= inner[:, :-step]
                    border[:, :-step] |= inner[:, step:]
        outline = np.zeros((*mask.shape, 4), dtype=np.uint8)
        outline[border & ~mask] = (66, 227, 207, 255)
        self.outline = image_from_array(outline)

    def paint(self, painter, rect):
        painter.drawImage(rect.topLeft(), self.shade)
        painter.drawImage(rect.x() - 2, rect.y() - 2, self.outline)

    def filled(self):
        """Nur eingeschlossene Löcher füllen, Außenkontur und Zwischenräume erhalten."""
        from scipy.ndimage import binary_fill_holes

        inside = binary_fill_holes(self.alpha > 0)
        if not np.any(inside & (self.alpha == 0)):
            return self
        return Cutout(inside.astype(np.uint8) * 255)

    def apply(self, pixmap):
        pixels = rgba(pixmap).copy()
        pixels[:, :, 3] = self.alpha
        pixels[self.alpha == 0] = 0
        return QPixmap.fromImage(image_from_array(pixels))

    def encode(self):
        return b64encode(zlib.compress(self.alpha.tobytes(), 1)).decode("ascii")

    @classmethod
    def decode(cls, text, rect, vertices=()):
        count = rect.width() * rect.height()
        stream = zlib.decompressobj()
        try:
            data = stream.decompress(b64decode(text, validate=True), count + 1)
        except zlib.error as exc:
            raise ValueError("Maske beschädigt") from exc
        if not stream.eof or len(data) != count:
            raise ValueError("Maskengröße ungültig")
        alpha = np.frombuffer(data, np.uint8).reshape(rect.height(), rect.width())
        return cls(alpha.copy() if vertices else alpha, vertices)


def invert_selection(bounds, rect, mask=None):
    """Bildschirm minus Auswahl. Nur vollständig transparente Ränder abschneiden."""
    alpha = np.full((bounds.height(), bounds.width()), 255, dtype=np.uint8)
    x, y = rect.x() - bounds.x(), rect.y() - bounds.y()
    alpha[y:y + rect.height(), x:x + rect.width()] = 0 if mask is None else 255 - mask.alpha
    rows = np.flatnonzero(alpha.any(axis=1))
    if not rows.size:
        return QRect(), None
    cols = np.flatnonzero(alpha.any(axis=0))
    left, right = int(cols[0]), int(cols[-1]) + 1
    top, bottom = int(rows[0]), int(rows[-1]) + 1
    result = QRect(bounds.x() + left, bounds.y() + top, right - left, bottom - top)
    return result, Cutout(alpha[top:bottom, left:right].copy())


def polygon_mask(points, bounds, *, measure=False):
    if measure and len(points) > 1 and points[0] == points[-1]:
        points = points[:-1]
    if len(points) < 3:
        return None
    polygon = QPolygon(points)
    rect = polygon.boundingRect().intersected(bounds)
    if min(rect.width(), rect.height()) < 2:
        return None
    canvas = QPixmap(rect.size())
    canvas.fill(Qt.transparent)
    p = QPainter(canvas)
    # Freihandkonturen bleiben geglättet. Bei rein achsenparallelen
    # Polygonen zeichnet Qt ohne Glättung direkt auf ganzzahlige Pixel.
    smooth = not measure or any(not axis_aligned(points[i - 1], pt) for i, pt in enumerate(points))
    p.setRenderHint(QPainter.Antialiasing, smooth)
    offset = 0.5 if smooth else 0
    p.translate(offset - rect.x(), offset - rect.y())
    p.setPen(Qt.white)
    p.setBrush(Qt.white)
    p.drawPolygon(polygon)
    p.end()
    vertices = [pos - rect.topLeft() for pos in points] if measure else ()
    return rect, Cutout(rgba(canvas)[:, :, 3].copy(), vertices)


def automatic_threshold(patch):
    """Otsu auf dem Farbabstand. Kleine Abstände bleiben fein einstellbar."""
    hist = np.bincount(patch.ravel(), minlength=256).astype(float)
    weight = hist.cumsum()
    total = weight[-1]
    sums = (hist * np.arange(256)).cumsum()
    valid = (weight > 0) & (weight < total)
    if not valid.any():
        return 6
    between = (sums[-1] * weight - sums * total) ** 2
    score = np.zeros(256)
    score[valid] = between[valid] / (weight[valid] * (total - weight[valid]))
    # Große Lücken in einer einfarbigen Stichprobe nicht auf ungetestete
    # Nachbarfarben ausdehnen. Das Mausrad erlaubt bewusst mehr Toleranz.
    best = np.flatnonzero(score == score.max())
    return min(80, int(best[0]) + 6, int(best[len(best) // 2]))


def thin_line(pixels, x, y):
    """Erkennt gerade, kontrastreiche Linien von höchstens drei Pixeln Breite."""
    center = pixels[y, x, :3].astype(np.int16)
    if not (3 <= y < pixels.shape[0] - 3 and 3 <= x < pixels.shape[1] - 3):
        return None
    for dx, dy in ((1, 0), (0, 1)):
        along = pixels[[y-3*dy, y+3*dy], [x-3*dx, x+3*dx], :3]
        if np.abs(along - center).max() > 2:
            continue
        sides = pixels[[y-2*dx, y+2*dx], [x-2*dy, x+2*dy], :3]
        delta = center - sides
        # Auf beiden Seiten muss derselbe Farbkanal heller bzw. dunkler sein.
        contrast = np.maximum(delta.min(axis=0), -delta.max(axis=0)).max()
        if contrast >= 24:
            # Bei einer geglätteten Linie kann der Klick auf einem halb
            # gedeckten Pixel liegen. In der Rundung ist die Farbe oft kräftiger.
            strong = np.clip(center + delta.sum(axis=0) // 2, 0, 255)
            return strong, int(contrast) // 2
    return None


class Segment:
    """Zusammenhängende Pixel mit ähnlicher Farbe zum Startpunkt."""
    def __init__(self, desktop, point, previous=None):
        # Nur die bisherige Maske behalten, nicht die vorigen Farbabstände.
        self.previous = previous
        self.x, self.y = x, y = point.x(), point.y()
        pixels = rgba(desktop)
        line = thin_line(pixels, x, y)
        self.connectivity = np.ones((3, 3), dtype=bool) if line else None
        self.distance = np.zeros(pixels.shape[:2], dtype=np.uint8)
        for channel in range(3):
            values = pixels[:, :, channel].astype(np.int16)
            seed = values[y, x].item()
            if line:
                lo, hi = sorted((seed, int(line[0][channel])))
                difference = np.maximum(values - hi, lo - values)
            else:
                difference = np.abs(values - seed)
            np.maximum(self.distance, difference, out=self.distance, casting="unsafe")
        sample = self.distance[max(0, y-96):y+97, max(0, x-96):x+97]
        self.threshold = line[1] if line else automatic_threshold(sample)

    def select(self):
        from scipy.ndimage import label

        labels, _ = label(self.distance <= self.threshold, structure=self.connectivity)
        region = labels == labels[self.y, self.x]
        if self.previous is not None:
            # Erst nach der Zusammenhangssuche vereinigen. So bleiben bei
            # Toleranzänderungen alle zuvor markierten Flächen unverändert.
            rect, alpha = self.previous
            region[rect.top():rect.bottom() + 1, rect.left():rect.right() + 1] |= alpha > 0
        rows = np.flatnonzero(region.any(axis=1))
        cols = np.flatnonzero(region.any(axis=0))
        left, right = int(cols[0]), int(cols[-1]) + 1
        top, bottom = int(rows[0]), int(rows[-1]) + 1
        rect = QRect(left, top, right - left, bottom - top)
        return rect, Cutout(region[top:bottom, left:right].astype(np.uint8) * 255)
