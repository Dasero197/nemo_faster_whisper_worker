"""Protocol-neutral worker request consumed by the inference pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .protocols.v1.models import FasterWhisperOptionsV1


@dataclass(frozen=True, slots=True)
class TranscriptionJob:
    protocol_version: int
    request_id: str
    audio_path: Path
    model_path: Path
    output_prefix: Path
    threads: int
    language: str
    initial_prompt: str | None
    options: FasterWhisperOptionsV1
    emit_progress: bool
