"""Prüft Geometrie und Masken ohne Zugriff auf den echten Desktop."""
import os
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
from PyQt5.QtCore import QPoint, QRect, QSize
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QApplication

from angles import corners
from selection import constrained_rect, parse_pixels, parse_ratio
from shapes import Cutout, Segment, invert_selection, polygon_mask


def setUpModule():
    global app
    app = QApplication.instance() or QApplication([])


class FormatTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(parse_ratio("16 9"), (16, 9))
        self.assertEqual(parse_ratio("1,85"), parse_ratio("1.85 1"))
        self.assertEqual(parse_pixels("300px 400px", QSize(800, 600)), QSize(300, 400))
        with self.assertRaises(ValueError):
            parse_pixels("801px 300px", QSize(800, 600))

    def test_format_examples(self):
        for text, ratio in (("4/3", (4, 3)), ("16:9", (16, 9)), ("1.5", (3, 2)), ("300 400", (3, 4))):
            self.assertIsNone(parse_pixels(text, QSize(1920, 1080)))
            self.assertEqual(parse_ratio(text), ratio)
        for text in ("100px 200px", "100px/200px", "100px:200px", "100px x 200px"):
            self.assertEqual(parse_pixels(text, QSize(1920, 1080)), QSize(100, 200))
        for text in ("16::9", "4/0", "1/2/3"):
            with self.assertRaises(ValueError):
                parse_ratio(text)

    def test_resize_to_screen_edge(self):
        screen = QRect(0, 0, 1920, 1080)
        base = QRect(0, 0, 160, 90)
        self.assertEqual(constrained_rect(screen, base, "se", 2500, 1500, (16, 9)), screen)


class MaskTests(unittest.TestCase):
    screen = QRect(0, 0, 800, 600)

    def test_rectangle_includes_both_endpoints(self):
        points = [QPoint(200, 210), QPoint(300, 210), QPoint(300, 310), QPoint(200, 310)]
        rect, mask = polygon_mask(points, self.screen, measure=True)
        self.assertEqual(rect, QRect(200, 210, 101, 101))
        self.assertTrue(np.all(mask.alpha == 255))

    def test_concave_shape_and_repeat(self):
        points = [QPoint(0, 0), QPoint(100, 0), QPoint(100, 40),
                  QPoint(40, 40), QPoint(40, 90), QPoint(0, 90)]
        for order in (points, points[::-1]):
            rect, mask = polygon_mask(order, self.screen, measure=True)
            self.assertEqual(sorted(abs(a) for _, _, a in corners(order)), [90] * 5 + [270])
            expected = np.full((91, 101), 255, dtype=np.uint8)
            expected[41:, 41:] = 0
            np.testing.assert_array_equal(mask.alpha, expected)
            np.testing.assert_array_equal(Cutout.decode(mask.encode(), rect, order).alpha, expected)

    def test_mixed_edges(self):
        points = [QPoint(0, 0), QPoint(100, 0), QPoint(100, 42), QPoint(40, 42), QPoint(0, 87)]
        _, mask = polygon_mask(points, self.screen, measure=True)
        self.assertTrue(np.all(mask.alpha[42, 40:] == 255))
        self.assertTrue(np.all(mask.alpha[:, 0] == 255))
        slope = mask.alpha[43:, :40]
        self.assertTrue(np.any((slope > 0) & (slope < 255)))

    def test_segment_excludes_disconnected_pixels_and_holes(self):
        image = QPixmap(100, 100)
        image.fill(QColor("black"))
        painter = QPainter(image)
        painter.fillRect(10, 10, 50, 50, QColor("white"))
        painter.fillRect(20, 20, 10, 10, QColor("black"))
        painter.fillRect(90, 90, 10, 10, QColor("white"))
        painter.end()
        rect, mask = Segment(image, QPoint(12, 12)).select()
        self.assertEqual(rect, QRect(10, 10, 50, 50))
        self.assertEqual(mask.alpha[15, 15], 0)
        self.assertEqual(mask.alpha[2, 2], 255)

    def test_add_regions_and_adjust_last_tolerance(self):
        image = QPixmap(100, 100)
        image.fill(QColor("black"))
        painter = QPainter(image)
        painter.fillRect(60, 60, 20, 20, QColor("red"))
        painter.fillRect(10, 10, 10, 10, QColor("red"))
        painter.fillRect(30, 30, 10, 10, QColor("blue"))
        painter.fillRect(40, 30, 10, 10, QColor(0, 0, 235))
        painter.end()
        first, red = Segment(image, QPoint(65, 65)).select()
        both, reds = Segment(image, QPoint(12, 12), (first, red.alpha)).select()
        blue = Segment(image, QPoint(32, 32), (both, reds.alpha))
        for tolerance, expected in ((0, 600), (20, 700), (5, 600)):
            blue.threshold = tolerance
            rect, mask = blue.select()
            self.assertEqual(rect, QRect(10, 10, 70, 70))
            self.assertEqual(np.count_nonzero(mask.alpha), expected)
            self.assertEqual(mask.alpha[0, 0], 255)
            self.assertEqual(mask.alpha[-1, -1], 255)
            self.assertEqual(mask.alpha[15, 15], 0)

    def test_fill_preserves_corners_gap_and_original(self):
        outer = np.zeros((30, 60), dtype=np.uint8)
        outer[4:26, 1:25] = outer[1:29, 4:22] = 255
        outer[2:25, 30:58] = 255
        border = outer.copy()
        border[5:25, 5:21] = border[4:23, 32:56] = 0
        mask = Cutout(border.copy())
        np.testing.assert_array_equal(mask.filled().alpha, outer)
        np.testing.assert_array_equal(mask.alpha, border)
        # Ein offener Rahmen bleibt offen, der andere wird gefüllt.
        border[1:6, 10] = 0
        outer[:, :25] = border[:, :25]
        np.testing.assert_array_equal(Cutout(border).filled().alpha, outer)

    def test_fill_antialiased_window_frame(self):
        image = QPixmap(620, 480)
        image.fill(QColor("#354563"))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#ccd4eb"), 1))
        painter.setBrush(QColor("#1e2740"))
        painter.drawRoundedRect(QRect(90, 130, 470, 300), 24, 24)
        painter.end()
        for point in (QPoint(245, 130), QPoint(90, 224)):
            rect, border = Segment(image, point).select()
            filled = border.filled()
            self.assertLessEqual(rect.width(), 472)
            self.assertEqual(filled.alpha[0, 0], 0)
            self.assertEqual(filled.alpha[150, 200], 255)
            self.assertEqual(border.alpha[150, 200], 0)

    def test_invert_rectangle_and_empty_selection(self):
        rect = QRect(5, 7, 100, 120)
        bounds, mask = invert_selection(self.screen, rect)
        self.assertEqual(bounds, self.screen)
        self.assertEqual(np.count_nonzero(mask.alpha), 800 * 600 - 100 * 120)
        self.assertEqual(mask.alpha[7, 5], 0)
        self.assertEqual(mask.alpha[126, 104], 0)
        self.assertEqual(mask.alpha[127, 105], 255)
        self.assertEqual(invert_selection(self.screen, self.screen), (QRect(), None))

    def test_invert_background_and_partial_transparency(self):
        background = np.full((600, 800), 255, dtype=np.uint8)
        background[24:64, 10:37] = 0
        background[50, 20] = 60
        background[24, 10] = 255
        rect, mask = invert_selection(self.screen, self.screen, Cutout(background))
        self.assertEqual(rect, QRect(10, 24, 27, 40))
        self.assertEqual(mask.alpha[26, 10], 195)
        self.assertEqual(mask.alpha[0, 0], 0)
        restored_rect, restored = invert_selection(self.screen, rect, mask)
        self.assertEqual(restored_rect, self.screen)
        np.testing.assert_array_equal(restored.alpha, background)
