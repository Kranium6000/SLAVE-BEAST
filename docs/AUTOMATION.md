# Automation (0.9)

The 0.9 editor can automate 42 continuous parameters across 22 of the 47
implemented DSP nodes. Press **Mod…** beside an eligible parameter, choose a
source and the absolute From/To range, then Apply. The static control is
disabled while automation is assigned; Remove modulation restores its
previous static value. The dialog edits a local copy, so Cancel changes
nothing. Apply is one undoable edit; normal auto-render, preset saving and
duplication apply.

## Sources

- **Envelope:** 2–16 draggable normalized time/value points, linear,
  smoothstep or squared (named Exponential in UI) segment interpolation.
  Click empty space to add; drag to edit; right-click an interior point to
  remove. Endpoint times are fixed to 0 and 1. Time is relative to the
  current node's input, including a shared tail already appended before
  that node, not necessarily the original recording. A single-sample
  input uses envelope time zero.
- **Sine, triangle, saw, square LFO:** 0.01–40 Hz; starts at source zero
  each render. Rate is in real seconds, independent of clip length.
  Saw and square update in discrete control ticks, not oversampled
  audio-rate modulation.
- **Random hold / smooth:** deterministic seeded values, rate in changes
  per second. Smooth interpolates between adjacent hash-derived values.
- **Envelope follower:** pre-node input absolute amplitude with independent
  attack, release and sensitivity. Input magnitude is clamped at 1 before
  detection. Each lane has its own detector settings; no cross-node routing.

Every source produces a normalized value mapped to the native parameter's
absolute From/To, including descending ranges. This replaces the static
parameter while enabled; it is not an additive offset. Sources restart
on each render. Up to three independent lanes per node, one per supported
parameter. No lane memory allocated by the DSP engine; the caller owns
only active lanes and their point arrays.

## Implemented targets

All continuous parameters in Gain, Bias, Ring, Tremolo, Echo, Lowpass,
Highpass, DC Block, Allpass, Peak EQ, Bandpass, Notch, Low Shelf, High Shelf,
Waveshaper, Hard Clip, Rate Reducer, Wavefolder, Rectifier, Slew, Phaser
and Bitcrusher (drive and mix, not integer bit depth).

Metadata exposes a `modulatable` flag rather than allowing automation
that does not actually affect the algorithm. Length-changing nodes,
granular scheduling, delay-line allocation parameters, reverb, dynamics
and integer controls are not automated in 0.9. Those require additional
state-aware implementations and preflight; don't silently ignore them.

## Runtime

The existing static DSP path is preserved. Active lanes use approximately
1 kHz control ticks with linear interpolation of continuous parameter values
between ticks. Envelope follower measures every sample, then ramps its
control value (one control-tick latency). Discontinuous sources intentionally
hold until the next control tick. Ring/tremolo/phaser preserve oscillator
phase; their carrier frequency is updated at control ticks. Filter
coefficients (one-pole and biquad) update at ticks without resetting state.
Echo delay is a moving integer tap and can click at transitions; no
crossfaded/fractional tap in this version. Some rapidly modulated filters
can produce transients. Final output peak limit remains independent.

The static and modulated paths share the existing DSP primitives and
waveshaping helpers. No heap allocation, full per-sample control buffer
or sample-rate trig calls for the modulation sources. The performance
scenario model now includes extra assumed cycles per lane/sample and per
control tick plus lane storage. It is not device-calibrated. The 1 s
latency goal is advisory.

## Preset schema

Existing schema-1 banks still load in 0.9. Save a lane under the node's
optional modulation mapping, keyed by parameter ID:

```json
{
  "type": "ring",
  "frequencyHz": 75,
  "mix": 0.8,
  "modulation": {
    "frequencyHz": {
      "source": "envelope",
      "from": 40,
      "to": 1700,
      "curve": "exponential",
      "points": [[0, 0], [0.2, 0.1], [1, 1]]
    }
  }
}
```

Source IDs: envelope, sine, triangle, saw, square, randomHold, randomSmooth,
follower. Optional defaults: frequencyHz=1, seed=1, attackMs=10,
releaseMs=100, sensitivity=1, curve=linear. Points only for envelope.
Seed is an integer 1–65535. From/To use native units and Nyquist bounds.
The editor clips both endpoints when reducing processing rate (undoable).
Older editors reject automation-bearing banks rather than drop lanes.

CLI attaches each lane to the last --fx:
```sh
slave-beast-render in.wav out.wav --fx ring:frequencyHz=75,mix=0.8 --mod "frequencyHz,envelope,40,1700,1,1,10,100,1,exponential,0=0;0.2=0.1;1=1"
```
The 11 fields are parameter, source, from, to, frequencyHz, seed, attackMs,
releaseMs, sensitivity, curve, points. Non-envelope points field is empty.
For long command lines the editor writes a temporary --mod-file sidecar
(lines: zero-based-node-index|modulation-spec) owned by the render directory.
It is passed after all --fx arguments. Native metadata/validation is the
final authority. Device firmware remains a bring-up probe.

## Spectral extension (0.10)

48 total modulation targets. The six new spectral targets evaluate per STFT synthesis frame, rather than at time-domain control ticks. See [SPECTRAL.md](SPECTRAL.md).

## Time/pitch extension (0.11)

50 targets in total. WSOLA semitones and phase-vocoder transient reset are evaluated once per synthesis frame, using normalized output time. Duration ratio remains static.

## Event extension (0.12)

51 targets total. Event Reverse mix evaluates once per detected slice, before in-place editing; a follower sees the original node input. Other event controls are static within the render.
