# Windows editor — scope and backlog
## Design target
Native Windows application, deliberately small. A dark, utilitarian interface
with six physical buttons represented in a vertical list, an ordered signal
chain, parameter inspector, audition controls and device status. The prototype uses Python/Tkinter with the native C++ renderer as a
subprocess. A packaged Windows front end can be revisited after testing. First version serial chains
only; parallel routing can follow.

```
  Connected: Soundbox     FW 0.x            Read | Write
  BUTTONS         EFFECT CHAIN             PARAMETERS
  1 Original      [Input]                  Selected effect
  2 Monster      [Rate 0.65x]             Ratio       0.65
  3 Robot        [Echo 160ms]             Delay       160 ms
  4 Mouse        [Output limiter]          Feedback    18%
  5 Ghost        [+ Add effect]
  6 Echo
  [Record / import]  [Audition]  [Stop]
  DSP budget: estimate --  | device actual -- | 1000 ms target
```

## Implemented offline in 0.5
- Six-button bank, name and rate, ordered effects, numeric parameters, add/copy/
  bypass/move/delete, drag-reorder, native metadata-driven ranges, live sliders,
  precise numeric values, parameter reset and undo/redo.
- Record via optional sounddevice, import WAV, optional trim, dry/wet audition,
  shared-axis source/output envelopes, auto-render, optional replay, export WAV,
  JSON bank open/save.
- Actual PC render and node timings, target budget with ESP measurements absent.
- Model and renderer integration tested on host; interactive Windows test pending.

## Remaining must-have
- USB COM-port discovery, reconnect, firmware/protocol version.
- Read button mapping and chain from device; edit offline.
- Test interactive Windows workflow on actual microphone/output hardware.
- Explicit Write to device; validate, apply atomically, read back.
- Device-safe fallback preset on corrupt/incompatible data.
- Global maximum digital output setting, adult-only control.
- Button profiles stored on device, no PC required afterwards.

## TODO: DSP budget per chain (user request)
- Show estimated and measured chain processing time vs advisory 1000 ms target; never reject solely for latency. Show optional processing feedback settings (LED sequence or short process sound), interruptible when render finishes or a new button is pressed.
- Show length/sample rate used by the benchmark; time depends on input duration.
- Report per-effect timing, overall wall time, and peak/scratch memory.
- Use only ESP measurements for device budget; PC timing separately labelled.
- Show actual latency from button release to first audio frame, not just DSP.
- Warn for budget overruns, indicate estimates/measurements clearly.
- Benchmark on USB command using synthetic signal and representative lengths.
- Store benchmark revision / firmware version for validity; stale data flagged.
- Deadline managed between processing blocks; no forced one-second wait.
- Define policy for a slow chain: abort at cooperative cancellation checkpoints,
  retain/restore original dry buffer for safe fallback, meter actual latency.
  This requires extra memory planning and is not in the initial DSP core.

## Later
- Granular synthesis, formant shifting, FFT, vocoder, spectral processing.
- Parallel routing, random parameter ranges, seeded randomizer.
- Live device audition, preset library, firmware updates, debug telemetry.
- Visually distinct theme; avoid unnecessary settings or menus.
