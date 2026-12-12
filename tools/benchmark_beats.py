"""Synthetic 24 kHz mono beat benchmark. Run .venv/bin/python tools/benchmark_beats.py.
All ground-truth quarters have a physical transient. Extra offbeat hits are
purposefully not annotated as beats. Report closest unique pairs within 50 ms.
Use --trace to inspect timing, network peaks and onset override decisions.
"""
import argparse
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from krystallized import analysis as aa
from krystallized import rhythm

SR=24000
BPMS = (80.,96.,123.5,128.,157.,180.)
OFFSETS = (0.2739,0.4136,0.1317,0.2301,0.5196,0.0973)
sig=2*np.pi

def song(bpm, offset, mode, length=28):
    rng=np.random.default_rng(20261212)
    bpm = np.broadcast_to(np.asarray(bpm), (length,))
    gaps=60/bpm
    grid=offset+np.r_[0.,np.cumsum(gaps)[:-1]]
    truth=np.rint(grid*SR).astype(int)
    audio=np.zeros(round((grid[-1]+.85*gaps[-1])*SR),np.float32)
    t=np.arange(round(.32*SR))/SR
    noise=rng.standard_normal(len(t))
    edge=np.diff(noise,prepend=0)
    kick=(.78*np.sin(sig*(49*t+3*(1-np.exp(-36*t))))*np.exp(-15*t)
          +.075*noise*np.exp(-310*t))
    snare=(.51*np.sin(sig*190*t)*np.exp(-28*t)+.28*noise*np.exp(-24*t))
    hat=.135*edge*np.exp(-80*t)
    click=.72*np.sin(sig*2160*t)*np.exp(-360*t)
    def hit(sec,sound,amp=1):
        i=round(sec*SR)
        end=min(i+len(sound),len(audio))
        if i<end:
            audio[i:end]+=amp*sound[:end-i]
    for i,(s,g) in enumerate(zip(grid,gaps)):
        if mode in ('kick','click'):
            hit(s, kick if mode=='kick' else click)
            continue
        hit(s,kick,(1.0,.78,.89,.78)[i%4])
        if i%2: hit(s,snare,.97)
        hit(s,hat,.48)
        hit(s+.5*g,hat,.78)
        if mode=='sync':
            # Additional offbeat kick and snare ghost notes at sixteenths.
            if i%4 in (0,2): hit(s+.75*g,kick,.74)
            if i%4 in (1,2): hit(s+.25*g,snare,.29)
            if i%4==3: hit(s+.5*g,snare,.49)
            if i%4==2: hit(s+.5*g,hat,.60)
            # Bass riff, with a soft attack.
            f=(55,82.4,73.4,61.7)[(i//4)%4]
            riff=.23*np.sin(sig*f*t)*(1-np.exp(-t*100))*np.exp(-11*t)
            hit(s+.5*g,riff)
    audio*=.95/max(abs(audio))
    return audio,truth/SR

def run(x):
    def legacy(base,*args):
        return (*base,np.flatnonzero(base[2])/60,np.zeros_like(base[2]))
    with patch.object(aa,'align_beats',legacy),patch.object(aa.Network,'finish',return_value=None),patch.object(aa.Network,'feed',return_value=None):
        old=aa.analyze_pcm(x)
    with patch.object(aa,'align_beats',wraps=aa.align_beats) as call:
        new=aa.analyze_pcm(x)
    assert call.call_args.args[1] is not None,'Model output unavailable'
    return old,new,call.call_args.args[1]

def assess(pred,ref,tol):
    error=pred[None,:]-ref[:,None]
    used=set()
    pairs={}
    for ij in np.argsort(abs(error),axis=None):
        i,j=np.unravel_index(ij,error.shape)
        if abs(error[i,j])>tol: break
        if i not in pairs and j not in used:
            used.add(j)
            pairs[i]=j
    delta=np.array([error[i,j] for i,j in pairs.items()])*1000
    return len(ref),len(pred),delta

def summary(count,n,errors):
    med=np.median(abs(errors)) if errors.size else np.nan
    return f'{len(errors):2}/{count:2}  n={n:2} {200*len(errors)/(count+n):5.1f}% {med:4.1f}ms'

def details(old,logits,new,truth):
    picks=np.flatnonzero(old.onset>.06)
    dd=np.diff(picks)
    scores=logits[:,0]
    network=np.where((scores>-.88)&(scores>=np.r_[-1e6,scores[:-1]])&(scores>np.r_[scores[1:],-1e6]))[0]
    print(f'   peaks={len(picks)}, med-gap={np.median(dd)}, p92 gap deviation={np.percentile(abs(dd-np.median(dd)),92):.1f} frames')
    for key,times in [('net',network/50),('new',new.beat_times)]:
        offsets=(times-truth[0])/(truth[1]-truth[0])
        print('  ',key,' '.join(f'{i:.2f}' for i in offsets[:21]))

def main():
    cmd=argparse.ArgumentParser(description=__doc__)
    cmd.add_argument('--modes',nargs='+',default=['kick','groove','sync','step'])
    cmd.add_argument('--bpms',nargs='+',type=float,default=BPMS)
    cmd.add_argument('--length',type=int,default=28)
    cmd.add_argument('--trace',action='store_true')
    cmd.add_argument('--tol',type=float,default=50)
    args=cmd.parse_args()
    start=perf_counter()
    rhythm._sessions()
    groups={}
    n=args.length
    print('Evaluation with ONNX network. Unique pairs within',args.tol,'ms. Matched-only median absolute timing error.')
    print('signal  grid BPM  t0,ms |      DSP BPM   TP/ref  pred  F1      MedAE  |      Full BPM   TP/ref  pred  F1      MedAE')
    for mode in args.modes:
        for j,bpm in enumerate(args.bpms):
            if mode=='step':
                if j>=2: break
                b0,b1=((96.,132.),(155.,115.))[j]
                bpm=np.r_[np.full(n//2,b0),np.full(n-n//2,b1)]
                name=f'{b0:g}→{b1:g}'
            else: name=f'{bpm:g}'
            x,truth=song(bpm,OFFSETS[j%len(OFFSETS)],mode,n)
            previous,current,net=run(x)
            out=f'{mode:6} {name:>8}  {truth[0]*1000:5.1f}'
            for idx,a in enumerate([previous,current]):
                result=assess(a.beat_times,truth,args.tol/1000)
                groups.setdefault((mode,idx),[]).append(result)
                out+=f' | {a.bpm:10.2f}   '+summary(*result)
            print(out,flush=True)
            if args.trace:
                details(previous,net,current,truth)
    print('Micro averages:',flush=True)
    for mode in [*args.modes,'all']:
        line=f'{mode:8}'
        for idx in (0,1):
            data=[r for (m,i),v in groups.items() if i==idx and (mode=='all' or m==mode) for r in v]
            count=sum(r[0] for r in data)
            n=sum(r[1] for r in data)
            delta=np.concatenate([r[2] for r in data])
            line+=' | '+summary(count,n,delta)+f' recall {100*len(delta)/count:.2f}%'
        print(line)
    print('Elapsed %.2fs'%(perf_counter()-start))

if __name__=='__main__':
    main()
