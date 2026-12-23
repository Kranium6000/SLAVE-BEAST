# ESP32-S3 firmware roadmap

## Milestones / acceptance
1. Bring-up probe: USB serial, confirmed N16R8 or actual board, PSRAM free,
   firmware version, flash configuration. No audio connections yet.
2. I2S input: INMP441 24-bit payload in 32-bit stereo slots; validate selected
   left/right channel and sign conversion using the actual breakout.
3. I2S output: silence first, then quiet calibration tone with MAX98357A and
   the 8-ohm speaker; no microphone monitor; amp muted when not playing.
4. Button debounce, recording into PSRAM and immediate original playback.
5. Shared DSP core, predefined presets, output fades, bounded peak and
   maximum durations. No audio data saved to flash.
6. USB preset read/write protocol, device timing and benchmark telemetry.
7. Battery operation, idle sleep/wake, load/thermal testing, accessible-volume
   validation, enclosure.

## Target audio path
I2S standard Philips mode, 48 kHz, stereo 32-bit frames for compatible framing
of INMP441 digital mic; extract one channel, process in mono, duplicate mono for
output if needed. Exact slot selection and amplifier breakout wiring will be
verified. Either separate I2S RX/TX peripherals or common BCLK/LRCLK with
separate data, chosen after confirming modules. DMA buffers in internal RAM,
fixed-size audio buffers in PSRAM, no allocating during a button press.

Initial test limits (provisional): 8 seconds of input, up to 16 seconds output.
One 16-second float buffer takes 3,072,000 bytes; two take 6,144,000 bytes.
That leaves margin in an 8 MiB PSRAM module for initial core and metadata, not
an unlimited effect graph. Additional dry recovery/workspace may require
shorter duration, int16 storage or a different buffer strategy. A lengthening
effect (e.g. 0.5x varispeed) can hit capacity; reject invalid chain before
processing, no buffer overrun. 8/16s limits can be revised after measurement.

## Interaction
READY -> RECORDING -> PROCESSING -> PLAYING -> READY.
Press while PLAYING interrupts playback (short fade) and starts a new capture.
A new press during PROCESSING cancels the previous take cooperatively and
starts a fresh recording. Release of the owning button finalizes capture.
First debounced press wins; other presses during capture are ignored. An
ignored held button never starts a take automatically: release and press
again. Resolve same-scan ties by ascending button ID. One take at a time;
no queue, polyphony or combinations. Debounce both edges. A new accepted
press during PLAYING or PROCESSING preempts the old take. These are design
rules, not yet implemented on hardware.
No startup sound. Maximum record timeout with clean release handling.
Mic is not routed to the speaker live. Fade-in/out around discontinuities.
Record only while a physical button is held; no background audio retention.

## Electrical decisions awaiting received hardware
- Verify ESP32-S3 board part number, both sides, USB layout, flash and PSRAM.
- Verify INMP441 L/R selection and exact breakout pin marking.
- Verify MAX98357A VIN/SD/GAIN behavior and terminal polarity.
- Select six usable GPIOs and I2S pins, excluding board-reserved, flash/PSRAM,
  native USB GPIO19/20, boot strapping and known board LED pins.
- Confirm actual button type (normally open, momentary) and connector pins.
- USB-only during firmware debug; no battery and USB simultaneous feeding
  unless a verified power-path design explicitly supports it.
- Regulated 5 V from 4 AA in series; no direct raw battery feed to 5 V pin.
  Confirm regulator under load, undervoltage policy, protection, reverse
  polarity and wiring. Measure current and temperature under worst-case load.
- Battery compartment secured with captive/retained screw and no accessible
  conductive or small loose parts; enclosure venting, strain relief.
- Measure real acoustic output at likely ear distance, limit gain physically
  and in firmware; a digital peak limiter alone cannot ensure safe SPL.
- Use fused/current-limited bench power for bring-up; adult supervision for
  prototype, no child use before the enclosure and safety checks.
