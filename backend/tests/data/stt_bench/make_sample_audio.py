"""Synthetic audio for the speech benchmark smoke manifests (no real voices, nothing large
committed). Writes ``audio/`` and copies ``manifest.csv`` / ``manifest.jsonl`` into a folder.

    uv run python tests/data/stt_bench/make_sample_audio.py E:/dev-cache/stt-bench-sample
    uv run python -m scripts.stt_benchmark E:/dev-cache/stt-bench-sample/manifest.csv \\
        --provider mock --show-text

Expected mock outcomes (hand-checked in tests/test_stt_benchmark.py):
- tone clips get the mock sample sentence (exact for en-exact / hi-exact, wrong for the
  drug clips);
- ``silence_2s.wav`` is a silent WAV, but the mock only recognises all-zero bytes, so it
  "hallucinates" its sample sentence (counted as a hallucination);
- ``digital_silence.webm`` is 8000 zero bytes (placeholder bytes, not a real WebM file) and
  is correctly refused as no speech;
- ``short.wav`` is under 1000 bytes and is refused as too short.
"""

import math
import shutil
import struct
import sys
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
RATE = 16_000
MANIFESTS = ("manifest.csv", "manifest.jsonl")


def write_wav(path: Path, seconds: float, frequency: float | None) -> None:
    """16 kHz mono 16-bit WAV: a sine tone, or digital silence when ``frequency`` is None."""
    frames = int(RATE * seconds)
    if frequency is None:
        data = b"\x00\x00" * frames
    else:
        data = b"".join(
            struct.pack("<h", int(8000 * math.sin(2 * math.pi * frequency * n / RATE)))
            for n in range(frames)
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes(data)


def write_sample(target: Path) -> Path:
    """Write the sample audio and manifests into ``target``; returns the CSV manifest path."""
    audio = target / "audio"
    write_wav(audio / "tone_2s.wav", 2.0, 440.0)
    write_wav(audio / "tone_3s.wav", 3.0, 330.0)
    write_wav(audio / "silence_2s.wav", 2.0, None)
    write_wav(audio / "short.wav", 0.01, 440.0)
    (audio / "digital_silence.webm").write_bytes(b"\x00" * 8000)
    for name in MANIFESTS:
        shutil.copyfile(HERE / name, target / name)
    return target / "manifest.csv"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: make_sample_audio.py TARGET_FOLDER")
        sys.exit(2)
    print(write_sample(Path(sys.argv[1])))
