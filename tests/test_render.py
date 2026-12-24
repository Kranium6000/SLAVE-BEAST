#!/usr/bin/env python3
"""End-to-end tests for the actual native renderer; all audio is synthetic."""
import json
import math
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

RENDERER = str(Path(sys.argv[1]).resolve())
ROOT = Path(__file__).resolve().parents[1]


def chunk(tag, data):
    return tag + struct.pack("<I", len(data)) + data + (b"\0" if len(data) % 2 else b"")


def riff(path, rate, channels, bits, samples, floating=False, extensible=False):
    align = channels * (bits // 8)
    fmt = struct.pack("<HHIIHH", 0xFFFE if extensible else (3 if floating else 1),
                      channels, rate, rate * align, align, bits)
    if extensible:
        fmt += struct.pack("<HHI", 22, bits, 3 if channels == 2 else 4)
        fmt += struct.pack("<IHH8s", 3 if floating else 1, 0, 0x0010,
                           b"\x80\x00\x00\xaa\x00\x38\x9b\x71")
    data = b"".join(samples)
    body = b"WAVE" + chunk(b"JUNK", b"xyz") + chunk(b"fmt ", fmt) + chunk(b"data", data)
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


def invoke(*args, ok=True):
    p = subprocess.run([RENDERER, *map(str, args)], capture_output=True, text=True)
    assert (p.returncode == 0) == ok, (p.returncode, p.stdout, p.stderr, args)
    return json.loads(p.stdout) if ok else p.stderr


def read_output(path):
    with wave.open(str(path), "rb") as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2
        n = w.getnframes()
        data = struct.unpack(f"<{n}h", w.readframes(n))
        return w.getframerate(), data


def main():
    catalog = invoke("--list-json")
    assert len(catalog["modules"]) == 58 and len(catalog["rates"]) == 6
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        wav = d / "input.wav"
        out = d / "out.wav"
        metrics = d / "metrics.json"
        # stereo 44.1 kHz PCM16 with initial/final quiet and a pause inside
        rate = 44100
        frames = []
        for i in range(rate):
            t = i / rate
            v = int(8000 * math.sin(2 * math.pi * 440 * t)) if 0.2 < t < 0.4 or 0.6 < t < 0.8 else 0
            frames.append(struct.pack("<hh", v, v // 2))
        riff(wav, rate, 2, 16, frames)
        m = invoke(wav, out, "--rate", 24000, "--metrics", metrics, "--fx", "reverse",
                   "--fx", "peakEq:frequencyHz=800,gainDb=3,q=1", "--fx", "!gain:gain=4")
        assert m == json.loads(metrics.read_text())
        assert m["platform"] == "host" and m["deviceBenchmark"] is False
        assert m["sourceRate"] == 44100 and m["sourceChannels"] == 2
        assert m["preparedSamples"] == 24000 and 0.65 * 24000 < m["trimmedSamples"] < 0.75 * 24000
        assert [x["id"] for x in m["nodes"]] == ["reverse", "peakEq"] and m["peakAfterLimit"] <= 0.300001
        r, pcm = read_output(out)
        assert r == 48000 and len(pcm) == m["outputSamples"] and max(map(abs, pcm)) <= 9831
        assert max(map(abs, pcm)) > 1000
        # The internal pause is preserved (measure a small central section).
        mid = len(pcm) // 2
        assert max(map(abs, pcm[mid-500:mid+500])) < 200
        assert "Output exists" in invoke(wav, out, ok=False)
        assert "different files" in invoke(wav, wav, "--overwrite", ok=False)
        assert "Unknown or duplicate" in invoke(wav, d/"bad.wav", "--fx", "gain:wat=1", ok=False)
        assert "invalid parameter" in invoke(wav, d/"bad.wav", "--fx", "crop:start=0.8,end=0.1", ok=False)
        assert "duration limit" in invoke(wav, d/"bad.wav", "--max-input", "0.5", ok=False)
        assert "capacity exceeded" in invoke(wav, d/"bad.wav", "--no-trim", "--max-output", "1",
                                             "--fx", "rate:ratio=0.5", ok=False)
        assert not (d/"bad.wav").exists()
        # Preview mode: exact same DSP plus trimmed pre-FX / wet WAVs and bounded envelopes.
        wet, dry = d/"wet.wav", d/"dry.wav"
        p = invoke(wav, wet, "--dry", dry, "--rate", 24000, "--fx", "rate:ratio=0.5")
        assert p["previewMs"] >= 0 and p["drySamples"] > 0
        assert p["outputSamples"] == 2*p["drySamples"]
        assert 0 < len(p["inputEnvelope"]) <= 640 and 0 < len(p["outputEnvelope"]) <= 640
        assert all(lo <= hi for lo,hi in p["inputEnvelope"]+p["outputEnvelope"])
        assert max(abs(v) for pair in p["outputEnvelope"] for v in pair) <= .300001
        assert len(read_output(dry)[1]) == p["drySamples"]
        plain, plain_dry = d/"plain.wav", d/"plain-dry.wav"
        invoke(wav, plain, "--dry", plain_dry)
        assert plain.read_bytes() == plain_dry.read_bytes()
        assert "different files" in invoke(wav,d/"collision.wav","--dry",wav,"--overwrite",ok=False)
        assert "Dry output exists" in invoke(wav,d/"collision.wav","--dry",dry,ok=False)
        assert not (d/"collision.wav").exists()
        # Tail is real delayed signal, not silence padding, and fades to zero.
        tail_src=d/"tail-source.wav"
        riff(tail_src,24000,1,16,[struct.pack("<h",8000)]*2400)
        tail_wet=d/"tail-wet.wav";tail_dry=d/"tail-dry.wav"
        tail=invoke(tail_src,tail_wet,"--no-trim","--rate",24000,"--output-rate",24000,
                    "--dry",tail_dry,"--fx","echo:delayMs=100,feedback=0.85")
        assert tail["tailRequestedSamples"]==tail["tailSamples"]==24000
        assert tail["tailFadeSamples"]==2400 and tail["outputSamples"]==26400 and tail["drySamples"]==2400
        _, tail_pcm=read_output(tail_wet)
        assert tail_pcm[2400]>3000 and tail_pcm[-1]==0 and max(abs(x) for x in tail_pcm[-2400:])>100
        no_tail=invoke(tail_src,d/"no-tail.wav","--no-trim","--rate",24000,"--output-rate",24000,
                       "--tail-ms",0,"--fx","echo:delayMs=100,feedback=0.85")
        assert no_tail["outputSamples"]==2400 and no_tail["tailSamples"]==0
        clipped=invoke(tail_src,d/"short-tail.wav","--no-trim","--rate",24000,"--output-rate",24000,
                       "--max-output",.2,"--fx","echo:delayMs=100,feedback=0.85")
        assert clipped["tailSamples"]==2400 and clipped["outputSamples"]==4800
        assert "invalid parameter" in invoke(tail_src,d/"bad-tail.wav","--tail-ms",-1,ok=False)
        # Sample editing over known blocks and UI metadata.
        mods={x["id"]:x for x in catalog["modules"]}
        assert catalog["nodeMix"] and catalog["rmsTargets"]
        assert mods["repeat"]["changesLength"] and mods["repeat"]["parameters"][0]["integer"]
        assert not mods["shuffle"]["changesLength"]
        samples=d/"edits.wav"
        riff(samples,24000,1,16,[struct.pack("<h",1000*(i//240+1)) for i in range(2400)])
        r=invoke(samples,d/"repeat.wav","--rate",24000,"--output-rate",24000,"--no-trim",
                 "--ceiling",1,"--fx","repeat:passes=2,decay=0.5,fadeMs=0")
        assert r["outputSamples"]==4800
        assert read_output(d/"repeat.wav")[1][2400]==500
        mix=invoke(samples,d/"mix.wav","--rate",24000,"--output-rate",24000,"--no-trim",
                   "--ceiling",1,"--fx","gain:gain=2,wetMix=50")
        assert mix["nodes"][0]["blendSamples"]==0 and mix["scratchCapacitySamples"]==0 and read_output(d/"mix.wav")[1][0]==1500
        levels=invoke(samples,d/"levels.wav","--rate",24000,"--output-rate",24000,"--no-trim",
                      "--ceiling",1,"--input-rms-db",-24,"--output-rms-db",-26)
        assert levels["inputRmsEnabled"] and levels["outputRmsEnabled"]
        assert levels["inputRmsGain"]!=1 and levels["outputRmsGain"]!=1
        p=invoke(samples,d/"pingpong.wav","--rate",24000,"--output-rate",24000,"--no-trim",
                 "--fx","pingPong:passes=2,fadeMs=0")
        assert p["outputSamples"]==4800
        pcm=read_output(d/"pingpong.wav")[1]
        assert pcm[2400]==pcm[2399] and pcm[4799]==pcm[0]
        s=invoke(samples,d/"slice.wav","--rate",24000,"--output-rate",24000,"--no-trim",
                 "--fx","slice:divisions=5,index=3,fadeMs=0")
        assert s["outputSamples"]==480 and len(read_output(d/"slice.wav")[1])==480
        u=invoke(samples,d/"stutter.wav","--rate",24000,"--output-rate",24000,"--no-trim",
                 "--fx","stutter:sliceMs=10,repeats=3,fadeMs=0")
        assert u["outputSamples"]==2400
        y=read_output(d/"stutter.wav")[1]
        assert y[0]==y[240]==y[480] and y[720]!=y[0]
        for j in (1,2):
            invoke(samples,d/f"shuffle-{j}.wav","--rate",24000,"--output-rate",24000,"--no-trim",
                   "--fx","shuffle:sliceMs=10,seed=123,fadeMs=0")
        assert (d/"shuffle-1.wav").read_bytes()==(d/"shuffle-2.wav").read_bytes()
        assert "invalid parameter" in invoke(samples,d/"bad-edit.wav","--fx","repeat:passes=2.5",ok=False)
        assert "invalid parameter" in invoke(samples,d/"bad-edit.wav","--fx","slice:divisions=3,index=4",ok=False)
        assert "capacity exceeded" in invoke(samples,d/"bad-edit.wav","--no-trim","--max-output",.2,"--fx","repeat:passes=3",ok=False)
        assert not (d/"bad-edit.wav").exists()
        # Every new module renders independently using metadata defaults.
        for module in catalog["modules"][17:]:
            p=invoke(samples,d/f"new-{module['id']}.wav","--rate",24000,"--output-rate",24000,
                     "--no-trim","--fx",module["id"])
            assert p["outputSamples"]>0 and p["nodes"][0]["id"]==module["id"]
            assert p["nodes"][0]["scratchSamples"]>=0
            assert p["scratchCapacitySamples"]==p["nodes"][0]["scratchSamples"]
            if module["id"]=="reverb":
                assert p["tailSamples"]==24000 and 0<p["scratchCapacitySamples"]<p["audioCapacitySamples"]
            if module["id"]=="bitcrusher":
                assert p["scratchCapacitySamples"]==0
        # Native automation on a constant fixture; deterministic, rejects unsupported target.
        source_mod=d/"mod-source.wav"
        with wave.open(str(source_mod),"wb") as w:
            w.setparams((1,2,24000,0,"NONE","not compressed"))
            w.writeframes(struct.pack("<h",4000)*2400)
        spec="gain,envelope,0,2,1,1,10,100,1,linear,0=0;1=1"
        p=invoke(source_mod,d/"mod-out.wav","--rate",24000,"--output-rate",24000,"--no-trim",
                 "--fx","gain","--mod",spec)
        _,pcm=read_output(d/"mod-out.wav")
        assert p["nodes"][0]["modulationLanes"]==1 and pcm[0]==0 and pcm[-1]>=7999
        assert "does not support modulation" in invoke(source_mod,d/"bad-mod.wav","--fx","rate","--mod",spec.replace("gain,","ratio,"),ok=False)
        assert "Duplicate modulation target" in invoke(source_mod,d/"bad-mod.wav","--fx","gain","--mod",spec,"--mod",spec,ok=False)
        assert "invalid parameter" in invoke(source_mod,d/"bad-mod.wav","--fx","gain","--mod",spec.replace("0=0;1=1","0=0;0=1"),ok=False)
        assert not (d/"bad-mod.wav").exists()
        # Realistic 96 kHz float32 and 24-bit extensible, plus common PCM variants.
        for bits, floating, ext, sr in [(8,False,False,8000),(16,False,False,16000),(24,False,True,44100),
                                         (32,False,False,48000),(32,True,True,96000),(32,True,False,192000)]:
            p = d / f"format-{bits}-{floating}-{sr}.wav"
            n = sr//10
            values = []
            for i in range(n):
                v = 0.2 * math.sin(2 * math.pi * 500 * i / sr)
                if floating: values.append(struct.pack("<f", v))
                elif bits == 8: values.append(bytes([128+int(v*127)]))
                else: values.append(int(v*((1<<(bits-1))-1)).to_bytes(bits//8,"little",signed=True))
            riff(p,sr,1,bits,values,floating,ext)
            rendered=d/f"render-{bits}-{floating}-{sr}.wav"
            m=invoke(p,rendered,"--no-trim","--rate",16000,"--output-rate",24000)
            r, pcm=read_output(rendered)
            assert m["sourceRate"]==sr and r==24000 and len(pcm)==2400
            assert 5000<max(map(abs,pcm))<7000
        # Empty and silent produce a valid zero-frame WAV.
        for n in [0,800]:
            p=d/f"silent-{n}.wav";riff(p,8000,1,16,[b"\0\0"]*n)
            m=invoke(p,d/f"silence-out-{n}.wav","--dry",d/f"silence-dry-{n}.wav")
            assert m["outputSamples"]==0 and read_output(d/f"silence-out-{n}.wav")[1]==()
            assert m["drySamples"]==0 and not m["outputEnvelope"]
        # Reject malformed and non-finite WAV, without producing output.
        broken=d/"broken.wav";broken.write_bytes(b"RIFF\xff\xff\xff\x7fWAVE")
        assert "RIFF length" in invoke(broken,d/"broken-output.wav",ok=False)
        nan=d/"nan.wav";riff(nan,48000,1,32,[struct.pack("<f",float("nan"))],True)
        assert "Non-finite" in invoke(nan,d/"nan-out.wav",ok=False)
        # Example preset bank via the Python adapter, using actual renderer.
        dest=d/"preset-render.wav"
        p=subprocess.run([sys.executable,str(ROOT/"tools/render_preset.py"),str(wav),str(dest),
                          "--renderer",RENDERER,"--preset",str(ROOT/"docs/PRESET_EXAMPLE.json"),"--button","1"],
                         capture_output=True,text=True)
        assert p.returncode==0,(p.stdout,p.stderr)
        m=json.loads(p.stdout)
        assert m["processingRate"]==24000 and [x["id"] for x in m["nodes"]]==["rate","echo","peakEq","waveshape"]
        assert read_output(dest)[1]
    print("WAV formats, trim, CLI, preset import, metrics, output protection, invalid files and limits: PASS")


if __name__ == "__main__":
    main()

