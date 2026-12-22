# USB configuration protocol — proposed, not implemented
Transport: the verified board's USB serial/JTAG CDC port or USB-UART bridge.
Logical messages: newline-delimited UTF-8 JSON, explicit request ID, protocol
version and a discriminator. Native CDC baud value may be ignored; UART bridge
requires matching configured rate. Logs must not be interpreted as replies.
Bound input line length, timeouts, validate parameter ranges and chain lengths;
do not allow unbounded allocation. Add checksum/version to persisted presets.

Example requests (draft):
```json
{"v":1,"id":1,"cmd":"hello"}
{"v":1,"id":2,"cmd":"get_capabilities"}
{"v":1,"id":3,"cmd":"get_presets"}
{"v":1,"id":4,"cmd":"benchmark","button":1,"seconds":8}
```
Replies:
```json
{"v":1,"id":1,"ok":true,"firmware":"0.1","sampleRate":48000}
{"v":1,"id":4,"ok":true,"metrics":{"inputSamples":384000,"processingMs":null,"firstAudioMs":null,"modules":[]}}
```
Null means not measured. Host must not treat it as zero.

Future commands: set_presets (validate/stage), commit (atomic, persistent),
abort (discard staged changes), get_status, factory_reset (adult confirmation),
get_last_metrics. Commands during active recording/playback must be rejected or
queued predictably; no live update of chain in use. Store the complete
configuration in a versioned NVS record with a known-good fallback.
