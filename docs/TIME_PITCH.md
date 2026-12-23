# Time and pitch (0.11)

Two alternatives to the existing granular processors, varispeed and
Paulstretch-inspired processor. All nodes preserve the shared engine's
preflight, cancellation, no dynamic allocation during processing and
maximum output length.

## WSOLA time/pitch
- **Ratio** (0.5–4): output duration / input duration, independent of pitch.
- **Semitones** (-12..+12): pitch shift, automatable at the grain hop.
- **Grain length** (20–100 ms): overlap and alignment resolution;
  actual grain length is bounded by the recording length.

A waveform-similarity search aligns adjacent overlap regions (50% overlap).
The candidate window is bounded to +/-12 ms or half a hop, whichever is
smaller, around the ideal source time, with coarse normalized correlation and
local refinement. Score uses samples decimated to approximately 4 kHz.
A small distance penalty reduces unnecessary jumps. Relative source indices,
interpolation fractions and reference samples are calculated once per frame;
the inner search reuses these. Only one input copy plus three short
correlation arrays are needed; no extra full output or intermediate stretch.
Pitch uses interpolated grain reads; for upward pitch, a 25-tap
windowed-sinc prefilter uses the highest pitch requested by the node, including
automation endpoints. It reduces aliasing but is not a high-order
bandlimited pitch resampler. A follower sees that prefiltered input when active.
The exact neutral combination bypasses. The method is transient-friendly,
but repeated or smeared transients, rough modulated pitch and artifacts on
polyphonic/unvoiced material are possible. This is not a transparent
commercial pitch shifter.

## Phase vocoder
- **Ratio** (0.5–4): pitch-preserving stretch/compression.
- **Window** (20–350 ms): snapped FFT size, 256..8192 samples.
- **Transient reset** (0–1): amount of sensitivity to positive spectral flux.
  Zero disables onset resets; higher values reset phases sooner. Automatable.

Uses the same FFT, window and scratch machinery as the other spectral nodes,
with 75% overlap. Unwrapped phase differences estimate instantaneous frequency
from the actual analysis-step length; synthesis advances phase by the output
hop. Phase synthesis uses the existing FFT rotation table. Magnitudes and
phase state persist only across frames, no per-frame heap allocations.
The neutral ratio bypasses exactly. Onset phase reset is a simple heuristic;
there is no peak phase locking or separate transient segmentation. Use WSOLA
for more rhythmic material, or the phase vocoder for sustained tones and
creative spectral coloration. Phase vocoder pitch can be changed separately
using WSOLA; the phase vocoder itself currently changes time only.

## Modulation, memory and model
Two new targets: WSOLA semitones, phase vocoder transient reset. The ratio and
window/grain duration are static within one render. Frame controls use
normalized output time; their effective cadence is the actual hop rate.
Renderer reports WSOLA alignment comparisons, frames and FIR tap multiplies,
and the existing FFT counts. ESP model v5 uses those measured operation counts
with hypothetical cycle coefficients; it is not an ESP timing measurement.
WSOLA needs the input copy and three arrays of at most 200 floats each at
supported sample rates; phase vocoder needs the input plus FFT state and
three bin arrays. Native tests verify duration and fundamental frequency
independently, modulated pitch plateaus, preflight, neutral bypass and short
clips. See [PRESET_TIME_PITCH.json](PRESET_TIME_PITCH.json).
