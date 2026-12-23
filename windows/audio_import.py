"""Decode local audio into bounded float32 WAVs understood by the DSP renderer."""
from dataclasses import dataclass
import math
from pathlib import Path

FORMATS = (
    ("Audio files", "*.wav *.wave *.aif *.aiff *.aifc *.flac *.mp3 *.ogg *.oga *.opus *.caf *.au *.snd *.w64 *.rf64"),
    ("WAV / BWF", "*.wav *.wave *.w64 *.rf64"),
    ("AIFF", "*.aif *.aiff *.aifc"),
    ("FLAC", "*.flac"),
    ("MP3", "*.mp3"),
    ("Ogg / Opus", "*.ogg *.oga *.opus"),
    ("CAF / AU", "*.caf *.au *.snd"),
    ("All files", "*"),
)
MAX_FRAMES = 60 * 48000


@dataclass(frozen=True)
class Imported:
    rate: int
    channels: int
    frames: int
    truncated: bool
    source_format: str

    @property
    def seconds(self):
        return self.frames / self.rate


def decode(source, target, max_seconds, *, cancelled=lambda: False):
    """Keep 1/2 channels and sample rate; multichannel mean; never overwrite input.
    Decode at most the allowed frames plus one to detect a longer source.
    """
    import numpy as np
    import soundfile as sf

    source, target = Path(source), Path(target)
    if source.resolve() == target.resolve() or target.exists():
        raise ValueError("Import destination must be a new temporary file")
    if not math.isfinite(max_seconds) or not 0 < max_seconds <= 60:
        raise ValueError("Invalid input duration limit")
    created = False
    try:
        with sf.SoundFile(str(source)) as src:
            rate, channels = src.samplerate, src.channels
            if not 8000 <= rate <= 192000:
                raise ValueError("Audio sample rate must be between 8 and 192 kHz")
            if not 1 <= channels <= 64:
                raise ValueError("Unsupported channel count (maximum 64)")
            limit = min(MAX_FRAMES, math.floor(rate * max_seconds))
            if limit < 1:
                raise ValueError("Input duration is too short")
            written = 0
            target_channels = min(channels, 2) if channels <= 2 else 1
            # Exclusive create protects any existing target, including concurrent callers.
            with target.open("xb") as out:
                created = True
                with sf.SoundFile(out, mode="w", samplerate=rate, channels=target_channels,
                                  format="WAV", subtype="FLOAT") as dst:
                    while written < limit:
                        if cancelled():
                            raise InterruptedError("Import cancelled")
                        block = src.read(min(8192, limit-written), dtype="float32", always_2d=True)
                        if not len(block):
                            break
                        if not np.isfinite(block).all():
                            raise ValueError("Audio contains non-finite samples")
                        if channels > 2:
                            block = block.mean(axis=1, dtype=np.float64).astype(np.float32).reshape(-1, 1)
                        dst.write(block)
                        written += len(block)
                    truncated = bool(len(src.read(1, dtype="float32", always_2d=True))) if written == limit else False
            if not written:
                raise ValueError("No audio samples found")
            return Imported(rate, target_channels, written, truncated, src.format)
    except BaseException:
        if created:
            target.unlink(missing_ok=True)
        raise
