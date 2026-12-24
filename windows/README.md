# SLAVE BEAST — Chain Editor 0.12.7

Offline Windows editor. No ESP required.

## Install on Windows x64

Download the latest `SLAVE-BEAST-<version>-Setup-x64.exe` from
[GitHub Releases](https://github.com/Kranium6000/SLAVE-BEAST/releases).
The installer includes Python/Tk, PortAudio and the native renderer; no
developer tools are required. The initial release is unsigned, so Windows
SmartScreen may flag an unknown publisher.

The app checks for a newer stable release at startup in the background,
without sending audio or presets. Click Update to download, then approve
installation. Installer size and SHA-256 are verified against GitHub release
metadata. Offline operation does not require the update check to succeed.
Settings, saved banks and downloads live under `%LOCALAPPDATA%\SLAVE BEAST`;
the last saved bank is reopened on start when still available. Temporary
recordings/previews are not persisted; export WAV before upgrading if needed.
A source launch opens the release page instead of replacing its source files.
The updater needs a public release; private GitHub access is not embedded.

## Build from source

Install Python 3.10+ (including Tcl/Tk). Audio import uses SoundFile and NumPy; microphone recording uses the
PortAudio-backed Python package sounddevice:

```bat
py -3 -m pip install -r windows\requirements.txt
```

The installer includes these dependencies; the native CLI can render WAV without Python audio packages. Build or **rebuild** the
native renderer (version 0.12 required) in a Visual Studio Developer Command Prompt:

```bat
cl /std:c++17 /EHsc /O2 dsp\engine.cpp desktop\wav.cpp desktop\render.cpp /Fe:slave-beast-render.exe
windows\launch_editor.cmd
```

Alternatively use CMake and build Release; the launcher looks for the renderer
in the repo root, build/Release, build, windows, or PATH. If not found, select the
compiled executable. An old renderer is rejected with a rebuild message.

## Modulation (0.9)

Open `docs/PRESET_MODULATION.json` for six presets. **Mod…** beside an
eligible parameter opens the envelope / LFO / random / envelope follower
editor. Click to add envelope points, drag to move, right-click to remove.
Apply saves the lane as part of the node and triggers normal auto-render;
Remove modulation restores the static setting. From/To are absolute
native-unit endpoints and may be inverted. See [automation details](../docs/AUTOMATION.md).

## Granular DSP (0.8)

Open `docs/PRESET_GRANULAR.json` for six presets. The four new nodes
share a lightweight two-grain overlap engine: Granular Stretch, Granular
Pitch, Grain Cloud and Grain Freeze. All parameters are available from the
native descriptor catalog. Creative, intentionally grainy sound rather than
transparent pitch/formant correction. The 1 s target is advisory, never a
chain validation limit.

## Expanded DSP (0.7)

Open `docs/PRESET_EXPANDED_DSP.json` for six additional presets. The catalog
now includes distortion, filter, modulation, delay/reverb and dynamics nodes.
The DSP budget also reports peak node-local scratch demand (not total allocated
RAM). Actual device workload remains unmeasured.

## Sample editing (0.6)

Open `docs/PRESET_SAMPLE_EDIT.json` for six additional presets, leaving the
original bank untouched. Repeat and Ping-pong extend duration; Stutter and
Shuffle preserve it; Slice selects one equal division from the take. Edge
fades are adjustable. Integer controls snap to whole values. Shuffle's seed
is saved with the preset; Reroll changes it explicitly and supports Undo.

## Workflow

1. **Record** opens the default microphone and captures mono PCM16, preferably
   at 48 kHz. Click **Finish recording** or wait for the bank's input duration
   limit (8 seconds by default). **Mic…** selects an input device. Alternatively
   choose **Import audio**. WAV/BWF, AIFF, FLAC, MP3, Ogg Vorbis/Opus, CAF
   and AU are supported. The first bank-duration segment is offered for longer
   files; cancelling retains the previous take. Import decodes locally to a
   float32 WAV without resampling or normalizing. Mono/stereo are preserved
   before the renderer's mono mix; multichannel files are averaged. The
   imported sample rate must be 8–192 kHz. M4A/AAC and WMA are not supported
   by the bundled decoder. Export remains WAV. Recording does not monitor the microphone through the speaker.
2. Select a button preset. Add effects, drag rows to reorder, or use the move,
   duplicate, bypass and delete controls. Lowering the processing rate clamps
   incompatible frequency parameters to their valid bounds, undoable.
3. Edit sliders or enter precise numbers (Enter or leave field to commit).
   Frequency/delay sliders use logarithmic scaling where their ranges permit.
   Individual Reset and bank Undo/Redo (Ctrl+Z/Ctrl+Y) are available.
4. Auto-render (default on) debounces edits for 240 ms, cancels outdated jobs
   and caches the current result. The same source is used across all six
   presets. Optional Replay after render automatically plays the new wet sound;
   off by default. **Pre-FX** and **Wet** audition the same prepared take with
   or without the effect chain; Space toggles the last audition mode (Wet by default) regardless of main-editor widget focus; when a background render is running it queues playback, and a second Space cancels queued playback. Modal dialogs retain their own text/navigation keys. Compare source/wet min/max waveforms on a shared time
   axis at fixed full scale. Shaded regions indicate auto-trim cuts.
5. Export WAV saves the last successful wet audition. Save/Save As and Open
   manage schema-1 bank JSON. Recordings/previews are temporary and removed
   on normal exit; export any wet take you want to keep. No automatic external
   audio uploads.

Feedback echo now keeps a shared one-second tail, with a linear fade over the
last 100 ms. Bypassed or zero-feedback echoes and dry-only chains do not add
silence. The waveform and timing reflect the actual rendered duration. If a
long chain runs out of output space, the optional tail is shortened.

The dry signal is after input SRC and automatic trim but before the effect chain;
the input waveform is the original downmixed source (before trim). Dry and
wet previews are independently peak-limited to the renderer ceiling, not
loudness-matched. The digital ceiling alone is not a calibrated SPL limit.

PC DSP time and full render time (including dry-preview/waveform generation)
are separate from the ESP target. Device measurements are not yet available.
Auto-trim is an audition option, not a persisted firmware setting yet.

Python/Tkinter is the prototype frontend; sounddevice is needed only for
recording. Windows audition uses winsound. Non-Windows users can render/export
but in-app playback is not supported. Device transfer remains pending. The installer and update workflow are
covered by Windows CI, with real device and interactive audio tests still pending. Model, preview integration and capture-buffer tests have been run on
Linux; interactive UI, real microphone and Windows playback are not yet verified.

## Spectral (0.10)

The shared catalog adds four spectral nodes and six modulation targets. The inspector displays the actual FFT window and frame rate; timing includes FFT passes. Load the spectral preset bank for examples. See [Spectral processing](../docs/SPECTRAL.md).

## Time/pitch (0.11)

WSOLA Time/Pitch and Phase Vocoder are available in the effect catalog. The inspector reports grain/FFT cadence and the timing panel includes correlation comparisons. See [Time and pitch](../docs/TIME_PITCH.md).

## Event slicing (0.12)

Four event-based editing nodes are available under Sample. The timing panel reports slice count. Dashed amber input markers show actual detected boundaries when an event node is the first active effect. Later maps refer to their own node input. See [Event slicing](../docs/EVENT_SLICING.md).

## Editor 0.12.3

- Right-click an effect or empty chain region (or use **+ Add**) to browse
  categorized effects. A row inserts after itself; empty space appends.
  Right-click also exposes bypass, duplicate, move and delete. Click the
  left dot to toggle bypass; drag between rows to reorder.
- Inspector scrolls independently; parameter sliders have compact direct
  controls. The default guided range uses the current take's pre-trim
  duration (or the bank recording limit before importing) and the peak
  intermediate dry output length of the chain. Practical limits also
  reduce extreme Paulstretch and spectral freeze ranges and avoid inert
  FFT/window or rate reduction values. This is not a hardware guarantee.
  **Full range** restores the descriptor bounds; manually typing an exact
  valid number works in either mode and does not silently clamp a saved bank.
- DSP budget shows the existing uncalibrated middle ESP scenario projected
  from the actual render counters, against the bank target, and host-style
  buffer accounting. The estimate is not a measured ESP benchmark.


## Editor 0.12.4 — interface refinement

- Neutral dark surfaces, consistent compact controls and more inspector space.
- The budget stays beneath the chain, with exact estimate / target, percentage
  and plain-language status; no meaning depends on color. The bar eases into
  place and respects Windows' animation accessibility setting.
- Details separates modeled effect processing, conversion/copy, and PCM/trim
  preparation, plus PC timing and modeled buffers. These are **not measured
  ESP timings**. The cost model is unchanged.
- Auto-trim and the transport remain accessible at the minimum window size.
- Playing dry or wet changes both the active control and its play/stop glyph.

## Editor 0.12.5

- Every effect has a **Mix** control (0–100%): the whole node's dry input
  and processed output blend linearly. With length changes, the two branches
  start together and the shorter branch is zero-padded. 0% skips processing
  and tails; 100% preserves the original processing and length without a dry
  copy. Partial mixes reserve one reusable dry snapshot in DSP scratch.
- Existing algorithm-specific mix settings are preserved as **Internal mix**.
  Existing banks load with node Mix at 100%; the limiter's new makeup gain
  defaults to 0 dB. Makeup is after reduction, before subsequent effects
  and the final output ceiling.
- **Level targets…** per preset: optional input RMS after trimming, and output
  RMS after rendering/resampling. Targets -40 to -10 dBFS, default when
  enabled -24 dBFS. Fixed -60 dBFS block gate, +18 dB max boost, peak
  ceiling; target may be unattainable on transient or extremely quiet audio.
  Not LUFS and not a calibrated SPL measurement. Off by default for existing
  banks to preserve sound. Pre-FX audition includes input conditioning.

## Editor 0.12.6 — native performance pass

- SRC keeps the same 64-tap windowed-sinc coefficients, phase mapping and boundary
  policy. Short rational phase schedules avoid hot-loop division; symmetric
  zero and half-sample phases fold into 33/32 multiplications when coefficients
  match, with a generic fallback. Independent accumulators change floating-point
  summation order; reference comparisons cover all native rates and 44.1 kHz.
- PCM16 uses bounded integer conversion with the same half-away rounding;
  exhaustive threshold-neighbor tests compare to the former lround path.
- FFT skips unity twiddle multiplies and fuses inverse scaling into its final
  stage. WSOLA's prefilter uses an interior fast path.
- Static Mix is folded into 19 eligible algorithms instead of allocating dry
  scratch; automated and other effects retain the general parallel path.
  An 8 s, 24 kHz node avoids 768,000 bytes of dry scratch when eligible.
- ESP budget now models folded MACs and pair additions separately; still
  hypothetical, not measured on hardware.

Host-only comparison (8 seconds, same GNU C++17 -O3 benchmark; individual
medians, not an ESP timing claim):

| Test | 0.12.5 | 0.12.6 |
|---|---:|---:|
| 48→24 kHz SRC | 7.51 ms | 3.25 ms |
| 24→48 kHz SRC | 14.88 ms | 6.60 ms |
| PCM16 conversion | 1.68 ms | 0.37 ms |
| 100 FFT 8192 round trips | 26.26 ms | 23.08 ms |
| 24 kHz echo | 0.39 ms | 0.42 ms |

Reproduce with:
```
g++ -std=c++17 -O3 -I dsp dsp/engine.cpp tests/benchmark_optimization.cpp -o opt-bench
./opt-bench
```

## Editor 0.12.7 — channel vocoder

Voice / Vocoder → Vocoder is a 4–24 band logarithmic filterbank, not the existing FFT phase vocoder. The carrier is saw (0), square (1), pulse (2), or noise (3); optional detune adds a second oscillator. Attack, release, carrier frequency, detune, bandwidth, formant shift, unvoiced noise, freeze and reversed band mapping support automation. Freeze holds the captured envelope after the initial 60 ms. Unvoiced noise follows the current input independently. Mix is fused into the sample loop. No clip-sized scratch or per-frame FFT; fixed stack filter state. The ESP budget scales with band count and automation; it remains uncalibrated. External carrier input is not implemented (mono engine).
