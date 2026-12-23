# ESP32-S3 performance scenarios (uncalibrated)

Run after building the host renderer:

```sh
python tools/estimate_esp.py --renderer build/slave-beast-render --seconds 3 8
python tools/estimate_esp.py --renderer build/slave-beast-render --seconds 3 8 --rate 48000
python tools/estimate_esp.py --renderer build/slave-beast-render --json
python tools/estimate_esp.py --metrics metrics.json
```

The actual engine is run on a synthetic sustained mono tone to obtain all
intermediate lengths; the no-trim option disables silence detection. The model
ignores host elapsed time. It estimates work on one hypothetical 240 MHz core,
with three explicitly assumed cycle costs for each processing category.
These are **scenarios, not device benchmark results, bounds, or confidence
intervals**. Costs in the Python source are deliberately editable. No Xtensa
compiler, emulator, or board was available for calibration. Interrupts,
PSRAM/cache effects, actual generated instructions, DMA, scheduling, and startup
latency are not modeled separately. The test verifies accounting, not accuracy.

Current full-buffer design: PCM conversion, input conversion, trim, DSP,
output conversion, peak limiting and PCM conversion are charged after release.
The 64-tap SRC does 64 MAC iterations per nonidentity output sample; in the
middle scenario there are 6 hypothetical cycles per tap, plus 24 per output
sample. A single kernel cache is rebuilt on down/up conversion, with 500k
assumed cycles per full 64-phase rebuild in the middle scenario, scaled by the actual number of phases in 0.8. Identity input resampling is charged scan and copy; identity output transfers ownership. A streamed implementation could shift work to
capture/playback and drastically change release latency.

Memory estimates conservatively sum separate logical buffers (including some with disjoint lifetimes), retained dry PCM, output PCM, and kernel; no allocator, stack, DMA, or OS usage. Identity output reuses the working buffer. This is intentionally not an actual firmware PSRAM peak. 0.8 removes varispeed scratch and sizes working/scratch by actual chain lengths. Firmware still needs explicit allocation and heap measurements.

## Automation (0.9)

Active lanes are charged extra hypothetical per-sample costs plus control-tick costs at approximately 1 kHz. Lane storage is accounted separately. Static chains are unchanged. These coefficients remain uncalibrated.

## Next steps

1 second is an advisory goal, not a hard limit. Feedback during longer rendering must be immediate and interruptible.

- Preallocate reusable device storage using the shared chain preflight, and chunk PCM conversion.
- Benchmark cheap halfband/integer-factor conversion and capture-time input
  conversion; compare quality to current SRC using swept sine and voice.
- Consider playback at the processing rate where hardware permits, or
  block-resample output during playback with measured underrun protection.
- Measure each stage on the actual ESP32-S3 with cycle counts and wall-clock
  time, SRAM/PSRAM placement, 0.1/1/3/8 s clips, and cold/warm caches.
- Measure release to first I2S output separately from full render.
- Fit per-node and SRC costs from those measurements. Use this calibrated
  estimator for editor budget feedback, retaining recording duration and
  sample-rate controls. Never label uncalibrated scenarios as device timings.

## FFT extension (0.10, model v4)

Actual forward and inverse FFT counts and FFT size feed butterfly estimates (N/2 * log2(N) per transform). Frame work and initialization are charged separately. Cycle coefficients are hypothetical, not measured on ESP hardware.

## Time/pitch extension (0.11, model v5)

WSOLA reports actual overlap correlation sample comparisons, FIR tap multiplies and synthesis frame counts. Phase vocoder uses actual FFT counts plus a separate phase-analysis charge per bin. Coefficients remain hypothetical, not measured on ESP hardware.

## Event extension (0.12, model v6)

Actual detector sample visits, slice counts and edited joins feed the scenario model. The coefficients remain hypothetical; detector timing and PSRAM behavior require hardware measurements.
