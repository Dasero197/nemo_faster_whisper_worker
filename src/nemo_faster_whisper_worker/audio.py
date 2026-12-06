"""Input audio validation and optional duration probing through PyAV."""

from __future__ import annotations

import math
from pathlib import Path

from .errors import INPUT_ERROR, WorkerError


def validate_audio(path: Path) -> None:
    try:
        info = path.lstat()
    except OSError as exc:
        raise WorkerError("audio_unavailable", f"audio input is unavailable: {exc}", INPUT_ERROR) from exc
    if path.is_symlink() or not path.is_file() or info.st_size <= 0:
        raise WorkerError("invalid_audio", "audio input must be a non-empty regular file", INPUT_ERROR)
    try:
        with path.open("rb") as stream:
            if not stream.read(16):
                raise WorkerError("invalid_audio", "audio input is empty or unreadable", INPUT_ERROR)
    except OSError as exc:
        raise WorkerError("audio_unreadable", f"audio input cannot be read: {exc}", INPUT_ERROR) from exc


def audio_duration_seconds(path: Path) -> float | None:
    try:
        import av

        with av.open(str(path)) as container:
            if container.duration is not None:
                return _positive_duration(float(container.duration) / 1_000_000.0)
            stream = next((item for item in container.streams if item.type == "audio"), None)
            if stream is not None and stream.duration is not None and stream.time_base is not None:
                return _positive_duration(float(stream.duration * stream.time_base))
    except Exception:
        # Duration is an estimate only; decode errors are raised by faster-whisper.
        return None
    return None


def _positive_duration(value: float) -> float | None:
    if not math.isfinite(value) or value <= 0:
        return None
    return value
