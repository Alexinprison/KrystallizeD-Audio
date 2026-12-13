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
    beats_per_bar: int = 4
    beat_unit: int = 4
    # Edits use unshifted song time, so tempo/offset changes do not rescan PCM.
    onset_add: list[float] = field(default_factory=list)
    onset_remove: list[float] = field(default_factory=list)

    def validate(self):
        if type(self.beats_per_bar) is not int or not 2 <= self.beats_per_bar <= 12:
            raise ValueError("每小节拍数应为 2 至 12 的整数。")
        if type(self.beat_unit) is not int or self.beat_unit not in (2, 4, 8, 16):
            raise ValueError("拍号分母须为 2、4、8 或 16。")
        for marks in (self.onset_add, self.onset_remove):
            if (not isinstance(marks, list) or len(marks) > 250000 or
                    any(type(t) not in (float, int) or not -.5 <= t <= 864001 for t in marks)):
                raise ValueError("无效的起音标记时间。")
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

    def grid(self,duration, *, stride=1):
        self.validate()
        events=[]
        for j,s in enumerate(self.segments):
            end=self.segments[j+1].start if j+1<len(self.segments) else duration
            end=min(end, duration-min(0.,self.offset/1000))
            if s.start>=end:
                continue
            # Each time is computed from the section origin, never by stepping
            # the rounded frame interval. This avoids drift at fractional BPM.
            n=math.ceil((end-s.start)*s.bpm/(60*stride)-1e-9)
            events.extend(s.start+np.arange(n)*stride*60/s.bpm)
        return np.asarray(events,dtype=np.float64)+self.offset/1000


def settings_from(data):
    if not isinstance(data,dict) or "mode" not in data:
        raise ValueError("无效节拍参数。")
    value=BeatSettings(**data)
    value.segments=[Segment(**d) for d in value.segments]
    value.validate()
    value.hits=sorted(tuple(h) for h in value.hits)
    return value


def pulse_curve(level,fps):
    env=level.astype(np.float32).copy()
    for j in range(1,len(env)):
        env[j]=max(env[j],env[j-1]*.88**(60/fps))
    return env


BEAT_SOURCES = {"auto": "自动", "sync": "同步", "audio": "音频", "trigger": "触发"}
AUDIO_SOURCES = {"drums": "鼓轨优先", "mix": "原曲"}


def accents(beat, downbeat, onset):
    """Keep bar accents distinct from ordinary hits and weak residual attacks."""
    return np.maximum.reduce((downbeat.astype(np.float32), .62 * beat.astype(np.float32),
                              .85 * onset)).astype(np.float32)


def _events(times, duration, fps, n, values=None):
    times = np.asarray(times)
    valid = (times >= 0) & (times < duration)
    times = times[valid]
    ix = np.minimum(n-1, np.rint(times * fps).astype(int))
    if values is None:
        mask = np.zeros(n, bool)
        mask[ix] = True
    else:
        mask = np.zeros(n, np.float32)
        np.maximum.at(mask, ix, np.asarray(values)[valid])
    return times, mask


def legacy_triggers(settings):
    """Translate an old DrumSketch map into editable MIDI instead of synthesising a stem."""
    pitch = {"kick": 36, "snare": 38, "hat": 42}
    shift = (settings.drum_offset + settings.offset)/1000
    return tuple(sorted((t+shift, pitch[k], max(1, round(v*127)), .08)
                        for t, k, v in settings.hits if t+shift >= 0 and v > 0))


def marker_events(raw, settings):
    """Apply manual edits to the preanalysed onsets, preserving their strengths."""
    frames = np.flatnonzero(raw.onset)
    times = frames / raw.fps
    strengths = raw.onset[frames]
    if settings.onset_remove:
        keep = ~np.isin(np.round(times, 7), np.round(settings.onset_remove, 7))
        times, strengths = times[keep], strengths[keep]
    if settings.onset_add:
        times = np.r_[times, settings.onset_add]
        strengths = np.r_[strengths, np.ones(len(settings.onset_add), np.float32)]
        order = np.argsort(times)
        times, strengths = times[order], strengths[order]
    return times + settings.offset/1000, strengths


def timed_analysis(raw, settings, stem=None):
    """Keep song timing, spectrum routing and the two level sources independent."""
    settings.validate()
    follow = settings.drums and stem is not None
    aa = stem if follow else raw
    n, fps, duration = len(raw.rms), raw.fps, raw.duration
    offset = settings.offset / 1000

    def fit(x, fill=0):
        if x is None or len(x) == n:
            return x
        return np.pad(x[:n], [(0, max(0, n-len(x)))] + [(0, 0)]*(x.ndim-1),
                      constant_values=fill)

    if len(aa.rms) != n:
        aa = replace(aa, **{k: fit(getattr(aa,k)) for k in
                       ("wave","spectrum","rms","centroid","chroma","bass")})

    def events(times, values=None):
        return _events(times, duration, fps, n, values)

    stamps, values = marker_events(raw, settings)
    on_times, onset = events(stamps, values)
    # Closely spaced hand edits may share a visualisation frame, but must
    # retain their own event strengths when sampled at the exact hit times.
    onset_values = values[(stamps >= 0) & (stamps < duration)]
    if settings.mode == "manual":
        times, beat = events(settings.grid(duration))
        stride = settings.beats_per_bar * 4 / settings.beat_unit
        down_times, down = events(settings.grid(duration, stride=stride))
        bpm = settings.segments[0].bpm
    else:
        times, beat = events(event_times(raw, "beat") + offset)
        down_times, down = events(event_times(raw, "downbeat") + offset)
        bpm = raw.bpm

    drum = stem_db = None
    if stem is not None:
        stem_db = fit(stem.rms_db, -120.)
        ix = np.flatnonzero(stem.onset)
        drum = pulse_curve(events(ix/fps+offset, stem.onset[ix])[1], fps)
    return replace(aa, duration=duration, bpm=bpm, beat=beat, beat_times=times,
                   downbeat=down, downbeat_times=down_times, onset=onset, onset_times=on_times,
                   onset_values=onset_values,
                   pulse=pulse_curve(onset, fps), beat_strength=onset, drum_pulse=drum,
                   rms_db=fit(aa.rms_db, -120.), mix_db=raw.rms_db,
                   drum_db=stem_db if follow else None, stem_db=stem_db,
                   drum_delay=offset, tempo_map=settings)


def event_times(audio, kind):
    """Exact times where available; support analyses produced before 4.4."""
    explicit = getattr(audio, kind + "_times", None)
    if explicit is not None:
        return explicit
    flags = getattr(audio, kind, None)
    return np.empty(0) if flags is None else np.flatnonzero(flags) / audio.fps


def bar_starts(times, marked, onset, low, fps):
    """Trust separated downbeat predictions. Recover a bar phase on ambiguous loops."""
    frames = np.minimum(len(marked)-1, np.rint(times * fps).astype(int))
    candidates = np.flatnonzero(marked[frames])
    if ((len(candidates) == 1 and len(frames) < 7) or
            (len(candidates) >= 2 and np.min(np.diff(candidates)) >= 2)):
        return times[candidates], marked
    if len(frames) < 4:
        return times[candidates], marked
    # The transformer sometimes calls every kick a bar start on a click
    # track. Compare recurrent accents, never a single loud sample.
    around = np.clip(frames[:, None] + np.arange(-1, 3), 0, len(onset)-1)
    attacks = onset[around].max(axis=1)
    bass = low[around].max(axis=1)
    evidence = .55 * attacks + .45 * bass / max(1e-6, bass.max())
    if len(candidates) < len(frames) * .45:
        evidence[candidates] += .55
    best, step, first = -np.inf, 4, 0
    for meter in (4, 3):
        if meter == 3 and len(frames) < 9:
            continue
        scores = np.array([np.median(evidence[phase::meter]) for phase in range(meter)])
        margin = scores.max() - np.median(scores) + (.045 if meter == 4 else 0.)
        if margin > best:
            # A nearly uniform click track has no meaningful bar evidence.
            # Anchor to the first beat rather than the loudest noise fluctuation.
            first = int(scores.argmax()) if scores.max()-scores[0] > .04 else 0
            best, step = margin, meter
    flags = np.zeros_like(marked)
    flags[frames[first::step]] = True
    return times[first::step], flags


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


def _subdivided(grid, model, rms):
    """Recognise a model tracking soft eighth notes on a strong, slower grid.

    Require both trackers to agree on the strong beats over multiple bars.
    Avoid halving a genuine fast tempo when alternate beats have similar weight,
    or applying one global correction across a change of speed.
    """
    if len(grid) < 12 or not 1.6 * len(grid) <= len(model) <= 2.1 * len(grid):
        return False
    spans = np.diff(grid)
    period = np.median(spans)
    if np.max(abs(spans - period)) > 2:
        return False
    nearest = np.searchsorted(model, grid)
    gap = np.minimum(abs(model[np.maximum(0, nearest-1)] - grid),
                     abs(model[np.minimum(len(model)-1, nearest)] - grid))
    if np.mean(gap <= 3) < .95 or abs(np.median(np.diff(model)) - period/2) > 2:
        return False

    def peak(ticks):
        ix = ticks[:, None] + np.arange(-1, 4)
        return rms[np.clip(ix, 0, len(rms)-1)].max(axis=1)

    main = peak(grid)
    extra = peak((grid[:-1]+grid[1:])//2)
    return (np.median(main) > 2.5*np.median(extra)
            and np.percentile(main, 10) > 1.6*np.percentile(extra, 90))


def align_beats(base,logits,fine,rms,fps=60):
    """Refine a beat path with onset evidence at a 240 Hz analysis rate."""
    bpm,onset,beat=base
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
            model = model[model<n-.5]
            if _subdivided(ticks, model, rms):
                # The downbeat logits refer to the rejected, doubled grid.
                # Recover bar phase from accents on the retained beats.
                logits = None
            else:
                ticks = model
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
            if min(a,b)>=.6*max(a,b) or (logits is None and not len(ticks)):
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
    if len(times) >= 10:
        # At a cut, a tracker can pull the next beat onto a final offbeat hit.
        # Keep the onset, but only count a quarter if it fits the established
        # grid. Leave live timing and a genuine multi-beat speed change alone.
        recent = np.diff(times[-10:-1])
        period = np.median(recent)
        if (max(abs(recent-period)) < .05*period
                and times[-1]-times[-2] < .82*period
                and times[-2]+period > n/fps):
            down[min(n-1, round(times[-1]*fps))] = False
            times = times[:-1]
    bpm=_refine_bpm(times,bpm)
    beats=np.zeros(n,bool)
    indices=np.clip(np.rint(times*fps).astype(int),0,n-1)
    beats[indices]=True
    return bpm,onset,beats,times,down
