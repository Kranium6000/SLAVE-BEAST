# Event slicing (0.12)

Four sound-event-based processors share an onset detector, distinct from the
existing fixed-grid slice/stutter/shuffle nodes. The detector analyzes the
input **at that node** (i.e. after any preceding effects). Use the sensitivity
and minimum slice duration to control grouping. It is not speech recognition,
a tempo estimator, or a perfect transient detector.

| Node | Behavior | Output duration |
|---|---|---|
| Event Shuffle | Seeded reorder of whole unequal slices, retaining all slices | Unchanged |
| Event Repeat | Repeat each detected slice 1–4 times, then move to the next | Input × repeats |
| Event Stutter | Repeat the beginning of each slice 1–12 times at fixed duration | Unchanged |
| Event Reverse | Reverse each slice independently; dry/wet blend | Unchanged |

The shared detector uses 5 ms frames combining mean absolute signal, first
difference and a small peak contribution. A first pass finds the overall
feature peak, making the absolute floor relative to recording level. A
second pass uses fast/slow envelope comparison, rising-edge detection and
hysteresis, with a configurable minimum separation (20–400 ms). Cut points
precede detected attacks by ~3 ms, with a local +/-1 ms low-amplitude search.
Event boundaries include the complete recording, including any silence at
the start/end of the node input. A maximum of 256 slices keeps planning
and peak memory bounded; any remainder is kept as the last slice. If no
onset is found, the take is treated as one slice (shuffle is identity;
repeat/reverse operate on that single region). Strong sustained periodic
signals, soft attacks, overlapping events and noisy clips can have imperfect
boundaries, especially at maximum sensitivity.

Only changed joins get a 2 ms declick ramp from the previous output sample,
limited to half the next segment. This is a fixed-length transition rather
than an overlap that removes samples. Most detected attacks lie after the
pre-roll, but very short or poorly detected attacks can still be altered.
Retain existing edge fades when desired.

## Memory and automation

All processing is allocation-free. The shared slice table is 257 floats
(indices are exact integers within the supported sample limit). Repeat
expands backwards in place, stutter copies each event head in place, and
reverse blends symmetric pairs in place. Only shuffle needs a whole input
copy plus 256 ordering entries. Automated reverse mix precomputes one value
per event before editing, so an input follower cannot see already modified
audio. At each slice boundary it evaluates the existing automation source
on the normalized output timeline; there is no within-slice interpolation.
Sensitivity, separation, seed and repeat count remain static. All output
lengths are known exactly to the existing chain planner before analysis.

## Editor and performance accounting

Renderer JSON contains actual node-local slice boundaries (including 0 and
end), sample-visit count for the detector, slice count and edited join count.
Desktop callbacks preallocate map storage before processing. The editor
overlays dashed amber markers on the raw input only when the first active
node provides a slice map, accounting for the trim offset. Later maps use
their own node-input coordinates (not the raw waveform); the timing panel
reports summed slice count without misrepresenting those locations.

ESP model v6 charges actual detector sample visits, event joins and slices
with hypothetical cycle coefficients. It remains uncalibrated. See
[PRESET_EVENTS.json](PRESET_EVENTS.json) and native regression tests for
detector accuracy on synthetic events, in-place integrity, duration,
determinism, capacity, silence, sustained tone and automation.
