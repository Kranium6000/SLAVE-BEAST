"""Verify stage accounting against renderer sample counts, not host timings."""
import copy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from estimate_esp import estimate, fixture, model, NODE_COST, PROFILES

renderer = str(Path(sys.argv[1]).resolve())
rates, modules = model.catalog(renderer)
assert set(modules) == set(NODE_COST)
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    fixture(d/"in.wav", .2)
    for rate in rates:
        cmd = [renderer, str(d/"in.wav"), str(d/"out.wav"), "--rate", str(rate),
               "--no-trim", "--fx", "rate:ratio=0.5", "--fx", "reverb", "--overwrite"]
        m = json.loads(subprocess.check_output(cmd, text=True))
        r = estimate(m, trim=False)
        assert not r["deviceBenchmark"]
        assert r["srcTaps"] == (64*(m["preparedSamples"]+m["outputSamples"]) if rate!=48000 else 0)
        assert r["srcMacs"]+r["srcPairAdds"]==r["srcTaps"]
        assert 0<=r["srcMacs"]<=r["srcTaps"]
        if rate==24000:assert r["srcMacs"]<.6*r["srcTaps"]
        assert r["kernelBuilds"] == (2 if rate!=48000 else 0)
        assert r["kernelPhases"] == ((48000+rate)//math.gcd(48000,rate) if rate!=48000 else 0)
        assert r["outputSamples"] > r["sourceSamples"]
        assert r["bufferBytesTotal"] == sum(r["bufferBytes"].values())
        times = [r["scenarios"][p]["ms"] for p in PROFILES]
        assert 0 < times[0] < times[1] < times[2]
        for p in PROFILES:
            s = r["scenarios"][p]
            assert abs(sum(s["stageMs"].values())-s["ms"]) < 1e-8
        m2 = copy.deepcopy(m)
        m2["timingMs"] = {"total": 999999}
        assert r == estimate(m2, trim=False)
        assert estimate(m)["scenarios"]["middle"]["ms"] > times[1]
        previous=0
        for duration in (1,2):
            cmd=[renderer,str(d/"in.wav"),str(d/"out.wav"),"--rate",str(rate),
                 "--no-trim","--fx",f"spectralFreeze:position=0.5,windowMs=80,durationSeconds={duration}","--overwrite"]
            m=json.loads(subprocess.check_output(cmd,text=True))
            n=m["nodes"][0]
            N=n["fftSize"]
            assert N>=256 and N&(N-1)==0 and n["fftForwardFrames"]==1
            r=estimate(m,trim=False)
            assert r["fftButterflies"]==(N//2)*(N.bit_length()-1)*(n["fftForwardFrames"]+n["fftInverseFrames"])
            time=r["scenarios"]["middle"]["ms"]
            assert time>previous
            previous=time
        for name,fx in (("wsola","wsola:ratio=1.5,semitones=8,grainMs=40"),("phaseVocoder","phaseVocoder:ratio=1.5,windowMs=80,transientReset=0.4")):
            cmd=[renderer,str(d/"in.wav"),str(d/"out.wav"),"--rate",str(rate),
                 "--no-trim","--fx",fx,"--overwrite"]
            m=json.loads(subprocess.check_output(cmd,text=True))
            n=m["nodes"][0]
            r=estimate(m,trim=False)
            if name=="wsola":
                assert r["wsolaComparisons"]==n["wsolaComparisons"]>0
                assert r["wsolaFilterTaps"]==n["wsolaFilterTaps"]>0
                assert r["fftButterflies"]==0
            else:
                assert r["fftButterflies"]>0 and r["wsolaComparisons"]==0
        cmd=[renderer,str(d/"in.wav"),str(d/"out.wav"),"--rate",str(rate),
             "--no-trim","--fx","eventRepeat:sensitivity=0.8,minSliceMs=60,repeats=2","--overwrite"]
        m=json.loads(subprocess.check_output(cmd,text=True))
        n=m["nodes"][0];result=estimate(m,trim=False)
        assert n["eventSlices"]>=1 and n["eventBoundaries"][-1]==n["inputSamples"]
        assert result["eventAnalysisSamples"]==n["eventAnalysisSamples"]>=n["inputSamples"]*2
        assert n["scratchSamples"]==257 and n["outputSamples"]==2*n["inputSamples"]
        previous=0
        for bands in (4,12,24):
            cmd=[renderer,str(d/"in.wav"),str(d/"out.wav"),"--rate",str(rate),
                 "--no-trim","--fx",f"vocoder:bands={bands},wetMix=50","--overwrite"]
            m=json.loads(subprocess.check_output(cmd,text=True))
            node=m["nodes"][0]
            assert node["vocoderBands"]==bands and node["scratchSamples"]==0 and node["blendSamples"]==0
            result=estimate(m,trim=False)
            time=result["scenarios"]["middle"]["nodes"][0]["ms"]
            assert time>previous
            previous=time
print("ESP scenario accounting: all six sample rates passed.")

