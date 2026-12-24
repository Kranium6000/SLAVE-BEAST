"""Headless tests for the chain editor model and native-renderer integration."""
import copy
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import wave
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows"))
import model
import capture

renderer = str(Path(sys.argv[1]).resolve())
rates, modules = model.catalog(renderer, require_preview=True)
bank = model.read_bank(model.ROOT / "docs" / "PRESET_EXAMPLE.json", rates, modules)
assert len(bank["buttons"]) == 6 and len(modules) == 57
assert model.bounds(modules["peakEq"]["parameters"][0], 8000)[1] == 3920
assert model.new_node("rate", modules, 24000)["ratio"] == 1
assert all(model.new_node(kind,modules,24000)["wetMix"]==100 for kind in modules)
assert model.new_node("limiter",modules,24000)["makeupDb"]==0
for log in (True, False):
    for pos in (0, .1, .5, .99, 1):
        value = model.slider_value(pos, 20, 20000, log)
        assert abs(model.slider_position(value, 20, 20000, log)-pos)<1e-8
history=model.History(maximum=2)
history.push(bank)
changed=copy.deepcopy(bank)
changed["buttons"][0]["name"]="Edited"
assert history.undo(changed)==bank
assert history.redo(bank)==changed
for _ in range(5): history.push(bank)
assert len(history.past)==2


def rejects(edit):
    b = copy.deepcopy(bank)
    edit(b)
    try:
        model.validate(b, rates, modules)
    except ValueError:
        return
    raise AssertionError("Invalid bank accepted")

rejects(lambda b: b["buttons"][0].update(id=1))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"reverse","wetMix":101}]))
rejects(lambda b: b["buttons"][0].update(outputRmsDb=-5))
rejects(lambda b: b["buttons"][0].update(processingSampleRate=999))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"crop", "start":.8, "end":.2}]))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"gain", "gain":float("nan")}]))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"ring", "frequencyHz":12000}]))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"reverse"}]*65))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"echo", "typo":1}]))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"repeat","passes":1.5}]))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"slice","divisions":2,"index":3}]))
assert model.bounds(modules["slice"]["parameters"][1],24000,{"type":"slice","divisions":4})==(1,4)
assert model.parameter_value(modules["repeat"]["parameters"][0],3.0,1,8)==3
assert modules["ring"]["parameters"][0]["modulatable"]
assert not modules["rate"]["parameters"][0]["modulatable"]
rejects(lambda b:b["buttons"][0].update(chain=[{"type":"rate","modulation":{"ratio":{"source":"sine"}}}]))
rejects(lambda b:b["buttons"][0].update(chain=[{"type":"ring","modulation":{"frequencyHz":{"to":99999}}}]))
rejects(lambda b:b["buttons"][0].update(chain=[{"type":"ring","modulation":{"frequencyHz":{"points":[[0,0],[0,1],[1,1]]}}}]))
rejects(lambda b:b["buttons"][0].update(chain=[{"type":"ring","modulation":{"frequencyHz":{"source":"square","points":[[0,0],[1,1]]}}}]))

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    captured=capture.CaptureBuffer(48000,.01)
    captured.append(b"\x01\x00"*100)
    captured.append(b"\x02\x00"*1000)
    assert captured.full and abs(captured.seconds-.01)<1e-9
    captured.write(folder/"capture.wav")
    with wave.open(str(folder/"capture.wav"),"rb") as recorded:
        assert recorded.getnframes()==480 and recorded.getframerate()==48000
        assert recorded.readframes(1)==b"\x01\x00"
    path = folder / "bank.json"
    bank["buttons"][0]["name"] = "Prøve"
    bank["buttons"][0]["chain"] = [{"type":"gain", "gain":.5}, {"type":"reverse", "bypass":True}]
    model.save_bank(path, bank, rates, modules)
    bank = model.read_bank(path, rates, modules)
    assert bank["buttons"][0]["name"] == "Prøve"
    assert bank["buttons"][0]["chain"][1]["bypass"]
    source = folder / "source.wav"
    with wave.open(str(source), "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        w.writeframes(b"".join(struct.pack("<h", int(3000*math.sin(2*math.pi*220*i/24000))) for i in range(12000)))
    for i in range(6):
        out, metrics = folder/f"{i}.wav", folder/f"{i}.json"
        dry = folder/f"{i}-dry.wav"
        cmd = model.render_command(renderer, bank, i, source, out, metrics, trim=False, dry=dry)
        subprocess.run(cmd, check=True, capture_output=True)
        m = json.loads(metrics.read_text())
        assert m["platform"] == "host" and m["deviceBenchmark"] is False
        assert m["processingRate"] == bank["buttons"][i]["processingSampleRate"]
        assert m["outputSamples"] > 0 and out.is_file() and dry.is_file()
        assert m["drySamples"] > 0 and m["inputEnvelope"] and m["outputEnvelope"]
        assert m["tailSamples"] == (m["processingRate"] if i in (1,4,5) else 0)
        assert m["timingMs"]["total"] >= 0
        for n in m["nodes"]:
            assert {"index","elapsedMs"} <= n.keys()
    assert "!reverse" in model.render_command(renderer, bank, 0, source, out, metrics)
    experiments=model.read_bank(model.ROOT/"docs"/"PRESET_SAMPLE_EDIT.json",rates,modules)
    for i in range(6):
        wet,dry,m=folder/f"edit-{i}.wav",folder/f"edit-{i}-dry.wav",folder/f"edit-{i}.json"
        subprocess.run(model.render_command(renderer,experiments,i,source,wet,m,dry=dry),check=True,capture_output=True)
        data=json.loads(m.read_text())
        assert data["outputSamples"]>0 and data["outputEnvelope"]
    expanded=model.read_bank(model.ROOT/"docs"/"PRESET_EXPANDED_DSP.json",rates,modules)
    for i in range(6):
        wet,dry,m=folder/f"expanded-{i}.wav",folder/f"expanded-{i}-dry.wav",folder/f"expanded-{i}.json"
        subprocess.run(model.render_command(renderer,expanded,i,source,wet,m,dry=dry),check=True,capture_output=True)
        data=json.loads(m.read_text())
        assert data["outputSamples"]>0 and data["outputEnvelope"]
    granular=model.read_bank(model.ROOT/"docs"/"PRESET_GRANULAR.json",rates,modules)
    for i in range(6):
        wet,dry,m=folder/f"grain-{i}.wav",folder/f"grain-{i}-dry.wav",folder/f"grain-{i}.json"
        subprocess.run(model.render_command(renderer,granular,i,source,wet,m,dry=dry),check=True,capture_output=True)
        data=json.loads(m.read_text())
        assert data["outputSamples"]>0 and data["outputEnvelope"]
        assert data["scratchCapacitySamples"]==max((n["scratchSamples"] for n in data["nodes"]),default=0)
    automation=model.read_bank(model.ROOT/"docs"/"PRESET_MODULATION.json",rates,modules)
    model.save_bank(folder/"auto.json",automation,rates,modules)
    assert model.read_bank(folder/"auto.json",rates,modules)==automation
    for i in range(6):
        wet,dry,m=folder/f"auto-{i}.wav",folder/f"auto-{i}-dry.wav",folder/f"auto-{i}.json"
        subprocess.run(model.render_command(renderer,automation,i,source,wet,m,dry=dry),check=True,capture_output=True)
        data=json.loads(m.read_text())
        assert data["outputSamples"]>0 and data["outputEnvelope"]
        assert sum(n["modulationLanes"] for n in data["nodes"])==sum(len(n.get("modulation",{})) for n in automation["buttons"][i]["chain"])
    spectral=model.read_bank(model.ROOT/"docs"/"PRESET_SPECTRAL.json",rates,modules)
    model.save_bank(folder/"spectral.json",spectral,rates,modules)
    assert model.read_bank(folder/"spectral.json",rates,modules)==spectral
    for i in range(6):
        wet,m=folder/f"spectral-{i}.wav",folder/f"spectral-{i}.json"
        subprocess.run(model.render_command(renderer,spectral,i,source,wet,m,dry=folder/f"spectral-{i}-dry.wav"),check=True,capture_output=True)
        data=json.loads(m.read_text())
        assert data["outputSamples"]>0 and data["outputEnvelope"]
        ffts=[n for n in data["nodes"] if n.get("fftSize",0)]
        assert bool(ffts)==(i!=0)
        if i==2: assert ffts[0]["fftForwardFrames"]==1
        if i==5: assert ffts[0]["fftForwardFrames"]>1
    time_pitch=model.read_bank(model.ROOT/"docs"/"PRESET_TIME_PITCH.json",rates,modules)
    model.save_bank(folder/"time-pitch.json",time_pitch,rates,modules)
    assert model.read_bank(folder/"time-pitch.json",rates,modules)==time_pitch
    for i in range(6):
        wet,m=folder/f"time-pitch-{i}.wav",folder/f"time-pitch-{i}.json"
        subprocess.run(model.render_command(renderer,time_pitch,i,source,wet,m,dry=folder/f"time-pitch-{i}-dry.wav"),check=True,capture_output=True)
        data=json.loads(m.read_text())
        assert data["outputSamples"]>0 and data["outputEnvelope"]
        if i in (1,2,3): assert data["nodes"][0]["wsolaFrames"]>0 and data["nodes"][0]["wsolaComparisons"]>0
        if i==4: assert data["nodes"][0]["fftForwardFrames"]>0
    events=model.read_bank(model.ROOT/"docs"/"PRESET_EVENTS.json",rates,modules)
    model.save_bank(folder/"events.json",events,rates,modules)
    assert model.read_bank(folder/"events.json",rates,modules)==events
    for i in range(6):
        wet,m=folder/f"event-{i}.wav",folder/f"event-{i}.json"
        subprocess.run(model.render_command(renderer,events,i,source,wet,m,dry=folder/f"event-{i}-dry.wav"),check=True,capture_output=True)
        data=json.loads(m.read_text())
        assert data["outputSamples"]>0 and data["outputEnvelope"]
        maps=[n for n in data["nodes"] if n.get("eventSlices",0)]
        assert bool(maps)==(i!=0)
        for node in maps:
            cuts=node["eventBoundaries"]
            assert len(cuts)==node["eventSlices"]+1 and cuts[0]==0 and cuts[-1]==node["inputSamples"]
            assert all(a<b for a,b in zip(cuts,cuts[1:]))
    # Long Windows command lines are compacted into an owned temporary sidecar.
    big=copy.deepcopy(automation)
    points=[[i/15,(i%3)/2] for i in range(16)]
    big["buttons"][0]["chain"]=[{"type":"peakEq","modulation":{
        "frequencyHz":{"points":points,"from":400,"to":1200},
        "gainDb":{"points":points,"from":0,"to":0},
        "q":{"points":points,"from":.7,"to":.7}
    }} for _ in range(64)]
    big=model.validate(big,rates,modules)
    wet,m=folder/"big.wav",folder/"big.json"
    cmd=model.render_command(renderer,big,0,source,wet,m,trim=False)
    assert "--mod-file" in cmd and "--mod" not in cmd
    subprocess.run(cmd,check=True,capture_output=True)
    data=json.loads(m.read_text())
    assert len(data["nodes"])==64 and all(n["modulationLanes"]==3 for n in data["nodes"])
    node=copy.deepcopy(automation["buttons"][1]["chain"][0])
    node["modulation"]["frequencyHz"]["to"]=10000
    assert model.clip_modulation(node,"frequencyHz",0,3920)==1
    assert node["modulation"]["frequencyHz"]["to"]==3920
print("Editor model and all eight six-preset banks passed")

