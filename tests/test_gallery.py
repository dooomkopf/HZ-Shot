"""Galerie ohne Zugriff auf den Desktop, echte Einstellungen oder Bildbetrachter."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt5.QtCore import QSettings
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import QApplication

from gallery import Gallery
from viewers import ViewerChoice


class GalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "Grüner Test.png"
        image = QPixmap(40, 20)
        image.fill()
        self.assertTrue(image.save(str(self.path)))
        settings = QSettings(str(self.folder / "test.ini"), QSettings.IniFormat)
        for mock in (patch("viewers.Gio", None), patch("viewers.QSettings", return_value=settings)):
            mock.start()
            self.addCleanup(mock.stop)

    def test_custom_viewer(self):
        program = self.folder / "Mein Betrachter"
        program.touch(mode=0o700)
        choice = ViewerChoice()
        with patch("viewers.QFileDialog.getOpenFileName", return_value=(str(program), "")):
            choice.choose(choice.count() - 1)
        restored = ViewerChoice()
        self.assertEqual(restored.currentData(), str(program))
        with patch("viewers.QProcess.startDetached", return_value=True) as launch:
            self.assertTrue(restored.open_image(self.path))
            launch.assert_called_once_with(str(program), [str(self.path)])
        program.unlink()
        self.assertEqual(ViewerChoice().currentData(), "")

    def test_feh_browses_folder_from_selected_image(self):
        choice = ViewerChoice()
        app = Mock()
        app.get_executable.return_value = "feh"
        choice.apps["feh.desktop"] = app
        choice.addItem("Feh", "feh.desktop")
        choice.addItem("Eigener Pfad", "/opt/bin/feh")
        for key, program in (("", "feh"), ("feh.desktop", "feh"), ("/opt/bin/feh", "/opt/bin/feh")):
            with self.subTest(key=key), patch("viewers.Gio") as gio, patch("viewers.QProcess.startDetached") as launch:
                gio.AppInfo.get_default_for_type.return_value = app
                choice.setCurrentIndex(choice.findData(key))
                choice.open_image(self.path)
                launch.assert_called_once_with(program, ["--sort", "mtime", "--start-at", str(self.path)])
        app.launch.assert_not_called()

    def test_double_click_cancels_copy(self):
        gallery = Gallery(self.folder, self.path)
        copied = []
        gallery.chosen.connect(lambda path, image: copied.append(path))
        item = gallery.grid.item(0)
        gallery.grid.itemClicked.emit(item)
        self.assertTrue(gallery.click_timer.isActive())
        with patch.object(gallery.viewer, "open_image", return_value=True) as launch:
            gallery.grid.itemDoubleClicked.emit(item)
            launch.assert_called_once_with(self.path)
        self.assertFalse(gallery.click_timer.isActive())
        self.assertEqual(copied, [])

    def test_single_click_copies_original(self):
        gallery = Gallery(self.folder, self.path)
        copied = []
        gallery.chosen.connect(lambda path, image: copied.append((path, image.width(), image.height())))
        gallery.grid.itemClicked.emit(gallery.grid.item(0))
        gallery.click_timer.timeout.emit()
        self.assertEqual(copied, [(self.path, 40, 20)])
