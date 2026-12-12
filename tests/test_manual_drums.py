"""Application-independent checks for the drum editor and the streaming renderer."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
import wave

import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from krystallized.manual_drums import DrumEditor, write_drums
from krystallized.studio_widgets import setup


class DrumSynthTests(unittest.TestCase):
    def test_voices_and_length(self):
        with TemporaryDirectory() as folder:
            target = Path(folder)/"鼓.wav"
            hits = [(.95,"kick",1.),(0.1,"kick",.3),(1.5,"hat",.8),(2.1,"snare",.8)]
            progress = []
            write_drums(hits,2.5,target,progress.append,Event())
            with wave.open(str(target),"rb") as src:
                self.assertEqual((src.getframerate(),src.getnchannels(),src.getsampwidth()),(44100,1,2))
                self.assertEqual(src.getnframes(),110250)
                signal = np.frombuffer(src.readframes(src.getnframes()),"<i2").astype(float)
            def energy(t):
                return np.mean(signal[round(t*44100):round((t+.05)*44100)]**2)
            self.assertEqual(energy(0),0)
            self.assertGreater(energy(.95),2*energy(.1))
            self.assertGreater(energy(1.01),1e5)  # Kick decays across a block boundary.
            self.assertGreater(energy(1.5),1e5)
            self.assertGreater(energy(2.1),1e5)
            self.assertEqual(progress,sorted(progress))
            self.assertEqual(progress[-1],1.)

    def test_cancel_long_mix_preserves_output(self):
        with TemporaryDirectory() as folder:
            target = Path(folder)/"existing.wav"
            target.write_bytes(b"original")
            cancel = Event()
            with self.assertRaises(InterruptedError):
                write_drums([(0,"kick",1.)],4*3600,target,lambda _:cancel.set(),cancel)
            self.assertEqual(target.read_bytes(),b"original")
            self.assertEqual(list(target.parent.iterdir()),[target])


class DrumEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        args = ["test","-platform","offscreen"] if os.name=="posix" else ["test"]
        cls.app = QApplication.instance() or QApplication(args)
        setup(cls.app)

    def setUp(self):
        host = self.host = QWidget()
        host.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        host.duration,host.position = 16.,0.
        host.manual_hits = [(9.5,"hat",.75)]
        host.raw_analysis = SimpleNamespace(rms=np.zeros(960), wave=np.zeros((960,3)),
                                            beat=np.zeros(960), fps=60)
        host.song = SimpleNamespace(analysis=SimpleNamespace(beat_times=np.r_[0.,.5,1.,1.25,1.5]))
        self.d = DrumEditor(host)
        self.d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.d.show()
        self.app.processEvents()

    def tearDown(self):
        self.d.close()
        self.host.deleteLater()
        self.app.processEvents()

    def test_grid_input_and_drag(self):
        d = self.d
        self.assertEqual(d.snap(.241),.25)
        self.assertEqual(d.snap(1.12),1.125)
        roll = d.roll
        def spot(time):
            return QPoint(round(roll.x(time)),round(roll.top+roll.lane()/2))
        left = Qt.MouseButton.LeftButton
        QTest.mouseClick(roll,left,pos=spot(.26))
        self.assertEqual(d.selected,(.25,"kick"))
        QTest.mousePress(roll,left,pos=spot(.25))
        QTest.mouseMove(roll,spot(.74))
        QTest.mouseRelease(roll,left,pos=spot(.74))
        self.assertEqual(d.selected,(.75,"kick"))
        d.strength.setValue(65)
        self.assertEqual(d.notes[d.selected],.65)
        QTest.mouseClick(roll,Qt.MouseButton.RightButton,pos=spot(.75))
        self.assertNotIn((.75,"kick"),d.notes)
        d.revert()
        d.voice.select("snare")
        d.time.setText("0.314")
        d.exact(False)
        d.accept()
        self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        self.assertEqual(d.hits,[(.314,"snare",.65),(.75,"kick",.65),(9.5,"hat",.75)])
        self.assertEqual(self.host.manual_hits,[(9.5,"hat",.75)])

    def test_free_zoom_and_fill(self):
        d = self.d
        d.grid.select(0)
        d.divide()
        self.assertEqual(d.snap(.243),.243)
        d.zoom(.5,1.)
        self.assertEqual(d.span,4.)
        d.grid.select(4)
        d.divide()
        d.populate()
        self.assertIn((1.0625,"kick"),d.notes)
        d.revert()
        self.assertEqual(len(d.notes),1)
        d.time.setText("NaN")
        d.exact(False)
        self.assertEqual(len(d.notes),1)
