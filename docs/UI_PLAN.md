# Windows editor — scope and backlog
## Design target
Native Windows application, deliberately small. A dark, utilitarian interface
with six physical buttons represented in a vertical list, an ordered signal
chain, parameter inspector, audition controls and device status. Prefer a
.NET/WPF front end with a small C++ native library derived from dsp/; final
framework can be revisited before implementation. First version serial chains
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

## Must-have
- USB COM-port discovery, reconnect, firmware/protocol version.
- Read button mapping and chain from device; edit offline.
- Drag reorder effects, enable/bypass, duplicate, delete.
- Effect parameter metadata, ranges, units, defaults.
- Audition a local recording on PC with the same portable DSP core.
- Explicit Write to device; validate, apply atomically, read back.
- JSON import/export; safe fallback preset on corrupt/incompatible data.
- Global maximum digital output setting, adult-only control.
- Button profiles stored on device, no PC required afterwards.

## TODO: DSP budget per chain (user request)
- Show estimated and measured chain processing time vs 1000 ms target.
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
