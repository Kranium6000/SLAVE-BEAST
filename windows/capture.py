"""Optional microphone capture. No device opens until Record is clicked."""
import math
import wave
from pathlib import Path

class CaptureBuffer:
    def __init__(self, rate, seconds):
        self.rate = int(rate)
        self.limit = min(60 * 48000, math.floor(self.rate * seconds)) * 2
        if not 8000 <= self.rate <= 192000 or self.limit < 2:
            raise ValueError("Invalid recording format or duration")
        self.data = bytearray()

    def append(self, raw):
        raw = bytes(raw)
        n = min(len(raw), self.limit - len(self.data))
        n -= n % 2
        self.data.extend(raw[:n])

    @property
    def full(self):
        return len(self.data) >= self.limit

    @property
    def seconds(self):
        return len(self.data) / (2 * self.rate)

    def write(self, path):
        if not self.data:
            raise ValueError("No audio was captured")
        with wave.open(str(Path(path)), "wb") as w:
            w.setparams((1, 2, self.rate, 0, "NONE", "not compressed"))
            w.writeframes(self.data)


def input_devices():
    import sounddevice as sd
    hosts = sd.query_hostapis()
    return [(None, "Default microphone")] + [
        (i, f"{d['name']} · {hosts[d['hostapi']]['name']}")
        for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]


class Recorder:
    def __init__(self, device, seconds):
        import sounddevice as sd
        info = sd.query_devices(device, "input")
        rate = 48000
        try:
            sd.check_input_settings(device=device, channels=1, dtype="int16", samplerate=rate)
        except sd.PortAudioError:
            rate = int(info["default_samplerate"])
            sd.check_input_settings(device=device, channels=1, dtype="int16", samplerate=rate)
        self.buffer = CaptureBuffer(rate, seconds)
        self.warning = ""
        self.stream = sd.RawInputStream(device=device, samplerate=rate, channels=1,
                                       dtype="int16", callback=self.callback)
        try:
            self.stream.start()
        except BaseException:
            self.stream.close()
            raise

    def callback(self, indata, frames, time_info, status):
        if status:
            self.warning = str(status)
        self.buffer.append(indata)

    def close(self):
        try:
            self.stream.stop()
        finally:
            self.stream.close()
