# SLAVE BEAST — DSP & editor roadmap
Working specification · 2026-12-22
Roadmap. See [DSP Core 0.2](DSP_CORE.md) for implemented/host-tested functionality. The roadmap is not a firmware release.

## Product
Six (provisional) momentary buttons. Hold to capture, release to render and play.
A new press interrupts playback and starts a fresh capture. No computer, screen,
internet or menus required for normal use. The Windows editor is for adult
sound design and configuration. Audio is not persistently saved by the toy.

Soft release-to-first-audio goal: ~1 s. Longer processing is allowed; acknowledge release immediately, show progress/activity feedback (LED sequence or optional process sound), interrupt feedback when ready or on a new button. Do not reject a chain solely for latency.
A long rendered sound does not need to be complete before playback starts if
the chain is safely streamable and can keep its output queue filled. Exact
board and breakouts must be confirmed before pin mapping. Battery supply:
4 × AA and regulated 5 V; regulator not yet ordered. No simultaneous USB/battery
power without a verified power path.

## Architecture
Shared portable C++ DSP library; ESP-IDF device backend and PC audio backend.
Windows editor front end uses descriptors exported by the shared engine rather
than handwritten duplicate parameter definitions. Choose final UI framework
when the audio audition path is working (provisional: .NET/WPF + C++ bridge).

Capture (fixed 48 kHz mono logical signal) → clean/trim → analysis → configurable
graph → render/resample → playback at fixed I2S rate → mandatory output limit.
48 kHz I2S is provisional until the exact microphone/driver is verified.

### Rates and buffers
- Internal chain processing rates: 48, 32, 24, 16, 12, 8 kHz, initially 24 kHz
  default. These are choices to test, not a promise of proportional CPU savings.
- Record at 48 kHz with efficient storage (initially 16-bit PCM or float32,
  selected after conversion/noise measurements); work buffers float32.
- One quality-controlled, anti-aliased conversion when entering/leaving a chain;
  native high-rate processing and per-module oversampling later. Avoid redundant
  conversions. Filters, delay times, pitch algorithms must use actual rate.
- Initial maximum record 8 s, max output 16 s, adjustable within measured
  memory limits. 8 seconds at 48 kHz int16 mono = 768,000 bytes; 16 s at 24 kHz
  float32 = 1,536,000 bytes. Reserve dry source for cancellations and fallback.
- No allocations in active audio callback; provision scratch on chain compile
  or use a bounded arena. DMA internal RAM, large buffers PSRAM when suitable.
- Guard arithmetic, buffer lengths, NaNs, infinities, extreme feedback, empty
  inputs and unexpectedly long tails. On errors, cancel or fall back quietly.
- Separate whole-buffer nodes from streamable block nodes. Buffer boundaries
  carry explicit sample rate, length, max output length and channel layout.

### Global cleanup
Adaptive RMS/noise-floor trim, onset/offset thresholds with hysteresis and
minimum-duration detection; pre/post padding (provisional 50 ms), fades,
DC removal, optional low-cut, optional gated gain/normalization. Do not remove
internal silences by default. Preserve quiet non-voice sounds; dedicated test
fixtures for whisper, toy noise, taps, consonants and background. Silence-only
capture produces no output. Expose automatic trim and explicit Crop node separately.
Measure acoustic SPL and set hardware + software limits before child use;
no preset can bypass the final safety gain/limit. Digital peak limit alone
does not establish safe acoustic loudness.

## Node contract
Stable type ID and version; parameter IDs, type, unit, bounds, defaults, display
scaling, modulation rules (fixed / random-per-trigger / random-per-slice /
envelope / LFO / sample-and-hold / analysis source), wet/dry, bypass.
Capabilities: whole-buffer or streamable, rate support, scratch size, worst
output-length policy, tail policy, reset, deterministic seed, cancellation checks.
Validate chain before activation, reject unsupported nodes or excessive memory.
Per-node duration measurement, output length, peak memory and error status.
Random may be repeatable with explicit seed; no runaway feedback.

## Effects: staged development
P0 best return on effort; P1 next after core; P2 optimization/measurement
required; P3 exploratory. Every entry below is a target, not a shipped feature.
Core 0.9 has 47 effect types and 42 automatable parameters (including four shared granular nodes): fixed sample editing, distortion, filters, modulation, lightweight reverb, dynamics and utilities; shared tail, trim, optimized SRC, metadata and cancellation. See DSP_CORE.md for actual implemented IDs. Transient-based slicing and overlap crossfades, advanced granular/WSOLA, independent formant, FFT/spectral, expanded state-aware modulation (granular/space/dynamics and cross-node routing), additional variants and hardware are still planned. Inspect the user's REAPER waveshaper reference when provided, including its license before any code reuse.

| Group | Planned nodes | Priority | Key acceptance checks |
|---|---|---|---|
| Input and utilities | Auto Trim, Crop, DC Block, Fade, Gain, Normalize, Silence, Wet/Dry | P0 | untouched internal pause, clean boundaries, zero input, finite output |
| Sample editing | Reverse, Repeat, Slice (fixed/transient), Shuffle, Stutter, Loop/Ping Pong, Crossfade | P0 | deterministic seed, boundaries, max length, no clicks |
| Pitch and time | Varispeed, Pitch Envelope, Drift, Octaver, Harmonizer, Pitch Quantizer | P0/P1 | measured pitch/rate, anti-aliasing, duration cap |
| EQ and filter | Parametric EQ, LP, HP, BP, Notch, Shelf, All-pass, Comb, Tilt, Resonator Bank, Filter Morph, Vowel Filter, Wah | P0/P1 | frequency response, stability, sensible Q and frequency ranges |
| Distortion | Soft/Hard Clip, Waveshaper, Saturation, Wavefolder, Rectifier, Bitcrusher, Rate Reducer, Slew, Chebyshev, Bias | P0/P1 | transfer shape, no NaNs/DC surprises, aliasing control |
| Delay and modulation | Delay, Multi-tap, Ring, AM, Tremolo, Vibrato, Chorus, Flanger, Phaser, Modulated Delay, Frequency Shift, Sample & Hold | P0/P1 | impulse response, stable feedback, correct reset and modulation |
| Dynamics | Gate, Expander, Compressor, Limiter, Transient Shaper, Envelope Shaper | P1 | threshold/attack/release, separate non-bypassable final protection |
| Reverb | Diffusion, Schroeder, FDN, Spring-like, Reverse Delay/Reverb, Freeze, Shimmer | P1/P2 | RT/decay, bounded tail, feedback stability |
| Advanced sample | Granular, Granular Delay, Multi-voice Swarm, Temporal Scramble, Random Crop | P1/P2 | bounded voices, repeatable grains, overlap, no underflow |
| Advanced pitch | Independent Pitch Shift, Formant Shift, Time Stretch, Doppler | P2 | intelligibility, independent control, acceptable quality vs cost |
| Spectral | FFT infrastructure, Paulstretch-style, Freeze, Blur, Phase Randomizer, Spectral Gate/Smear/Shift/Scramble, Vocoder, Harmonic Isolation, Cross-synthesis | P2/P3 | identity reconstruction, overlap-add, FFT window/rate, CPU/memory, first audio |
| Exotic | Packet-style digital corruption, Random Walk, audio-rate modulation, additive resynthesis, convolution with short IRs | P2/P3 | bounded resource usage, robust behavior on short clips |
 
### Stretch family
Use a shared spectral frame/window/overlap infrastructure; extreme stretch is not
the same as ordinary time stretch, pitch shift or varispeed. Implement a
Paulstretch-inspired mode for long clouds and separate granular mode for rapid
microedits. Output length/tail bounded independently of stretch ratio. Support
optional lower rate, smaller FFT windows and simplified modes. Preserve
determinism for tests. Do not promise full spectral suite before on-device bench.

## Analysis and modulation
Always-available cheap features: peak, RMS, envelope, duration, approximate
transient positions. Optional features requested by the compiled graph: pitch
with confidence, spectral centroid, tonality/noisiness, slice markers.
No speech-only detection. Reuse shared analysis results, avoid repeating FFT or
pitch estimation for multiple nodes where feasible. Treat low-confidence pitch
as unavailable, use defined fallback rather than unstable modulation.

Parameter sources: constant, seeded random, LFO, user envelope normalized to
input/output duration, input envelope, slice event, analysis value, optional
audio-rate modulation. Clamp modulated parameters to validated bounds.
UI shows range, source, seed/lock; new trigger can reroll all unlocked values.

## Example six-button bank (proposed, editable)
1. Original: Auto Trim → normalize gently → protected output.
2. Creature: varispeed → formant (when ready) → saturation → resonator → reverb.
3. Babble: slice → shuffle → per-slice pitch → stutter → delay.
4. Mouse: varispeed → pitch drift → short echo.
5. Ghost: crop → spectral stretch → phase randomization → diffusion.
6. Machine: envelope follower → ring → bitcrusher → comb → optional repeats.
The advanced presets should have P0 substitutes until all nodes are available.

## Windows workflow
1. Select physical button/profile.
2. Record/import a short local reference audio clip.
3. View dry waveform and trim preview; optional dry/processed comparison.
4. Add, reorder, duplicate, bypass nodes using searchable categories; inspector
   auto-generated from descriptors.
5. Adjust params and audition; randomize unlocked values and A/B snapshots.
6. Choose chain rate and quality, set output/tail limit, see estimated budget.
7. Run benchmark on actual device with fixed reference lengths and a fixed seed.
8. Save offline preset / bank JSON (versioned) or explicitly write to device;
   validate, stage, commit atomically, read back and confirm. Device retains
   working preset without PC.
9. Keep undo/redo, preset snapshots, module reuse. Future parallel branches,
   mixers and bounded feedback can be introduced after stable serial chains.

### Budget UI per chain
Show release-to-first-audio wall clock vs 1000 ms, total render ms, worst
per-block render time vs block deadline, per-node times, projected output
duration, peak memory incl. scratch, and rate. Benchmark 0.1, 1, 3, 8 s inputs
and representative voice/noise/transient signals at 48/32/24/16 kHz. Repeat
trials with fixed seed; record board, firmware build, actual sample rate, power
mode and algorithm settings. Display measured vs predicted separately;
PC timings are for PC, not an ESP capacity estimate. Flag stale or unmeasured
chains. Warn before write, allow safe quality fallback or reject unschedulable
preset. Cancellation checkpoints allow a new press to take priority. Whole
buffer chains require bounded pre-render; streamed chains require sufficient
pre-roll and reliable buffer fill. Benchmark before enabling aggressive modes.

## Development gates and test milestones
| Gate | Deliverable | Definition of done |
|---|---|---|
| A | portable engine v0.2 | rate-aware node interface, safe allocation plan, trim, cancel, deterministic test harness |
| B | PC audition CLI | read/write WAV, offline chain execution, reference fixtures, per-node metrics |
| C | ESP bring-up | identify board, build/flash probe via USB, verify PSRAM, pin map, I2S capture + playback + one button |
| D | embedded P0 library | same engine on device, six-button state machine, clean interrupts, protected output, measured latency |
| E | USB configuration | capabilities/metrics/preset staging, commit and read-back, safe fallback and recoverable error cases |
| F | Windows editor MVP | chain and parameter editing, audition, rate selection, budget, read/write device |
| G | DSP expansion | P1 then P2 effects benchmarked individually and in realistic chains |
| H | finished toy | battery runtime/current, brownout, thermal and acoustic measurements, enclosure and secured battery compartment |

Gates A/B can proceed before hardware arrives. Do not assign GPIOs or enable a
real speaker until exact board/module are confirmed. App editor need not wait
for all effects; descriptors and versioning let new nodes appear automatically.

**0.10 update:** Shared FFT/STFT, Paulstretch-inspired stretch, spectral freeze, spectral smear and approximate formant-envelope warp are implemented. Six additional frame-rate modulation targets. More advanced phase-vocoder/WSOLA and independent formant separation remain future work; see [SPECTRAL.md](SPECTRAL.md).

**0.11 update:** Independent pitch/time WSOLA and phase-vocoder stretch with simple onset phase reset are implemented. Next: transient-based sample slicing and event-aware edits, additional routing and device integration. Advanced phase locking, transparent formant separation and actual hardware profiling remain open. See [TIME_PITCH.md](TIME_PITCH.md).

**0.12 update:** Shared low-cost transient detector and event shuffle/repeat/stutter/reverse implemented. Actual event maps are exported for preview. Next: flexible parallel wet/dry routing with bounded memory and deterministic length handling, plus device integration. See [EVENT_SLICING.md](EVENT_SLICING.md).

**0.12.1 distribution:** Windows installer packaging, versioned releases,
background update check and integrity-verified download. User banks/settings
are external to the installation. Windows acceptance and the first real
update between published versions remain verification gates.
