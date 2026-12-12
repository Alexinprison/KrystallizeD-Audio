"""Offline timing. Beat/bar estimates, musical cues and sample-aligned tempo maps."""
from __future__ import annotations

from dataclasses import dataclass,field,replace
from functools import lru_cache
import math
from pathlib import Path
import numpy as np


@dataclass
class Segment:
    start: float = 0.
    bpm: float = 120.


@dataclass
class BeatSettings:
    mode: str = "auto"
    offset: float = 0.
    segments: list[Segment] = field(default_factory=list)
    drums: bool = False
    drum_offset: float = 0.
    hits: list[tuple[float, str, float]] = field(default_factory=list)

    def validate(self):
        if self.mode not in ("auto","manual") or type(self.drums)!=bool:
            raise ValueError("节拍模式无效。")
        if not -500<=self.offset<=500 or not -600000<=self.drum_offset<=600000:
            raise ValueError("时间偏移超出范围。")
        if not isinstance(self.hits, list) or len(self.hits)>250000:
            raise ValueError("手绘鼓点列表无效或过长。")
        for hit in self.hits:
            if (not isinstance(hit,(tuple,list)) or len(hit)!=3 or
                    hit[1] not in ("kick","snare","hat") or
                    type(hit[0]) not in (int,float) or not 0<=hit[0]<864000 or
                    type(hit[2]) not in (int,float) or not 0<=hit[2]<=1):
                raise ValueError("鼓点时间、音色或力度超出范围。")
        last = -1.
        if len(self.segments)>1000 or (self.mode=="manual" and not self.segments):
            raise ValueError("手动模式至少需要一段速度，最多可设 1000 段。")
        for part in self.segments:
            if not 0<=part.start<864000 or part.start<=last or not 30<=part.bpm<=320:
                raise ValueError("分段起点需依次递增，速度范围为 30–320 BPM。")
            last=part.start
        return self

    def tempo_at(self, seconds, default=0.):
        if self.mode=="manual" and self.segments:
            return next((s.bpm for s in reversed(self.segments) if s.start+self.offset/1000<=seconds),
                        self.segments[0].bpm)
        return default

    def grid(self,duration):
        self.validate()
        events=[]
        for j,s in enumerate(self.segments):
            end=self.segments[j+1].start if j+1<len(self.segments) else duration
            end=min(end, duration-min(0.,self.offset/1000))
            if s.start>=end:
                continue
            # Each time is computed from the section origin, never by stepping
            # the rounded frame interval. This avoids drift at fractional BPM.
            n=math.ceil((end-s.start)*s.bpm/60-1e-9)
            events.extend(s.start+np.arange(n)*60/s.bpm)
        return np.asarray(events,dtype=np.float64)+self.offset/1000


def settings_from(data):
    if not isinstance(data,dict) or "mode" not in data:
        raise ValueError("无效节拍参数。")
    value=BeatSettings(**data)
    value.segments=[Segment(**d) for d in value.segments]
    value.validate()
    value.hits=sorted(tuple(h) for h in value.hits)
    return value


def _curve(level,fps):
    env=level.astype(np.float32).copy()
    for j in range(1,len(env)):
        env[j]=max(env[j],env[j-1]*.88**(60/fps))
    return env


def timed_analysis(raw,settings,stem=None):
    """Return feature views. Audio playback and final muxing still use the mix."""
    settings.validate()
    follow_drums = settings.drums and stem is not None
    aa=stem if follow_drums else raw
    if aa is raw and stem is None and settings.mode=="auto" and not settings.offset and not settings.hits:
        return raw
    n=len(raw.rms)
    fps=raw.fps
    # prepare_stem has already applied drum_offset to the PCM samples.
    # Keep the separate global visual offset fractional until render time.
    db = stem.rms_db if follow_drums else None
    if follow_drums and db is None:
        # A metadata-only view has no measured drum level yet.
        db = np.broadcast_to(np.float32(-120.), (n,))
    if db is not None and len(db) != n:
        db = np.pad(db[:n], (0, max(0, n-len(db))), constant_values=-120.)
    if len(aa.rms)!=n:
        def fit(x):
            if len(x)>=n:
                return x[:n]
            return np.pad(x,[(0,n-len(x))]+[(0,0)]*(x.ndim-1))
        aa=replace(aa,rms_db=db,**{k:fit(getattr(aa,k)) for k in
                   ("wave","spectrum","rms","onset","beat","pulse","centroid","chroma","bass","beat_strength")})
    auto=settings.mode=="auto"
    hand=None
    if settings.hits:
        hand=np.zeros(n,np.float32)
        for seconds,_,velocity in settings.hits:
            at=seconds+settings.drum_offset/1000
            if 0<=at<raw.duration:
                slot=min(n-1,round(at*fps))
                hand[slot]=max(hand[slot],velocity)
    if auto:
        points=getattr(aa,"beat_times",None)
        if points is None:
            points=np.flatnonzero(aa.beat)/fps
        times=points+settings.offset/1000
    else:
        times=settings.grid(raw.duration)
    if auto and settings.drums and hand is not None:
        times=np.unique([time+(settings.drum_offset+settings.offset)/1000 for time,_,v in settings.hits if v>0])
    times=times[(times>=0)&(times<raw.duration)]
    ix=np.clip(np.rint(times*fps).astype(int),0,n-1)
    beat=np.zeros(n,bool)
    beat[ix]=True
    if auto:
        indices=np.rint(np.arange(n)-settings.offset*fps/1000).astype(int)
        strength=np.zeros(n,np.float32)
        valid=(indices>=0)&(indices<n)
        strength[valid]=aa.beat_strength[indices[valid]]
        strength[ix]=np.maximum(.73,strength[ix])
        if follow_drums:
            # A fill can have more than one physical impact between beats.
            # Preserve the transients in the isolated track even in free time.
            strength[valid]=np.maximum(strength[valid],.92*aa.onset[indices[valid]])
        if settings.drums and hand is not None:
            strength[:]=0.
            for seconds,_,velocity in settings.hits:
                at=seconds+(settings.drum_offset+settings.offset)/1000
                if 0<=at<raw.duration:
                    slot=min(n-1,round(at*fps))
                    strength[slot]=max(strength[slot],velocity)
        bpm=aa.bpm
    else:
        strength=beat.astype(np.float32)
        bpm=settings.segments[0].bpm
    env=_curve(np.maximum(beat.astype(np.float32),strength),fps)
    drum=None if stem is None else _curve(np.maximum(stem.onset,stem.beat_strength),fps)
    if hand is not None:
        drum=_curve(hand,fps)
    if drum is not None and len(drum)!=n:
        drum=np.pad(drum[:n],(0,max(0,n-len(drum))))
    return replace(aa,duration=raw.duration,bpm=bpm,beat=beat,beat_times=times,
                   pulse=env,beat_strength=strength,drum_pulse=drum,
                   drum_db=db,drum_delay=settings.offset/1000,
                   tempo_map=settings if not auto else None)


@lru_cache(maxsize=1)
def _sessions():
    import onnxruntime as ort
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=3
    opts.inter_op_num_threads=1
    opts.log_severity_level=3
    root=Path(__file__).with_name("models")
    if not all((root/(key+".onnx")).is_file() for key in ("logmel","beat_this_small0")):
        raise FileNotFoundError("未安装离线节拍模型。请在源码目录运行 python tools/fetch_models.py。")
    return tuple(ort.InferenceSession(str(root/(key+".onnx")),opts,providers=["CPUExecutionProvider"])
                 for key in ("logmel","beat_this_small0"))


class Network:
    """Keep 30 s at most. Discard overlap edges, except at actual song ends."""
    def __init__(self):
        self.buf=np.empty(0,np.float32)
        self.start=0
        self.parts=[]
        self.enabled=True

    def _window(self,final):
        data=self.buf[:30*24000]
        # Avoid costly inference for digital silence or sustained test tones.
        level=np.sqrt(np.mean(data[:len(data)//1200*1200].reshape(-1,1200)**2,axis=1))
        steady=(level.max()<1e-6 or level.std()<level.mean()*.00001)
        if steady and not final:
            first=100 if self.start else 0
            self.parts.append(np.full((1400-first,2),-50.,np.float32))
            self.start+=26
            self.buf=self.buf[26*24000:].copy()
            return
        mel,net=_sessions()
        n=round(len(data)*22050/24000)
        x=np.interp(np.arange(n)*24000/22050,np.arange(len(data)),data).astype(np.float32)
        inputs=mel.run(None,{"audio":x[None]})[0][:1500]
        a,d=net.run(None,{"mel":inputs[None]})
        first=100 if self.start else 0
        last=len(inputs) if final else 1400
        self.parts.append(np.stack((a[0,first:last],d[0,first:last]),axis=1))
        self.start+=26
        self.buf=self.buf[26*24000:].copy()

    def feed(self,pcm):
        if not self.enabled:
            return
        self.buf=np.concatenate([self.buf,pcm])
        if len(self.buf)>=30*24000:
            try:
                self._window(False)
            except (ImportError,OSError,RuntimeError,ValueError):
                self.enabled=False

    def finish(self):
        if not self.enabled or len(self.buf)<24000:
            return None
        try:
            self._window(True)
            return np.concatenate(self.parts)
        except (ImportError,OSError,RuntimeError,ValueError):
            return None


def _refine_bpm(times,default):
    if len(times)<4:
        return default
    gaps=np.diff(times)
    spans=gaps[(gaps>.235)&(gaps<1.25)]
    if len(spans)<3:
        return default
    period=np.median(spans)
    # Use spans across many beats to resolve 126, 128 and 130 independently
    # of the display frame rate. Local timing still follows the actual attacks.
    estimates=[]
    for length in (4,8,16,32):
        if len(times)<=length:
            break
        chunk=(times[length:]-times[:-length])/length
        near=chunk[abs(chunk-period)<period*.045]
        if len(near)>=max(1,len(chunk)*.46):
            estimates=near
    if len(estimates):
        period=np.median(estimates)
    rate=60/period
    return float(round(rate) if abs(rate-round(rate))<.16 else round(rate,2))


def align_onsets(onset,fine):
    """Place unmetered drum fills on the nearest frame, not the start of its hop."""
    peaks=np.flatnonzero(onset)
    if not len(peaks):
        return onset
    rise=np.maximum(0.,np.diff(fine,prepend=0.))
    # Search only inside the onset's immediate neighbourhood. This is also
    # applied to subdivisions which a quarter-note tracker would skip.
    windows=np.clip(peaks[:,None]*4+np.arange(-3,7),0,len(rise)-1)
    idx=windows[np.arange(len(peaks)),np.argmax(rise[windows],axis=1)]
    idx-=((idx>0)&(rise[idx-1]>.46*rise[idx])).astype(int)
    moved=np.rint((idx+.5)/4).astype(int).clip(0,len(onset)-1)
    aligned=np.zeros_like(onset)
    np.maximum.at(aligned,moved,onset[peaks])
    return aligned


def align_beats(base,logits,fine,rms,fps=60):
    """Refine a beat path with onset evidence at a 240 Hz analysis rate."""
    bpm,onset,beat,pulse=base
    n=len(onset)
    ticks=np.flatnonzero(beat)
    down=np.zeros(n,bool)
    if np.count_nonzero(onset>.085)<4:
        return (*base,ticks/fps,down)
    if logits is not None:
        scores=logits[:,0]
        candidates=np.where((scores>-.88)&(scores>=np.r_[-1e6,scores[:-1]])&
                            (scores>np.r_[scores[1:],-1e6]))[0]
        # Most network outputs are several frames wide near a strong kick.
        chosen=[]
        for j in candidates:
            if chosen and j-chosen[-1]<11:
                if scores[j]>scores[chosen[-1]]:
                    chosen[-1]=j
            else:
                chosen.append(j)
        if len(chosen)>=4:
            model=np.asarray(chosen)*fps/50
            ticks=model[model<n-.5]
    picks=np.flatnonzero(onset>.06)
    # Unambiguous equal-spaced transients override octave ambiguity on clicks.
    if len(picks)>=5:
        dd=np.diff(picks)
        # A regular alternate cymbal subdivision is often twice the real
        # pulse. Require separation across almost the entire track, not one
        # unusually loud first kick. Variable-length quarter notes are allowed.
        if len(picks)>=16 and 10<=np.median(dd)<=36 and np.percentile(abs(np.diff(dd)),90)<=2:
            eng=np.maximum.reduce([rms[np.minimum(picks+j,n-1)] for j in (0,1,2)])
            phase=int(np.median(eng[::2])<np.median(eng[1::2]))
            if np.percentile(eng[phase::2],10)>2*np.percentile(eng[1-phase::2],90):
                ticks=picks[phase::2]
        if np.percentile(abs(dd-np.median(dd)),92)<=1 and 16<=np.median(dd)<=84:
            amplitudes=np.array([np.max(rms[max(0,j-1):j+3]) for j in picks])
            a,b=np.median(amplitudes[::2]),np.median(amplitudes[1::2])
            if min(a,b)>=.6*max(a,b) or logits is None:
                ticks=picks
    if len(ticks)<3:
        return (*base,np.flatnonzero(beat)/fps,down)
    energy=np.asarray(fine).ravel()
    prev=np.r_[0.,energy[:-1]]
    rise=np.maximum(0.,energy-prev)
    floor=max(1e-6,np.percentile(rms,99)*.012)
    times=[]
    for tick in ticks:
        j=int(round(tick))
        options=picks[(picks>=j-4)&(picks<=j+3)]
        if len(options):
            j=int(options[np.argmax(onset[options]-.071*abs(options-tick))])
        if j>=n or max(rms[max(0,j-2):j+3])<floor:
            continue
        start,end=max(0,j*4-5),min(j*4+7,len(energy))
        delta=rise[start:end]
        refined=float(tick)
        if len(delta) and delta.max()>floor*.7:
            k=start+int(np.argmax(delta))
            if k and rise[k-1]>.46*rise[k]:
                k-=1
            # RMS windows represent their centres, not their first sample.
            refined=(k+.5)/4 if k else 0.
        elif len(options):
            refined=float(j)
        if times and refined-times[-1]<.18*fps:
            continue
        times.append(refined)
        frame=min(n-1,round(refined))
        if logits is not None:
            lo=max(0,round(tick*50/fps)-2)
            down[frame]=bool(np.max(logits[lo:lo+5,1],initial=-30.)>.2)
    times=np.asarray(times,dtype=np.float64)/fps
    if len(times)<3:
        return (*base,np.flatnonzero(beat)/fps,down)
    bpm=_refine_bpm(times,bpm)
    beats=np.zeros(n,bool)
    indices=np.clip(np.rint(times*fps).astype(int),0,n-1)
    beats[indices]=True
    env=_curve(np.maximum(.68*onset,beats.astype(np.float32)),fps)
    return bpm,onset,beats,env,times,down
