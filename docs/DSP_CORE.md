# DSP Core 0.12 — portable foundation

Implemented and tested on the host. ESP build, timing and physical audio remain
unverified. The firmware remains a bring-up probe, not the soundbox firmware.

## Rates and storage
- The default logical I/O rate is 48 kHz; Buffer.rate explicitly identifies
  the processing rate. Valid rates: 48, 32, 24, 16, 12, 8 kHz.
- Compact int16 PCM capture/playback conversion; float32 working buffers.
- Explicit resample() using a 64-phase, 64-tap windowed-sinc table (16 KiB
  caller-owned workspace). No heap allocation in engine. The prototype
  quality is measured on synthetic host fixtures, not a fully characterized
  SRC or an on-device performance guarantee. Separate non-overlapping
  float buffers required; in/out sizes preflighted. Desktop import also permits 8–192 kHz source rates (maximum 6:1 per SRC pass), including non-native 44.1 kHz; see the desktop renderer. Rate node is lightweight
  linear varispeed, NOT the anti-aliased SRC and can alias at fast ratios.
- Filter frequencies bounded below Nyquist; delay times computed in ms using
  the current rate. Work buffers preallocated by caller.
- 24 kHz intended default for the eventual app, not hardcoded into process().

## Module descriptor catalog
Stable IDs, versions, category, parameter bounds/defaults/units, rate-dependent
Nyquist bounds and length-change flags. The wholeBuffer flag distinguishes
operations requiring a full take from those that can eventually be streamed;
the current process() renders one buffer and does NOT preserve state across
calls. Bypass supported. UI parameter descriptors are C++ metadata only;
the Windows editor consumes the native descriptors.

| ID | Parameters | Behavior |
|---|---|---|
| gain | gain | linear gain |
| reverse | — | reverse take |
| ring | frequencyHz, mix | sine ring modulation |
| echo | delayMs, feedback | feedback echo with bounded shared decay window |
| rate | ratio | linear varispeed |
| crop | start, end | normalized [0,1] range, rounding out to samples |
| lowpass | frequencyHz | one-pole lowpass |
| highpass | frequencyHz | complementary one-pole highpass |
| allpass | coefficient, mix | first-order all-pass, useful for phasing in parallel |
| peakEq | frequencyHz, gainDb, q | peaking biquad |
| waveshape | drive, mix | bounded rational soft waveshaper, no oversampling yet |
| normalize | peak | peak normalization, max +12 dB boost |
| repeat | passes, decay, fadeMs | full-take repeats, decay per pass |
| stutter | sliceMs, repeats, fadeMs | copies first slice in each group over later slices, same length |
| slice | divisions, index, fadeMs | selects one 1-based equal division |
| shuffle | sliceMs, seed, fadeMs | deterministic full-slice permutation, short remainder kept |
| pingPong | passes, decay, fadeMs | alternating forward/reverse passes |

The original and sample-edit types are first implementations. Advanced pitch/formant, spectral/Paulstretch, feedback routing,
random/automation and streaming nodes remain planned.

## Automatic trim
10 ms RMS analysis windows; adaptive threshold derived from lowest measured
window and a capped fraction of peak, with a configurable absolute minimum.
Default padding 50 ms, fades 3 ms. Keeps internal pauses. Silent/below-threshold
input yields zero samples. Non-voice events stay eligible. This is a lightweight
amplitude heuristic, not a speech detector or full noise reduction; constant
background noise above threshold may be kept. Actual mic recordings will
determine defaults. Result exposes first/last indices, threshold, silence flag.
Defaults are provisional.

## Expanded DSP (0.7)

26 new modules (43 total):
- **Distortion:** hardClip, bitcrusher, rateReduce, wavefolder, rectifier,
  slew, chebyshev, bias. Deliberately aliasing/lo-fi; no oversampling yet.
- **Filters:** bandpass, notch, lowShelf, highShelf, dcBlock. Biquads share
  the peak-EQ coefficient and transposed direct-form-II processing path.
- **Modulation:** tremolo, chorus, vibrato, flanger, phaser. Recurrence oscillator
  shared with ring; fractional modulated delay ring with linear interpolation.
  Flanger has a fixed 50% wet mix. Phaser uses four first-order stages.
- **Space:** comb, diffusion, reverb. Shared bounded delay lines. Reverb is
  a mono lightweight Schroeder-style network (four damped combs, two allpasses)
  with room size, approximate decay and wet mix; it is not a measured room IR.
  These share the existing effect-tail policy, default one second including fade.
- **Dynamics:** gate, compressor, limiter, transient. Compressor gain target
  evaluated at approximately 1 kHz control rate, smoothed per sample. No
  lookahead; the mandatory output peak ceiling remains independent.
- **Utility:** fade; each edge is independently limited to half the take.

Integer bit depth and Chebyshev order use native metadata. Symmetric
bitcrusher quantizes to signed levels (1-bit sign with exact zero retained);
rate reducer is sample-and-hold, not anti-aliased SRC. Even Chebyshev
polynomials are centered to preserve exact silence. Bias and rectifier may
produce DC intentionally; DC Block is available.

### Runtime and workspace
Shared templated transform checks finiteness inline, eliminating the costly
post-node full scan for fused and mathematically finite-preserving operations.
Initial finite checks and cancellation remain. Coefficients and feedback
gains are computed once per node. Delay/reverb use **only** the existing
caller-owned scratch buffer; their exact local scratch demand is preflighted
via workspace_samples(), and per-node metrics report scratchSamples.
Scratch is reused serially; no allocations in process(). In 0.8 the shared
plan_chain() computes exact scratch for the current take, including granular
input copies; varispeed needs no scratch. A 48 kHz, size-2 reverb needs around
60 KiB of node-local scratch, not a second full audio buffer.

SRC retains the same 64-phase/64-tap filter design. It caches the last
cutoff-specific kernel, advances exact rational positions with integer
increments instead of per-sample 64-bit divide, and uses an unclamped
contiguous inner loop away from edges. Cancelled kernel construction leaves only completed phases valid. No fast-math, reduced precision or shortened filter.

Host-only reproducible benchmark: compile tests/benchmark.cpp with -O2 and
-Idsp, compare identical common chain and SRC before/after. One measured
run (median of nine repeated 8-second inputs): 24 kHz chain 4.61 → 3.66 ms,
48 kHz chain 9.81 → 9.09 ms; SRC 24→48 kHz 24.34 → 21.97 ms.
Timing varies by host/load. **No ESP speed or latency guarantee.**
Remaining advanced stages: advanced granular/WSOLA, formant, FFT and
spectral effects, analysis/modulation, additional variations and hardware.

## Automation (0.9)

42 supported continuous parameters across 22 modules use a shared lane
runtime with normalized envelope, LFO, deterministic random and
pre-node envelope follower sources. Static processing retains its
fast path. Modulation is allocation-free with ~1 kHz control evaluation
and parameter interpolation; coefficients update at control ticks.
See [AUTOMATION.md](AUTOMATION.md) for precise support and constraints.

## Granular DSP and storage (0.8)

Four new processors, 47 total:

| ID | Parameters | Behavior |
|---|---|---|
| timeStretch | ratio, grainMs, pitchRatio | independent duration and grain playback rate |
| pitchShift | semitones, grainMs, mix | constant duration pitch shift, wet/dry |
| grainCloud | spreadMs, grainMs, pitchRatio | deterministic randomized grain positions |
| grainFreeze | position, grainMs, durationSeconds | hold a source region for a chosen duration |

A shared 50%-overlap two-grain engine uses complementary linear windows and
linear interpolation. No per-sample trigonometry, allocation, or output
accumulation buffer. Grain size is shortened for very short takes. A fixed
seed makes cloud repeatable. This is intentionally creative/lo-fi OLA: no
transient alignment, bandlimited pitch interpolation, independent formant or
phase-vocoder processing. Edge clamping can repeat end regions.

`plan_chain()` preflights exact intermediate peak, scratch and output sample
counts, including bounded shared tail. The desktop renderer allocates from
actual prepared/trimmed lengths, releases source/scratch when finished, and
transfers the output buffer at identity rate. It does not allocate maximum
scratch for every take. Firmware can use the same plan with a fixed memory
limit; desktop allocation is not the final ESP memory strategy.

Varispeed traverses backwards for expansion and forwards for contraction,
eliminating its full-copy scratch while preserving linear interpolation.
The 64-tap SRC keeps identical coefficients and phase mapping, but computes
only visited phases (e.g. 48→24 kHz uses one and 24→48 kHz uses two). The
cache tracks completed phases individually, including cancellation safety.
This lowers cold setup costs, not the number of MACs per output sample.

## Sample manipulation (0.6)

Repeat/Ping-pong copy the original in place into preflighted extra capacity.
Passes include the original pass (1 = identity). Decay is a multiplicative
gain per later pass. Stutter uses fixed time slices, repeating the first
slice of each group over the remainder; Shuffle swaps equal-length full
slices with seeded Fisher-Yates and keeps a partial final slice in place.
Slice selects an equal division by index; extremely short sources may have
empty divisions. No new scratch allocations are needed. Length-expanding
chains are rejected before mutation when they exceed capacity. Existing tail
preflight includes any subsequent repeat/ping-pong length increase.

Edge fades are non-overlapping linear dips around interior joints, not
overlapping crossfades. Slice fades both edges. Fades are limited to half
each slice and can be disabled. Integer metadata for counts/seed/index is
validated in C++ and the editor; Shuffle is deterministic for the same
source, rate and seed. Reroll changes the seed manually, not on every trigger.
Transient-based slicing, overlap-add crossfades, per-trigger randomization and
tempo sync remain planned.

## Effect tail (0.5.1)
A single 1000 ms window of zeros is appended immediately before the first
enabled tail generator (feedback echo, wet comb/diffusion/reverb), **after** input auto-trim. The echo feeds into
that window, and later nodes process it normally; subsequent reverse, crop or
varispeed may intentionally alter its shape/duration. Multiple echoes share
the window instead of adding a second each. A dry, bypassed, zero-feedback or
empty chain has no added tail. The final 100 ms (or available shorter tail)
is linearly faded to zero. Tail length and fade are independently configurable
via TailConfig and render CLI flags. Reverb uses the same tail scheduling policy.

Only preallocated audio/scratch capacity is used. Preflight validates the
dry-length chain first, then fits the optional tail across all subsequent
nodes; the tail can be shortened or omitted to fit capacity. A chain that
would overflow without a tail still fails. TailResult reports requested,
inserted and faded samples; it is not an estimate of reverb decay time.
No ESP timing measurements yet.

## Execution and safety contract
- process() preflights IDs, parameter bounds, chain length, scratch overlap and
  output lengths before mutating. Explicit count/capacity in samples. Caller
  owns all storage and must provide valid, non-overlapping arrays where required.
- Cancellation checkpoints at module boundaries and within loops; hook optional.
- On cancellation or processing error, do NOT play partially rendered buffer.
  Keep a separate dry PCM take for fallback. No automatic fallback implemented.
- Optional caller-supplied monotonic microsecond clock and per-node callback:
  index, type, input/output lengths, elapsed, measured flag, status.
- Per-node checks detect NaN/Inf; peak_limit and PCM clipping are digital
  protection utilities, not a complete lookahead limiter or acoustic SPL limit.
  Actual firmware must enforce global output safety, and final gain/SPL must
  be measured on the hardware before child use.
- Audio streaming, first-audio measurement and device benchmarks are later
  integration stages; host timing isn't an ESP estimate.

## Testing
```bash
g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -Werror dsp/engine.cpp tests/test.cpp -o host_test
./host_test
```
Tests cover metadata IDs, reversal and crop, preflight rejection, alias rejection,
cancellation, 16-bit round-trip/clipping, six processing rates, silence and
internal pause trim, quiet sound and impulses, echo sample timing, EQ gain,
low/high-pass and all-pass response, rational waveshaping, and anti-alias
suppression in SRC downsampling. Host benchmark measures a six-node chain on
an 8-second input across rates. Separate ASan/UBSan run with leak detection
disabled because LeakSanitizer cannot operate under the host tracing sandbox.

Next: WAV ingest/render CLI for audition and repeatable fixtures, real-device
ESP bring-up, per-component profiling and graph scheduling.

## Spectral (0.10)

51 effect types and 48 continuous modulation targets. Shared FFT/STFT, four spectral processors and frame-rate modulation: see [Spectral processing](SPECTRAL.md).

## Time/pitch (0.11)

53 effect types, 50 modulation targets. WSOLA with independent pitch/length, and phase-vocoder stretch with onset phase reset. See [Time and pitch](TIME_PITCH.md).

## Event slicing (0.12)

57 effect types, 51 modulation targets. Shared event detector, deterministic shuffle, repeat, stutter and reverse with fixed-length declick transitions. See [Event slicing](EVENT_SLICING.md).
