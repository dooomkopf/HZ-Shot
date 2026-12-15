"""Winkelanzeige im Auswahlfenster, unabhängig von der Aufnahmemaske."""
from math import atan2, cos, degrees, radians, sin

from PyQt5.QtCore import QPoint, QRect, Qt
from PyQt5.QtGui import QColor, QPainter, QPen


def degree_text(angle):
    value = f"{round(angle, 1) or 0:.1f}".removesuffix(".0")
    return value.replace(".", ",") + "°"


def bearing(vector):
    # Die Bildschirmkoordinate y wächst nach unten. Positive Winkel zeigen nach oben.
    return degrees(atan2(-vector.y(), vector.x()))


def turn(incoming, outgoing):
    cross = incoming.y() * outgoing.x() - incoming.x() * outgoing.y()
    dot = incoming.x() * outgoing.x() + incoming.y() * outgoing.y()
    return degrees(atan2(cross, dot))


def live_angles(points, pointer):
    """Richtung der aktuellen Kante und kleinerer Öffnungswinkel am letzten Punkt."""
    if not points:
        return ""
    index = len(points) - 1
    if pointer == points[index]:
        index -= 1
    if index < 0:
        return ""
    edge = pointer - points[index]
    text = "Kante " + degree_text(bearing(edge))
    if index:
        angle = 180 - abs(turn(points[index] - points[index - 1], edge))
        text += "   Ecke " + degree_text(angle)
    return text


def corners(vertices):
    """Je Ecke Position, Startwinkel und gerichteter Innenbogen in Grad."""
    if len(vertices) < 3:
        return []
    # Vorzeichen der doppelten Fläche bestimmt die Umlaufrichtung (y nach unten).
    area = sum(p.x() * vertices[i - 1].y() - p.y() * vertices[i - 1].x()
               for i, p in enumerate(vertices))
    if area == 0:
        return []
    direction = 1 if area > 0 else -1
    result = []
    for i, point in enumerate(vertices):
        incoming = point - vertices[i - 1]
        outgoing = vertices[(i + 1) % len(vertices)] - point
        if not incoming.isNull() and not outgoing.isNull():
            sweep = direction * 180 - turn(incoming, outgoing)
            result.append((point, bearing(outgoing), sweep))
    return result


def paint_angles(painter, origin, angles, bounds, bar):
    """Bögen und Beschriftungen auf der Winkelhalbierenden platzieren."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    metrics = painter.fontMetrics()
    occupied = [bar]
    mint = QColor("#62f5a6")
    dark = QColor(12, 27, 35, 228)
    for vertex, start, sweep in angles:
        point = origin + vertex
        arc = QRect(point.x() - 13, point.y() - 13, 26, 26)
        for color, width in ((dark, 3), (mint, 1)):
            painter.setPen(QPen(color, width))
            painter.drawArc(arc, round(start * 16), round(sweep * 16))
        text = degree_text(abs(sweep))
        box = QRect(0, 0, metrics.horizontalAdvance(text) + 12, metrics.height() + 4)
        mid = radians(start + sweep / 2)
        for distance in (39, 65, -35, -61):
            box.moveCenter(point + QPoint(round(distance * cos(mid)), -round(distance * sin(mid))))
            if bounds.contains(box) and not any(box.intersects(r) for r in occupied):
                if distance != 39:
                    painter.setPen(QPen(mint, 1))
                    painter.drawLine(point, box.center())
                painter.setPen(QPen(mint, 1))
                painter.setBrush(dark)
                painter.drawRoundedRect(box, 5, 5)
                painter.setPen(Qt.white)
                painter.drawText(box, Qt.AlignCenter, text)
                occupied.append(box.adjusted(-2, -2, 2, 2))
                break
    painter.restore()
