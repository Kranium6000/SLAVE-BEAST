#!/usr/bin/env python3
"""Uncalibrated ESP32-S3 cycle scenarios from actual native renderer sample counts.

No host timings are used; these are neither measured cycles nor bounds.
"""
import argparse
import copy
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "windows"))
import model

from esp_budget import NODE_COST, PROFILES, CLOCK, estimate

def fixture(path, seconds):
    rate = 48000
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        w.writeframes(b"".join(struct.pack("<h", int(10000*math.sin(2*math.pi*220*i/rate)
                         * (0.75+0.25*math.sin(2*math.pi*3*i/rate)))) for i in range(round(rate*seconds))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--renderer", default=model.find_renderer())
    parser.add_argument("--bank", type=Path, default=ROOT/"docs/PRESET_EXPANDED_DSP.json")
    parser.add_argument("--seconds", nargs="+", type=float, default=[3, 8])
    parser.add_argument("--rate", type=int, help="Override all processing rates")
    parser.add_argument("--metrics", type=Path, help="Use existing native metrics instead of a bank")
    parser.add_argument("--no-trim", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.metrics:
        print(json.dumps(estimate(json.loads(args.metrics.read_text()), trim=not args.no_trim), indent=2))
        return
    if not args.renderer:
        parser.error("Build native renderer or pass --renderer")
    rates, modules = model.catalog(args.renderer)
    assert set(NODE_COST) == set(modules), "Update model costs for changed catalog"
    bank = model.read_bank(args.bank, rates, modules)
    if args.rate:
        bank = copy.deepcopy(bank)
        for button in bank["buttons"]:
            button["processingSampleRate"] = args.rate
        bank = model.validate(bank, rates, modules)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        for seconds in args.seconds:
            if not 0 < seconds <= bank.get("maxRecordingSeconds", 8):
                parser.error("Seconds exceeds recording limit or is nonpositive")
            source = d/"in.wav"
            fixture(source, seconds)
            for button in bank["buttons"]:
                cmd = model.render_command(args.renderer, bank, button["id"], source, d/"out.wav",
                                           d/"metrics.json", trim=not args.no_trim)
                m = json.loads(subprocess.check_output([*cmd, "--overwrite"], text=True))
                rows.append(dict(name=button["name"], seconds=seconds,
                                 budgetMs=bank.get("latencyBudgetMs",1000),
                                 **estimate(m, trim=not args.no_trim)))
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print("Hypothetical scenarios (ms), NOT device benchmarks or bounds.")
        print(f"{'Preset':<16} {'s':>4} {'kHz':>5} {'Fast':>8} {'Middle':>8} {'Slow':>8} {'MiB*':>7}")
        for r in rows:
            values = [r["scenarios"][p]["ms"] for p in PROFILES]
            print(f"{r['name']:<16} {r['seconds']:4g} {r['processingRate']/1000:5g} " +
                  " ".join(f"{v:8.0f}" for v in values)+f" {r['bufferBytesTotal']/2**20:7.2f}")
        print("* Host-style buffer accounting, incl. dry PCM; not measured device peak.")

if __name__ == "__main__":
    main()
