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
assumed cycles per rebuild in the middle scenario. Identity resampling is
charged only scan and copy. A streamed implementation could shift work to
capture/playback and drastically change release latency.

Memory estimates sum separate desktop-style working, scratch, input and
output floats, retained dry PCM, output PCM, and kernel; no allocator, stack,
DMA, or OS usage. This is intentionally not an actual firmware PSRAM peak.
At 8 s, 48 kHz, Swamp's rate scratch capacity makes this layout infeasible
on an 8 MiB board. Do not copy the host allocation strategy into firmware.

## Next steps

- Preallocate reusable storage, size variable-length scratch by preflight,
  keep only necessary buffers alive, and chunk PCM conversion.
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
