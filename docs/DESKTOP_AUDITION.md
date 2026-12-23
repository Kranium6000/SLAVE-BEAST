# Desktop Audition v0.3

The native offline renderer reuses the C++ DSP core. Import a WAV, convert to
the selected processing rate, optionally trim, run a serial effect chain,
convert to output rate, apply the digital peak ceiling and export a PCM16
mono WAV. Import/export, SRC, trim, DSP, per-module and total host time
are reported as JSON. No ESP, internet, Python or GUI required for the native
renderer. Python is optional for loading an example bank and running tests.

## Build on Windows

From a Visual Studio Developer Command Prompt (C++ toolchain installed):
```bat
cl /std:c++17 /EHsc /O2 dsp\engine.cpp desktop\wav.cpp desktop\render.cpp /Fe:slave-beast-render.exe
slave-beast-render.exe --help
```

With CMake and a suitable C++17 compiler:
```
cmake -S . -B build
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

With GNU C++ on Linux:
```bash
g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -Werror dsp/engine.cpp desktop/wav.cpp desktop/render.cpp -o slave-beast-render
python3 tests/test_render.py ./slave-beast-render
```
GNU build and tests verified. Windows and CMake paths provided but not executed
in this environment. No Windows binary bundled yet.

## Render a take
```bat
slave-beast-render.exe voice.wav alien.wav --rate 24000 --fx rate:ratio=0.65 --fx ring:frequencyHz=65,mix=0.35 --fx waveshape:drive=3,mix=0.4 --fx echo:delayMs=180,feedback=0.35 --metrics alien.json
```
The order of repeated --fx options determines processing order; omitted
parameters use registry defaults. Prefix a module with ! to bypass it;
quote the argument if your shell treats ! specially. View all available IDs,
parameter bounds and units using:
```bat
slave-beast-render.exe --list-json
```

- Default: processing 24 kHz, output 48 kHz, automatic trim, digital ceiling
  0.3, max input 8 sec, max output 16 sec.
- Processing/output rates: 8/12/16/24/32/48 kHz.
- Import: mono/stereo, PCM8/16/24/32 or float32, RIFF WAVE including PCM/float
  extensible subtype. 8–192 kHz (also 44.1/88.2 etc.). Stereo averaged to mono.
  Higher-than-48-kHz sources go through a 48 kHz intermediate stage; then
  resampled as needed. PCM16 mono exported.
- CPU timings are host-only and cannot establish the one-second ESP budget.
- Maximum import duration 60 seconds subject to the 2.88 million sample hard
  bound; defaults match proposed ESP limits. Oversized input/render fails
  rather than silently truncating. Empty/silent capture yields zero-frame WAV.
- --no-trim, --trim-threshold R, --max-input S, --max-output S, --output-rate N,
  --ceiling R, --overwrite supported. Never replaces the original input.
  Default: does not overwrite existing output. Rendered WAV remains if later
  writing the requested metrics file fails.
- Output digital ceiling is not an acoustic SPL safeguard. Firmware and physical
  gain/volume remain pending; avoid high playback volume when auditioning.
- No realtime playback, direct audio device capture, GUI or firmware upload yet.
  Listen to the result in REAPER or any WAV player.

## Render bank preset
```bat
python tools\render_preset.py voice.wav monster.wav --renderer .\slave-beast-render.exe --preset docs\PRESET_EXAMPLE.json --button 1 --metrics monster.json
```
The adapter reads the version-1 JSON bank, uses the selected button's rate and
chain, and invokes the native executable. No shell execution or third-party
Python dependency. The native engine remains the authority for parameter bounds.

## Host API for future Windows GUI
- --list-json prints stable module descriptors.
- Render writes a JSON report to stdout; --metrics writes the same report to disk.
- JSON fields: source rate/channels/frames, processing rate, trim index range,
  prepared/trimmed/rendered/output sample counts, peak before/after limiting,
  stage timings and per-module timings. All samples count mono frames.
  Trim indices refer to the prepared processing-rate buffer.
- Bypassed nodes are omitted from measured node timings. There is no device
  benchmark or first-audio measurement.
- MVP UI can call this command and parse JSON; later replace process launches
  with native library bindings and realtime audio preview. The engine is still
  full-buffer for now.

## Tests
tests/test_render.py creates synthetic audio in a temporary directory.
Verified 8/16/24/32 PCM, float32, extensible, 44.1/96/192 kHz imports, stereo
downmix, empty/silent, internal silence preservation, sample counts, ceiling,
module metadata, presets, output guard, malformed WAV and NaN rejection,
unknown parameters and output duration bounds.

## Editor preview mode (0.5)

Add `--dry PRE_FX.wav` to a normal renderer call to also write a peak-limited
WAV of the prepared input, after SRC and optional trim, before effects. The
metrics include `drySamples`, `inputEnvelope` (original downmixed input),
`outputEnvelope` (post-limit wet audio), and `previewMs`. Each envelope is
a list of at most 640 min/max pairs. Input, wet, dry and metrics paths must
be distinct; overwrite protection also applies to the dry WAV. Preview
work is excluded from DSP timing but included in total host render time.
The `--list-json` catalog advertises `preview: true` so incompatible renderers
can be rejected at editor startup. Dry and wet are peak-limited independently;
these files are not loudness-matched.

## Effect tail (0.5.1)

Active feedback echoes now extend the prepared take with a single shared
1000 ms decay window, including a 100 ms fade at the end of the rendered
buffer. The first active echo adds the window; downstream sample operations
can intentionally change its length or position. The engine may shorten it
to fit actual buffer capacities. Dry previews remain the original prepared
take (without the tail).

Set `--tail-ms N` (0 disables) and `--tail-fade-ms N` for direct CLI audition.
Metrics report `tailRequestedSamples`, `tailSamples` and `tailFadeSamples` at
processing rate. Catalog capability `effectTail: true` distinguishes the new
renderer.

## Sample editing (0.6)

Examples (append to renderer options):

```
--fx repeat:passes=3,decay=0.8,fadeMs=3
--fx stutter:sliceMs=90,repeats=3,fadeMs=3
--fx slice:divisions=4,index=2,fadeMs=3
--fx shuffle:sliceMs=120,seed=42,fadeMs=3
--fx pingPong:passes=2,decay=0.8,fadeMs=3
```

Integer parameters advertise `integer: true` in the native metadata.
`sampleEdit: true` indicates renderer compatibility with editor 0.6. Open
`docs/PRESET_SAMPLE_EDIT.json` for experimental chains. Repeat/Ping-pong
output length is bounded by the existing max-output setting.

## Expanded DSP (0.7)

The live catalog contains 43 effects. `expandedDsp: true` identifies this
renderer. Reverb, comb and diffusion use the shared tail window. Metrics now
include per-node `scratchSamples` of reusable float scratch, not total RAM,
plus `audioCapacitySamples` and `scratchCapacitySamples` allocated by the
renderer. Dry-only chains without varispeed/delay workspaces allocate no scratch.
See `docs/PRESET_EXPANDED_DSP.json` and `docs/DSP_CORE.md`.
