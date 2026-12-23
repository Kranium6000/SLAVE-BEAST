# Spectral processing (0.10)

Four effects share a centered STFT: radix-2 FFT and inverse FFT, square-root Hann
analysis/synthesis windows, 50% hop, zero-padded boundaries and overlap-add.
Window length is snapped to the nearest supported power of two (256–8192).
Twiddles and windows are built once per node; all frame work uses reused scratch
storage, preflighted before rendering. No per-frame allocations. Static freeze
does not copy the full input or repeat its forward FFT. Other modes preserve
their input in the shared scratch when needed.

| Node | Controls | Approach |
|---|---|---|
| paulStretch | ratio (1–64), windowMs, smear | Random-phase magnitude resynthesis with optional neighboring-bin smoothing; Paulstretch-inspired, not an exact implementation |
| spectralFreeze | position, windowMs, durationSeconds | Resynthesize magnitudes at a chosen point; animate position to scan the recording |
| spectralSmear | decayMs, windowMs, mix | Decaying per-bin peak memory with current phase; one-second shared tail and fade |
| formantShift | semitones, windowMs, mix | Approximate spectral-envelope warp with bounded gain while retaining bin positions; not LPC or a transparent independent voice/formant separator |

Stretch and freeze have short boundary fades. All length changes respect the
existing maximum output limit. The current algorithm is mono. Spectral effect
window, stretch ratio and freeze duration remain static within a render to
keep buffer sizes and frame layout predictable.

## Modulation

Smear, freeze position, spectral decay/mix and formant shift/mix use the existing
automation lanes. Spectral nodes evaluate at the synthesis frame rate
(2 * sample rate / FFT length), not the ~1 kHz rate of the time-domain nodes.
For example at 24 kHz with 4096 samples, the frame rate is ~11.7 Hz; fast LFOs
can alias and are not sample-accurate. Time is normalized over the node output.
The follower maps monotonically to the source with frame-rate smoothing.
The editor shows actual FFT size, window duration and frame rate.

## Cost and verification

Metrics report the actual forward and inverse transformation counts, FFT size
and shared scratch requirement. The ESP model charges butterfly and frame costs
from those counts using hypothetical cycle coefficients. It is not a hardware
benchmark; actual PSRAM accesses, FFT performance and battery consumption need
measurement. Lower sample rates reduce typical frame processing cost.

Use [PRESET_SPECTRAL.json](PRESET_SPECTRAL.json) for the six-button example bank.
Host tests cover FFT vs direct DFT, round-trip, neutral STFT reconstruction,
spectral parameter/modulation extremes, output limits, static freeze reuse,
and an approximate harmonic-envelope shift.
