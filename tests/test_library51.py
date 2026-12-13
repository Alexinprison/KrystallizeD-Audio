"""Exercise the library, template exchange, drafts and PNG export in the real Qt window."""
from __future__ import annotations

from concurrent.futures import Future
import copy
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch, PropertyMock

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from krystallized.catalog import make
from krystallized.layout import load_layout, save_layout
from krystallized.pack_dialog import PackDialog
from krystallized.studio import Studio
from krystallized.template_library import _IMAGE
from krystallized.template_pack import inspect_pack


class LibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        args = ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"]
        cls.app = QApplication.instance() or QApplication(args)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        location = patch.object(Studio, "templates_folder", new_callable=PropertyMock,
                                return_value=self.folder / "templates")
        location.start()
        self.addCleanup(location.stop)
        warning = patch.object(QMessageBox, "warning")
        self.warning = warning.start()
        self.addCleanup(warning.stop)
        self.s = Studio()
        self.s.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.s.resize(1280, 720)
        self.s.show()
        self.addCleanup(self.close_editor)
        self.app.processEvents()

    def close_editor(self):
        self.s.finish_template(False)
        self.s.close()

    def wait_for(self, condition):
        end = time.monotonic() + 15
        while not condition():
            self.app.processEvents()
            time.sleep(.01)
            if time.monotonic() > end:
                self.fail("Timed out waiting for template thumbnails")

    def test_card_grid_search_resize_apply_undo_and_blank(self):
        s = self.s
        before = copy.deepcopy(s.scene)
        s.library_button.click()
        page = s.library
        cards = page.cards
        self.assertEqual(cards.count(), 10)
        self.wait_for(lambda: cards.item(9).data(_IMAGE) is not None)
        self.assertTrue(all(cards.item(i).data(_IMAGE) is not None for i in range(10)))
        for width in (760, 1312):
            s.resize(width, 560)
            self.app.processEvents()
            self.assertLessEqual(s.width(), width)
            for i in range(10):
                box = cards.visualItemRect(cards.item(i))
                self.assertGreaterEqual(box.left(), 0)
                self.assertLess(box.right(), cards.viewport().width())
        page.search.setText("赤夜")
        self.app.processEvents()
        items = [cards.item(i) for i in range(10) if not cards.item(i).isHidden()]
        self.assertEqual(len(items), 1)
        QTest.mouseClick(cards.viewport(), Qt.MouseButton.LeftButton,
                         pos=cards.visualItemRect(items[0]).center())
        self.assertEqual(s.scene.fx.theme, "noir")
        self.assertEqual(s.pages.currentIndex(), 0)
        s.undo()
        self.assertEqual(s.scene, before)
        s.template_menu()
        page.blank()
        self.assertTrue(s.editing)
        self.assertEqual(s.scene.composition, [])
        s.add_element("shape", "ring")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.assertFalse(s.close())
        s.template_menu()
        s.escape()
        self.assertEqual(len(s.scene.composition), 1)
        s.finish_template(False)
        self.assertEqual(s.scene, before)
        self.warning.assert_not_called()

    def test_finished_thumbnails_yield_and_ignore_old_page(self):
        s = self.s
        s.templates_folder.mkdir()
        for n in range(5):
            (s.templates_folder / f"{n}.json").touch()
        # Fast local lookups may be done before add_done_callback is called.
        finished = Future()
        finished.set_result(None)
        with patch.object(s.preview_pool, "submit", return_value=finished) as submit:
            s.template_menu(mine=True)
            self.assertEqual(submit.call_count, 1)
            s.show_editor()
            self.app.processEvents()
            self.assertEqual(submit.call_count, 1)

    def test_export_preview_cancel_install_rename_and_restore_draft(self):
        s = self.s
        s.begin_template(blank=True)
        s.add_element("shape", "ring")
        s.toggle_guides()
        pack = self.folder / "test.krystpack.zip"
        draft = copy.deepcopy(s.scene)
        def configure(dialog):
            self.assertFalse(dialog.snapshot.isChecked())
            dialog.name.setText("光环")
            dialog.author.setText("作者")
            dialog.snapshot.setChecked(True)
            return 1
        with patch.object(PackDialog, "exec", configure), patch.object(
                QFileDialog, "getSaveFileName", return_value=(str(pack), "")):
            s.share_template()
        info = inspect_pack(pack)
        self.assertTrue(info.preview)
        self.assertEqual(info.author, "作者")
        self.assertEqual(s.scene, draft)
        with patch.object(PackDialog, "exec", return_value=0):
            s.import_pack(pack)
        self.assertFalse(s.templates_folder.exists())
        with patch.object(PackDialog, "exec", return_value=1):
            s.import_pack(pack)
            s.import_pack(pack)
        self.assertTrue(s.library.mine)
        self.assertEqual(s.library.cards.count(), 2)
        self.assertEqual(s.library.cards.currentItem().text(), "光环 (2)")
        self.assertTrue(s.editing)
        self.assertEqual(s.scene, draft)
        self.wait_for(lambda: s.library.cards.item(1).data(_IMAGE) is not None)
        self.assertFalse(load_layout(s.templates_folder / "光环.json").fx.safe_area_debug)
        s.library.pick(s.library.cards.currentItem())
        self.assertEqual(s.template.name, "光环 (2)")
        s.undo()
        self.assertEqual(s.scene, draft)
        self.warning.assert_not_called()

    def test_plain_json_missing_media_and_invalid_pack_are_recoverable(self):
        s = self.s
        before = copy.deepcopy(s.scene)
        s.templates_folder.mkdir()
        doc = s.templates_folder / "没有预览.json"
        save_layout(s.scene, doc)
        s.template_menu(mine=True)
        s.library.pick(s.library.cards.item(0))
        self.assertEqual(s.template.name, doc.stem)
        doc.write_text("{}", encoding="utf-8")
        s.template_menu(mine=True)
        s.library.pick(s.library.cards.item(0))
        self.assertTrue(s.library.isVisible())
        invalid = self.folder / "broken.zip"
        invalid.write_bytes(b"not a package")
        s.import_pack(invalid)
        self.assertEqual(s.scene, before)
        self.assertEqual(self.warning.call_count, 2)

    def test_frame_export_and_image_layer_reframe(self):
        s = self.s
        s.begin_template(blank=True)
        png = self.folder / "source.png"
        Image.new("RGB", (120, 60), "green").save(png)
        s.insert(make("image", "fit", image=str(png)))
        with patch("krystallized.free_editor.pick_background", return_value=(
                "image", png, dict(media_x=.75, media_y=0., media_fit="fill", media_zoom=2.))):
            s.crop_selected()
        self.assertEqual(s.element().media_x, .75)
        self.assertEqual(s.element().style, "fill")
        out = self.folder / "export.png"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(out), "")):
            s.save_frame()
        with Image.open(out) as pic:
            self.assertEqual(pic.size, (1920, 1080))
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(png), "")):
            s.save_frame()
        self.warning.assert_called_once()
        with Image.open(png) as pic:
            self.assertEqual(pic.size, (120, 60))
        s.undo()
        self.assertEqual(s.element().style, "fit")
