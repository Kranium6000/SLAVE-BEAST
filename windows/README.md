# SLAVE BEAST — Chain Editor 0.4

Offline Windows editor prototype. No ESP required.

## Run

Install Python 3.10+ (including Tcl/Tk) and build the native renderer with a C++17
compiler. From the repository root in a Developer Command Prompt (MSVC):

```bat
cl /std:c++17 /EHsc /O2 dsp\engine.cpp desktop\wav.cpp desktop\render.cpp /Fe:slave-beast-render.exe
windows\launch_editor.cmd
```

Alternatively use CMake and build Release; the launcher finds the renderer in
the repository root, build/Release, build, windows, or PATH. If not found, select
the compiled executable in the dialog.

## Workflow

1. Select one of six buttons; rename it or select processing sample rate.
2. Add effects from the native catalog. Select a node, enter parameter values
   and click Apply parameters (or Enter). Unapplied field edits are discarded
   on selection changes. Move, duplicate, bypass, or delete nodes.
3. Import a voice WAV, optionally auto-trim, then Audition. Windows playback
   uses winsound; Stop cancels a render or stops playback. A new audition
   replaces the previous one. Export WAV saves the last successful audition.
4. Save As writes a schema-1 bank JSON; Open loads a supported bank. The example
   bank is not overwritten unless explicitly selected as a save destination.

The audition uses the native shared C++ renderer, not a second DSP implementation.
Parameters and ranges come from its metadata; frequency bounds follow rate.
The host render and per-node timings are shown separately from the ESP
latency target. The input/output limits and digital peak ceiling are enforced by
the renderer. PC numbers are **not** predictions of device performance.
Auto-trim is an audition option, not a persisted firmware setting yet.

Python/Tkinter is a dependency-light prototype UI; no installer, device transfer,
microphone capture, or native Windows execution test yet. Non-Windows users can
render and export but in-app playback is not supported. Headless editor-model
tests run with the renderer; interactive UI/audio remain to be tested on Windows.
