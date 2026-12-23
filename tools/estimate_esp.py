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

# cycles per processed sample (fast / middle / slow hypothetical assumptions)
GROUPS = [
    ("gain reverse crop slice bias fade", (8, 16, 32)),
    ("normalize repeat pingPong shuffle", (12, 24, 48)),
    ("lowpass highpass dcBlock hardClip rectifier slew chebyshev rateReduce", (16, 32, 64)),
    ("allpass peakEq bandpass notch lowShelf highShelf ring tremolo echo bitcrusher wavefolder gate stutter", (24, 48, 96)),
    ("rate comb diffusion chorus vibrato flanger phaser waveshape limiter transient", (40, 80, 160)),
    ("compressor", (55, 110, 220)),
    ("reverb", (100, 200, 400)),
    ("timeStretch pitchShift grainCloud grainFreeze", (80, 160, 320)),
    ("paulStretch spectralFreeze spectralSmear formantShift", (12,24,48)),
    ("phaseVocoder", (12,24,48)),
    ("wsola", (32,64,128)),
    ("eventShuffle eventRepeat eventStutter eventReverse", (12,24,48)),
]
NODE_COST = {name: cost for names, cost in GROUPS for name in names.split()}
PROFILES = ("fast", "middle", "slow")
CLOCK = 240_000_000


def estimate(m, *, trim=True, clock=CLOCK):
    """Model full-buffer serial render; kernel rebuilds included for rate round trips."""
    if m["sourceRate"] != 48000 or m["sourceChannels"] != 1 or m["outputRate"] != 48000:
        raise ValueError("ESP scenario needs mono 48 kHz input/output")
    if clock <= 0:
        raise ValueError("Clock must be positive")
    rate = m["processingRate"]
    n, prep, wet, out = (m[k] for k in ("sourceSamples", "preparedSamples", "renderedSamples", "outputSamples"))
    # Finite scans, conversion, copying and post-peak limiting are included.
    # A single kernel cache is overwritten by alternating down/up cutoffs.
    taps = 64 * (prep + out) if rate != 48000 else 0
    tables = int(rate != 48000 and prep > 0) + int(rate != 48000 and out > 0)
    phases = ((rate // math.gcd(rate, 48000)) if prep else 0) + ((48000 // math.gcd(rate, 48000)) if out else 0) if rate != 48000 else 0
    fft_butterflies=sum((node.get("fftForwardFrames",0)+node.get("fftInverseFrames",0))*(node["fftSize"]//2)*int(math.log2(node["fftSize"])) for node in m["nodes"] if node.get("fftSize",0))
    result = {}
    for i, profile in enumerate(PROFILES):
        scan = (5, 10, 20)[i]
        copy = (5, 10, 20)[i]
        overhead = (12, 24, 48)[i]
        tap = (3, 6, 10)[i]
        kernel = (100_000, 500_000, 2_000_000)[i]
        stages = {
            "pcmIn": n * (8, 16, 32)[i],
            "inputSrc": n * scan + prep * (64 * tap + overhead if rate != 48000 else copy),
            "trim": prep * (24, 48, 96)[i] if trim else 0,
            "dspSetupAndTail": m["trimmedSamples"] * scan + m["tailSamples"] * copy
                + m["tailFadeSamples"] * overhead,
            "outputSrc": (wet * scan + out * (64 * tap + overhead)) if rate != 48000 else 0,
            "srcKernel": phases * kernel / 64,
            "pcmOut": out * (30, 60, 120)[i],
        }
        nodes = []
        for node in m["nodes"]:
            name = node["id"]
            count = max(node["inputSamples"], node["outputSamples"])
            cycles = count * NODE_COST[name][i] + 2048 * (i+1)
            cycles += node["scratchSamples"] * copy
            lanes=node.get("modulationLanes",0)
            fft_size=node.get("fftSize",0)
            if fft_size:
                forward=node["fftForwardFrames"]
                inverse=node["fftInverseFrames"]
                butterflies=(forward+inverse)*(fft_size//2)*int(math.log2(fft_size))
                # Assumptions only: complex butterflies, bit reversal/window/
                # magnitude and bin ops, plus one-time trig table preparation.
                cycles += butterflies*(18,36,72)[i]
                cycles += fft_size*(forward+inverse)*(18,36,80)[i]
                cycles += fft_size*(200,500,1000)[i]
                cycles += inverse*lanes*(250,500,1000)[i]
                if lanes:cycles+=count*(8,16,32)[i] # optional follower scan
                if name=="phaseVocoder":
                    cycles += (fft_size//2+1)*inverse*(100,220,440)[i]
            elif name=="wsola":
                cycles += node.get("wsolaComparisons",0)*(24,48,96)[i]
                cycles += node.get("wsolaFilterTaps",0)*(4,8,16)[i]
                cycles += node.get("wsolaFrames",0)*(300,600,1200)[i]
                if lanes:cycles += node.get("wsolaFrames",0)*lanes*(250,500,1000)[i]+count*(8,16,32)[i]
            elif name.startswith("event"):
                cycles += node.get("eventAnalysisSamples",0)*(18,36,72)[i]
                cycles += node.get("eventJoins",0)*max(1,rate//500)*(12,24,48)[i]
                cycles += node.get("eventSlices",0)*(200,400,800)[i]
                if lanes:cycles += node.get("eventSlices",0)*lanes*(250,500,1000)[i]+count*(8,16,32)[i]
            elif lanes:
                cycles += count*lanes*(18,36,72)[i]
                cycles += math.ceil(count/max(1,rate//1000))*lanes*(250,500,1000)[i]
            nodes.append({"id": name, "ms": cycles / clock * 1000})
            stages["node:" + str(node["index"]) + ":" + name] = cycles
        result[profile] = {
            "ms": sum(stages.values()) / clock * 1000,
            "stageMs": {k: v / clock * 1000 for k, v in stages.items()},
            "nodes": nodes,
        }
    # Reproduces host-style separate owned buffers, plus retained dry PCM.
    # This is NOT a measured PSRAM heap peak; excludes runtime/DMA/stack/allocator.
    memory = {
        "dryPcm": 2*n, "inputFloat": 4*n,
        "workingFloat": 4*m["audioCapacitySamples"],
        "scratchFloat": 4*m["scratchCapacitySamples"],
        "outputFloat": 4*out if rate != 48000 else 0, "outputPcm": 2*out,
        "kernel": 64*64*4+16,
        "automationLanes": sum(node.get("modulationLanes",0) for node in m["nodes"])*172,
    }
    return {"model": "uncalibrated-scenarios-v6", "deviceBenchmark": False, "clockHz": clock,
            "processingRate": rate, "sourceSamples": n, "outputSamples": out,
            "eventAnalysisSamples":sum(node.get("eventAnalysisSamples",0) for node in m["nodes"]),
            "fftButterflies": fft_butterflies,"wsolaComparisons":sum(n.get("wsolaComparisons",0) for n in m["nodes"]),"wsolaFilterTaps":sum(n.get("wsolaFilterTaps",0) for n in m["nodes"]),"srcTaps": taps, "kernelBuilds": tables, "kernelPhases": phases, "scenarios": result,
            "bufferBytes": memory, "bufferBytesTotal": sum(memory.values())}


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
