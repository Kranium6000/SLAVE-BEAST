# SLAVE BEAST

<img src="assets/logo.png" width="360" alt="SLAVE BEAST logo">

**Chain Editor 0.12.2** — development snapshot, 2026-12-23.

## Objective
A standalone toy: press and hold any of six physical buttons, record mono audio,
release, process using that button's preset, then play. A new press interrupts
playback and starts a fresh recording. No screen, network or computer required
in normal operation. Windows editor is for adult configuration.

Already selected: ESP32-S3 (intended N16R8), INMP441 digital microphone,
MAX98357A mono amplifier, enclosed 8-ohm speaker, momentary buttons, 4xAA with
regulated 5V supply. Exact received components, GPIO assignments, and power
design must be verified before wiring. Battery regulator not yet ordered.

## Project layout
- dsp: allocation-free, rate-aware C++ DSP core with 57 effect descriptors and 51 automatable parameters,
  automatic trim, bounded one-second effect tails with final fade, band-limited sample-rate conversion, PCM16 conversion,
  cancellation and per-node timing hooks. See [DSP Core 0.12](docs/DSP_CORE.md).
- desktop: native command-line WAV audition renderer, including JSON module catalog and host timing. See [Desktop Audition](docs/DESKTOP_AUDITION.md).
- tools: preset bank adapter for the native renderer.
- tests: host DSP and WAV/CLI integration tests; this is *not* an ESP benchmark.
- firmware: ESP-IDF bootstrap probe, deliberately no GPIO or audio outputs.
  ESP-IDF target build and hardware tests are pending.
- docs: Windows UI plan, firmware roadmap, serial protocol draft, example presets, detailed DSP roadmap.
- windows: offline graphical chain editor with six presets, shared DSP catalog,
  microphone/multi-format import workflow, dry/wet audition and waveforms, debounced sliders,
  chain reordering, undo/redo and JSON bank save/load. See [Editor](windows/README.md).

## Current design decisions

Compact PCM storage, float32 DSP, selectable internal sample rate (24 kHz default target), automatic silence trimming, and a soft 1 s release-to-playback target (longer renders allowed with responsive feedback). No ESP-side benchmarks yet.

## Desktop audition

Build with a C++17 compiler (or CMake): see [Desktop Audition](docs/DESKTOP_AUDITION.md). Render a WAV using the same DSP core as the intended ESP firmware. No device needed. Native Windows compilation and physical audio are still unverified.

## Graphical chain editor

Build the renderer, then run `windows/launch_editor.cmd` with Python 3.10+
(including Tkinter). Audio import and microphone dependencies: `py -3 -m pip install -r windows/requirements.txt`. Rebuild the native renderer for 0.12. See [Editor setup](windows/README.md). Try the [sample-edit presets](docs/PRESET_SAMPLE_EDIT.json) or [expanded DSP presets](docs/PRESET_EXPANDED_DSP.json) or [granular presets](docs/PRESET_GRANULAR.json) or [automation presets](docs/PRESET_MODULATION.json) or [spectral presets](docs/PRESET_SPECTRAL.json) or [time/pitch presets](docs/PRESET_TIME_PITCH.json) or [event-slicing presets](docs/PRESET_EVENTS.json) as separate banks. The editor is an
offline prototype; native Windows GUI and playback are not yet tested.

## Windows installer and updates

See [GitHub Releases](https://github.com/Kranium6000/SLAVE-BEAST/releases)
for the self-contained Windows x64 installer. The app checks for updates at
startup, verifies the downloaded installer, and asks before closing to
install. User banks/settings are separate from program files.
For release builds, bump `windows/version.py` and push to main; Windows CI
runs tests, packages the renderer/editor and publishes a new version.
Published versions are not overwritten. See [packaging details](packaging/README.md).

## Windows development setup
1. Install ESP-IDF for Windows from the official Espressif installation path,
   selecting the ESP32-S3 target. Prefer a pinned ESP-IDF 5.5.x release, confirm
   compatibility against the actual installed toolchain.
2. Install Git, Visual Studio 2022 Build Tools (C++ workload), and Python 3.10+ with Tkinter
   for the prototype editor. Use a known USB data cable.
3. In an ESP-IDF terminal, from firmware:
   ```
   idf.py set-target esp32s3
   idf.py menuconfig
   idf.py build
   ```
   Confirm the actual module memory and flash settings in menuconfig first. For
   N16R8, verify 16MB flash and Octal PSRAM; never guess based on a listing.
4. Only after selecting the verified COM port, with the bare board powered
   by USB and no external battery power, flash:
   ```
   idf.py -p COMx flash monitor
   ```
   Replace COMx with the enumerated port. The probe should report free PSRAM
   and PASS. This source has not yet been compiled against ESP-IDF or flashed.
5. Next milestone: verify one microphone channel and one button before enabling
   amplifier playback. No final pin numbers are assigned yet.

Official SDK references:
- https://docs.espressif.com/projects/esp-idf/en/v5.5.6/esp32s3/api-reference/peripherals/i2s.html
- https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/usb-serial-jtag-console.html

## Host DSP test
Linux/macOS (compiler capable of C++17):
```
g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic dsp/engine.cpp tests/test.cpp -o test
./test
```
Windows (Developer Command Prompt with MSVC):
```
cl /std:c++17 /EHsc /O2 dsp\engine.cpp tests\test.cpp /Fe:host_test.exe
host_test.exe
```
The GNU compiler build and host tests passed in the preparation workspace, including address/undefined-behavior sanitizers with leak detection disabled due to the execution environment.
The Windows command is proposed; it was not run here. Timing depends on CPU
and cannot be extrapolated to ESP32-S3.
