"""One non-text progress event for each segment consumed from faster-whisper."""

from __future__ import annotations

import math

from .events import EventEmitter


class SegmentProgress:
    def __init__(self, emitter: EventEmitter, duration_seconds: float | None) -> None:
        self.emitter = emitter
        self.duration_seconds = duration_seconds if duration_seconds and duration_seconds > 0 else None
        self.count = 0
        self.position_seconds = 0.0

    def __call__(self, count: int, end_seconds: float) -> None:
        if not math.isfinite(end_seconds) or end_seconds < 0:
            raise ValueError("segment end timestamp must be a finite non-negative number")
        if count != self.count + 1:
            raise ValueError("segment progress count must advance by exactly one")
        self.count = count
        self.position_seconds = max(self.position_seconds, end_seconds)
        payload: dict[str, object] = {
            "segments_processed": self.count,
            "audio_position_seconds": self.position_seconds,
            "audio_duration_seconds": self.duration_seconds,
        }
        if self.duration_seconds is not None:
            # Reserve 100% for successful completion after final JSON commit.
            payload["percent"] = min(99, max(0, int(100 * self.position_seconds / self.duration_seconds)))
        self.emitter.emit("segment_processed", payload)
