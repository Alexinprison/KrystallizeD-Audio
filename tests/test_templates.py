"""Template edit boundaries, old files, scene control and camera integration."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from krystallized.camera_dialog import CameraDialog
from krystallized.layout import load_layout, save_layout, theme_preset
from krystallized.render import Renderer
from krystallized.studio import Studio
from krystallized.templates import editable

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        args = ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"]
        cls.app = QApplication.instance() or QApplication(args)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.root = Path(tmp.name)
        self.addCleanup(tmp.cleanup)
        self.s = Studio()
        self.addCleanup(self.s.close)
        self.s.resize(1280,720)
        self.s.show()
        self.app.processEvents()

    def test_draft_isolated_apply_cancel_undo_reset_and_reopen(self):
        s = self.s
        original = copy.deepcopy(s.scene)
        self.assertTrue(s.layer_stack.add.isHidden())
        s.free_shortcut("delete")
        s.layer_action("duplicate")
        s.reorder(s.selected, 0)
        self.assertEqual(s.scene, original)
        s.set_property("x", .74)
        s.edit_template.click()
        self.assertFalse(s.layer_stack.add.isHidden())
        s.add_element("text","bpm")
        self.assertEqual(len(s.scene.composition),11)
        s.cancel_template.click()
        self.assertEqual(s.element().x,.74)
        s.undo()
        self.assertEqual(s.scene, original)
        s.begin_template(blank=True)
        s.add_element("shape","ring")
        s.set_property("scale",1.32)
        s.apply_template.click()
        self.assertFalse(s.editing)
        self.assertEqual(len(s.scene.composition),1)
        s.set_property("scale",.25)
        s.inspector.controls["scale"].reset()
        self.assertEqual(s.element().scale,1.32)
        s.set_property("driver","bass")
        s.layer_stack.reset.click()
        self.assertEqual(s.element().driver, "none")
        self.assertEqual(s.element().scale,1.32)
        s.begin_template()
        s.layer_action("duplicate")
        s.cancel_template.click()
        self.assertEqual(len(s.scene.composition),1)
        s.begin_template()
        s.add_element("light","beam")
        path=self.root/"模板 文件.json"
        with patch.object(QFileDialog,"getSaveFileName",return_value=(str(path),"")):
            s.save_template()
        self.assertFalse(s.editing)
        self.assertEqual(s.scene,load_layout(path))
        s.undo()
        self.assertEqual(len(s.scene.composition),1)
        s.redo()
        self.assertEqual(s.template.name, "模板 文件")
        s.set_theme("prism")
        s.import_template(path)
        self.assertEqual(s.scene,load_layout(path))

    def test_old_shockwave_and_light_migrate(self):
        s = self.s
        path = self.root/"old.json"
        save_layout(s.scene,path)
        raw = json.loads(path.read_text(encoding="utf8"))
        raw["fx"]["shockwave"]=.96
        raw["composition"].append(dict(kind="light",style="ripple",uid="old"))
        path.write_text(json.dumps(raw),encoding="utf8")
        s.import_template(path)
        self.assertFalse(hasattr(s.scene.fx,"shockwave"))
        self.assertEqual(len(s.scene.composition),10)
        self.assertTrue(all(e.style!="ripple" for e in s.scene.composition))
        save_layout(s.scene,path)
        self.assertNotIn("shockwave",path.read_text(encoding="utf8"))

    def test_old_json_parity_and_template_reflow(self):
        s=self.s
        path=EXAMPLES/"eclipse.json"
        s.import_template(path)
        original=load_layout(path)
        self.assertEqual(len(s.scene.composition),10)
        def frame(scene):
            return Renderer(s.song.analysis, s.song.track, scene, (640,360)).frame(6.05).tobytes()
        reference=frame(original)
        self.assertEqual(frame(s.scene),reference)
        s.edit_template.click()
        self.assertEqual(frame(s.scene),reference)
        s.set_value("mode","ring")
        original.switch_mode("ring")
        self.assertEqual(frame(s.scene),frame(original))
        self.assertNotEqual(frame(s.scene),reference)
        s.set_value("mode","bars")
        self.assertEqual(frame(s.scene),reference)
        s.layer_action("convert")
        self.assertFalse(s.element().native)
        self.assertNotEqual(frame(s.scene),reference)
        s.undo()
        self.assertEqual(frame(s.scene),reference)
        s.set_property("x",.123)
        s.set_value("mode","ring")
        self.assertEqual(s.element().x,.123)
        s.finish_template(False)
        self.assertEqual(frame(s.scene),reference)
        for key in ("prism","voltage","eclipse","legacy"):
            base=theme_preset(key)
            scene=editable(copy.deepcopy(base))
            base.set_align("center")
            scene.set_align("center")
            self.assertEqual(frame(scene),frame(base))

    def test_replacing_background_releases_old_file(self):
        from PIL import Image
        s=self.s
        s.set_theme("prism")
        source=self.root/"旧背景.png"
        Image.new("RGB",(64,64),"pink").save(source)
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(source),"")):
            QTimer.singleShot(30, lambda: QApplication.activeModalWidget().accept())
            s.change_background()
        self.assertEqual(s.scene.composition[0].image,str(source.resolve()))
        s.set_value("background","gradient")
        source.unlink()
        path=self.root/"new.json"
        save_layout(s.scene,path)
        self.assertEqual(load_layout(path).composition[0].style,"gradient")
        self.assertNotIn("旧背景",path.read_text(encoding="utf8"))

    def test_curve_commit_undo_and_json(self):
        s=self.s
        def accept():
            dialog=QApplication.activeModalWidget()
            dialog.choose("linear")
            dialog.threshold.setValue(-23.5)
            dialog.amount.setValue(54)
            dialog.confirm.click()
        QTimer.singleShot(30,accept)
        s.edit_camera()
        self.assertEqual(s.scene.fx.push_curve,[[0.,1.]])
        self.assertEqual(s.scene.fx.push_threshold,-23.5)
        self.assertEqual(s.scene.fx.push,.54)
        s.undo()
        self.assertEqual(s.scene.fx.push_curve,[])
        s.redo()
        path=self.root/"curves.json"
        save_layout(s.scene,path)
        self.assertEqual(load_layout(path),s.scene)
        with patch.object(CameraDialog,"exec",return_value=0):
            s.edit_camera()
        self.assertEqual(s.scene,load_layout(path))
        raw=json.loads(path.read_text(encoding="utf8"))
        raw["fx"]["push_curve"]=[[-20,.98],[-30,.88]]
        path.write_text(json.dumps(raw),encoding="utf8")
        with patch.object(QMessageBox,"warning") as warning:
            s.import_template(path)
            warning.assert_called_once()
        self.assertEqual(s.scene.fx.push_threshold,-23.5)
