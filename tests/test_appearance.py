"""5.1 Qt colour, local type and crop controls against the live studio."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from krystallized.color_font import ColorFontDialog, FontPickerDialog
from krystallized.crop_dialog import CropDialog
from krystallized.studio import Studio
from krystallized.typography import FONTS


class AppearanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        args = ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"]
        cls.app = QApplication.instance() or QApplication(args)

    def studio(self):
        studio = Studio()
        self.addCleanup(studio.close)
        return studio

    def test_live_frame_staged_changes_and_single_undo(self):
        studio = self.studio()
        dialog = ColorFontDialog(studio)
        self.addCleanup(dialog.close)
        dialog.resize(700, 410)
        dialog.show()
        self.app.processEvents()
        self.assertLessEqual(dialog.height(), 450)
        self.assertGreater(dialog.numbers["r"].lineEdit().width(), 36)
        dialog.numbers["brightness"].setValue(80)
        dialog.targets.buttons["background"].click()
        dialog.sliders["hue"].setValue(-45)
        dialog.targets.buttons["motion"].click()
        dialog.isolate("r")
        # Waiting here also exercises coalescing while the first render runs.
        for _ in range(2):
            if dialog.future is None:
                break
            dialog.future.result(timeout=15)
            dialog.poll()
        self.assertIsNone(dialog.future)
        self.assertIsNotNone(dialog.before)
        self.assertNotEqual(dialog.before, dialog.after)
        self.assertTrue(dialog.compare.isEnabled())
        self.assertEqual(studio.scene.fx.cover_grade, {})
        self.assertEqual(studio.past, [])
        dialog.select_target("font")
        dialog.set_font("artist_font", str(FONTS/"Lora-Variable.ttf"))
        dialog.confirm.click()
        self.assertEqual(len(studio.past), 1)
        self.assertEqual(studio.scene.fx.cover_grade, {"brightness": .8})
        self.assertEqual(studio.scene.fx.background_grade, {"hue": -45})
        self.assertEqual(studio.scene.fx.motion_grade, {"g": 0., "b": 0.})
        self.assertTrue(studio.scene.fx.artist_font)
        self.assertEqual(studio.scene.fx.title_font, "")
        studio.undo()
        self.assertEqual(studio.scene.fx.artist_font, "")
        self.assertEqual(studio.scene.fx.background_grade, {})
        self.assertEqual(studio.scene.fx.motion_grade, {})
        studio.redo()
        self.assertEqual(studio.scene.fx.cover_grade, {"brightness": .8})

    def test_keyboard_edit_reset_and_cancel_leave_draft_intact(self):
        studio = self.studio()
        studio.begin_template()
        studio.scene.fx.title_font = str(FONTS/"Orbitron-Variable.ttf")
        def exercise(dialog):
            self.assertEqual(dialog.target, "font")
            dialog.set_font("title_font", "")
            dialog.targets.buttons["motion"].click()
            num = dialog.numbers["contrast"]
            num.selectAll()
            QTest.keyClicks(num, "165")
            QTest.keyClick(num, Qt.Key.Key_Return)
            self.assertEqual(dialog.changes()["motion_grade"], {"contrast": 1.65})
            dialog.sliders["contrast"].reset.emit()
            self.assertEqual(num.value(), 100)
            dialog.isolate("b")
            dialog.reset_grade()
            self.assertEqual(dialog.changes()["motion_grade"], {})
            dialog.sliders["hue"].setValue(90)
            dialog.reject()
        with patch.object(ColorFontDialog, "exec", exercise):
            studio.open_color_editor("font")
        self.assertEqual(studio.scene.fx.motion_grade, {})
        self.assertTrue(studio.scene.fx.title_font)
        self.assertEqual(studio.past, [])
        self.assertTrue(studio.editing)
        studio.finish_template(False)

    def test_font_search_and_browse_preview_use_the_file(self):
        files = [FONTS/"Orbitron-Variable.ttf", FONTS/"Lora-Variable.ttf"]
        with patch("krystallized.color_font._font_files", return_value=files):
            dialog = FontPickerDialog(None, "", "Song")
        self.addCleanup(dialog.close)
        dialog.search.setText("LORA variable")
        self.assertEqual(dialog.path, str(files[1]))
        self.assertFalse(dialog.preview.pixmap().isNull())
        dialog.search.setText("missing font")
        self.assertEqual(dialog.path, "")
        self.assertFalse(dialog.confirm.isEnabled())
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(files[0]), "")):
            dialog.browse()
        self.assertEqual(dialog.path, str(files[0]))
        dialog.pick(str(FONTS/"missing.ttf"))
        self.assertFalse(dialog.confirm.isEnabled())

    def test_square_crop_keeps_original_and_undo(self):
        studio = self.studio()
        image = Image.new("RGB", (500, 180), "red")
        image.paste("blue", (250, 0, 500, 180))
        studio.song.track.cover = image
        def crop(dialog):
            self.assertEqual(dialog.preview.ratio, 1.)
            dialog.scale.setValue(175)
            dialog.values["media_x"] = 0.
            dialog.confirm.click()
            return dialog.result()
        with patch.object(CropDialog, "exec", return_value=0):
            studio.change_cover(reframe=True)
        self.assertEqual(studio.past, [])
        with patch.object(CropDialog, "exec", crop):
            studio.change_cover(reframe=True)
        self.assertEqual(studio.song.track.cover.size, (1024, 1024))
        self.assertEqual(studio.song.track.cover.getpixel((512,512)), (255, 0, 0))
        studio.undo()
        self.assertIs(studio.song.track.cover, image)
        self.assertEqual(image.getpixel((420, 110)), (0, 0, 255))

    def test_image_layer_crop_keyboard_and_transparent_preview(self):
        image = Image.new("RGBA", (120, 80), (255, 0, 0, 0))
        dialog = CropDialog(None, Path("art.png"), "image", image=image, image_layer=True)
        self.addCleanup(dialog.close)
        self.assertIn("透明", dialog.hint.text())
        dialog.preview.grab()
        QTest.keyClick(dialog.preview, Qt.Key.Key_Right)
        self.assertGreater(dialog.values["media_x"], .5)
        dialog.reset()
        self.assertEqual(dialog.values["media_x"], .5)
