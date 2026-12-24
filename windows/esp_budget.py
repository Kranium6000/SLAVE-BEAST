"""Shared hypothetical ESP32-S3 cycle model; never a hardware benchmark."""
import math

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
    ("vocoder", (55,110,220)),
    ("wsola", (32,64,128)),
    ("eventShuffle eventRepeat eventStutter eventReverse", (12,24,48)),
]
NODE_COST = {name: cost for names, cost in GROUPS for name in names.split()}
PROFILES = ("fast", "middle", "slow")
CLOCK = 240_000_000


def src_work(source_rate, target_rate, input_count, output_count):
    """Native logical taps and estimated folded multiplications/extra adds.

    Boundary windows and nonsymmetric phases use the full 64 taps. On the
    normal audio path phases 0 and 32 fold exact symmetric coefficients.
    Counts describe operations, not hardware timings.
    """
    if source_rate==target_rate or not input_count or not output_count:
        return 0,0,0
    taps=64*output_count
    # Interior window centered at floor(i*source_rate/target_rate).
    lo=min(output_count,(31*target_rate+source_rate-1)//source_rate)
    hi=max(lo,min(output_count,(max(0,input_count-32)*target_rate+source_rate-1)//source_rate))
    period=target_rate//math.gcd(source_rate,target_rate)
    def occurrences(residue):
        return (hi-1-residue)//period-(lo-1-residue)//period
    # Model normal native rates, which have short exact rational cycles.
    folded=0
    if period<=64:
        for i in range(period):
            phase=(i*source_rate%target_rate)*64//target_rate
            if phase in (0,32):
                folded+=occurrences(i)*(31 if phase==0 else 32)
    return taps,taps-folded,folded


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
    in_taps,in_macs,in_pairs=src_work(48000,rate,n,prep)
    out_taps,out_macs,out_pairs=src_work(rate,48000,wet,out)
    taps=in_taps+out_taps
    tables = int(rate != 48000 and prep > 0) + int(rate != 48000 and out > 0)
    phases = ((rate // math.gcd(rate, 48000)) if prep else 0) + ((48000 // math.gcd(rate, 48000)) if out else 0) if rate != 48000 else 0
    fft_butterflies=sum((node.get("fftForwardFrames",0)+node.get("fftInverseFrames",0))*(node["fftSize"]//2)*int(math.log2(node["fftSize"])) for node in m["nodes"] if node.get("fftSize",0))
    result = {}
    for i, profile in enumerate(PROFILES):
        scan = (5, 10, 20)[i]
        copy = (5, 10, 20)[i]
        overhead = (12, 24, 48)[i]
        tap = (3, 6, 10)[i]
        pair_add = (1, 1, 2)[i]
        kernel = (100_000, 500_000, 2_000_000)[i]
        stages = {
            "pcmIn": n * (8, 16, 32)[i],
            "inputSrc": n * scan + (in_macs*tap+in_pairs*pair_add+prep*overhead if rate != 48000 else prep*copy),
            "trim": prep * (24, 48, 96)[i] if trim else 0,
            "dspSetupAndTail": m["trimmedSamples"] * scan + m["tailSamples"] * copy
                + m["tailFadeSamples"] * overhead,
            "outputSrc": (wet * scan + out_macs*tap+out_pairs*pair_add+out*overhead) if rate != 48000 else 0,
            "srcKernel": phases * kernel / 64,
            "pcmOut": out * (20, 40, 80)[i],
            "levelTargets": ((m["trimmedSamples"] if m.get("inputRmsEnabled") else 0)+
                             (out if m.get("outputRmsEnabled") else 0))*(12,24,48)[i],
        }
        nodes = []
        for node in m["nodes"]:
            name = node["id"]
            count = max(node["inputSamples"], node["outputSamples"])
            cycles = count * NODE_COST[name][i] + 2048 * (i+1)
            cycles += node["scratchSamples"] * copy
            cycles += node.get("blendSamples",0)*(12,24,48)[i]
            lanes=node.get("modulationLanes",0)
            if name=="vocoder":
                bands=node.get("vocoderBands",24)
                # Two specialized bandpasses plus envelope and gain per band.
                cycles += count*bands*(22,44,88)[i]
                cycles += math.ceil(count/max(1,rate//1000))*bands*(100,200,400)[i]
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
    return {"model": "uncalibrated-scenarios-v8", "deviceBenchmark": False, "clockHz": clock,
            "processingRate": rate, "sourceSamples": n, "outputSamples": out,
            "eventAnalysisSamples":sum(node.get("eventAnalysisSamples",0) for node in m["nodes"]),
            "fftButterflies": fft_butterflies,"wsolaComparisons":sum(n.get("wsolaComparisons",0) for n in m["nodes"]),"wsolaFilterTaps":sum(n.get("wsolaFilterTaps",0) for n in m["nodes"]),"srcTaps": taps, "srcMacs": in_macs+out_macs, "srcPairAdds": in_pairs+out_pairs, "kernelBuilds": tables, "kernelPhases": phases, "scenarios": result,
            "bufferBytes": memory, "bufferBytesTotal": sum(memory.values())}



def for_preview(metrics, *, trim=True):
    """Project the actual chain counters onto a mono 48 kHz ESP capture.
    Other source rates/channels are normalized by duration, not PC timing.
    """
    m = dict(metrics)
    m["sourceSamples"] = round(metrics["sourceSamples"]*48000/metrics["sourceRate"])
    m["sourceRate"], m["sourceChannels"] = 48000, 1
    return estimate(m,trim=trim)

