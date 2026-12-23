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

renderer = str(Path(sys.argv[1]).resolve())
rates, modules = model.catalog(renderer)
bank = model.read_bank(model.ROOT / "docs" / "PRESET_EXAMPLE.json", rates, modules)
assert len(bank["buttons"]) == 6 and len(modules) == 12
assert model.bounds(modules["peakEq"]["parameters"][0], 8000)[1] == 3920
assert model.new_node("rate", modules, 24000)["ratio"] == 1

def rejects(edit):
    b = copy.deepcopy(bank)
    edit(b)
    try:
        model.validate(b, rates, modules)
    except ValueError:
        return
    raise AssertionError("Invalid bank accepted")

rejects(lambda b: b["buttons"][0].update(id=1))
rejects(lambda b: b["buttons"][0].update(processingSampleRate=999))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"crop", "start":.8, "end":.2}]))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"gain", "gain":float("nan")}]))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"ring", "frequencyHz":12000}]))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"reverse"}]*65))
rejects(lambda b: b["buttons"][0].update(chain=[{"type":"echo", "typo":1}]))
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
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
        cmd = model.render_command(renderer, bank, i, source, out, metrics, trim=False)
        subprocess.run(cmd, check=True, capture_output=True)
        m = json.loads(metrics.read_text())
        assert m["platform"] == "host" and m["deviceBenchmark"] is False
        assert m["processingRate"] == bank["buttons"][i]["processingSampleRate"]
        assert m["outputSamples"] > 0 and out.is_file()
        assert m["timingMs"]["total"] >= 0
        for n in m["nodes"]:
            assert {"index","elapsedMs"} <= n.keys()
    assert "!reverse" in model.render_command(renderer, bank, 0, source, out, metrics)
print("Editor model and all six preset auditions passed")
