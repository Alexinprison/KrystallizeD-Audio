"""Measure visual peak vs PCM transient after real H.264 / ALAC encoding and decoding."""
from __future__ import annotations

import sys
from pathlib import Path
import subprocess
import tempfile
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from krystallized.catalog import make
from krystallized.layout import theme_preset
from krystallized.project import Project
from krystallized.rhythm import BeatSettings, Segment, timed_analysis


def main():
    rate=48000
    duration=6
    times=np.r_[.137+np.arange(5)*60/127, 2.499+np.arange(6)*60/173, 4.5799+np.arange(3)*60/113]
    truth=np.rint(times*rate).astype(int)
    t=np.arange(round(.21*rate))/rate
    drum=(23000*np.exp(-22*t)*np.sin(2*np.pi*(57*t+1.3*(1-np.exp(-75*t))))).astype('<i2')
    pcm=np.zeros(duration*rate,dtype='<i2')
    for i in truth:
        pcm[i:i+len(drum)]=drum
    with tempfile.TemporaryDirectory() as folder:
        src=Path(folder)/'tempo.wav'
        with wave.open(str(src),'wb') as f:
            f.setparams((1,2,rate,len(pcm),'NONE',''))
            f.writeframes(pcm.tobytes())
        project=Project.open(src)
        layout=theme_preset()
        layout.composition=[make("shape","rect",opacity=0.,amount=1.,driver="kick",target="opacity",
                                 color="#FFFFFF",color2="#FFFFFF",glow=0.)]
        original=project.analysis
        settings = BeatSettings('manual', segments=[Segment(.137,127), Segment(2.499,173), Segment(4.5799,113)])
        # Use the isolated synthetic track as the audio source. Disabling
        # smoothing keeps the level peak tied to its actual analysis window.
        project.analysis = timed_analysis(original, settings, original)
        layout.fx.push_smoothing = 0.
        layout.fx.midi_events = tuple((float(t), 36, 127, .08) for t in times)
        for key in ("auto", "sync", "audio", "trigger"):
            print(key, '127 -> 173 -> 113 BPM')
            layout.fx.beat_source = key
            path=src.with_suffix(".mp4")
            project.export(path,layout,'final',audio_mode="alac")
            args=[project.ffmpeg,'-v','error','-xerror','-nostdin','-i',path]
            decoded=subprocess.check_output([*args,'-map','0:a:0','-f','s16le','-'])
            assert decoded==pcm.tobytes(), 'Decoded PCM differs'
            frames=subprocess.check_output([*args,'-map','0:v:0','-vf','crop=16:16,scale=1:1',
                              '-fps_mode','passthrough','-pix_fmt','gray','-f','rawvideo','-'])
            luma=np.frombuffer(frames,np.uint8)
            assert len(luma)==duration*60, 'Unexpected frame count'
            errors=[]
            for idx in truth:
                center=round(idx/rate*60)
                peak=int(np.argmax(luma[center-5:center+6]))+center-5
                error=(peak/60-idx/rate)*1000
                errors.append(abs(error))
                print(f'{idx/rate:.4f}s, frame {peak}, peak luma {luma[peak]}, {error:+.2f}ms')
                assert luma[peak]>100
            print(f'{len(errors)} hits, 1080p60, PCM bit-exact, median {np.median(errors):.2f}ms, max {max(errors):.2f}ms')
            assert max(errors)<=1000/60+.01
            path.unlink()


if __name__=='__main__':
    main()
