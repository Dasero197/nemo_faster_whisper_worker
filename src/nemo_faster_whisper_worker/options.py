"""Strict runtime decoding options accepted from Nemo."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import orjson

from .errors import INPUT_ERROR, WorkerError

_ALLOWED_KEYS = {
    "compute_type",
    "beam_size",
    "best_of",
    "patience",
    "length_penalty",
    "repetition_penalty",
    "no_repeat_ngram_size",
    "temperature",
    "compression_ratio_threshold",
    "log_prob_threshold",
    "no_speech_threshold",
    "condition_on_previous_text",
    "prompt_reset_on_temperature",
    "suppress_blank",
    "suppress_tokens",
    "word_timestamps",
    "vad_filter",
    "vad_parameters",
    "max_new_tokens",
    "chunk_length",
    "hallucination_silence_threshold",
    "hotwords",
    "language_detection_threshold",
    "language_detection_segments",
}


@dataclass(frozen=True, slots=True)
class WorkerOptions:
    compute_type: str = "int8"
    beam_size: int = 5
    best_of: int | None = None
    patience: float = 1.0
    length_penalty: float = 1.0
    repetition_penalty: float = 1.0
    no_repeat_ngram_size: int = 0
    temperature: float | tuple[float, ...] = (0.0, 0.2, 0.4, 0.6)
    compression_ratio_threshold: float = 2.4
    log_prob_threshold: float = -1.0
    no_speech_threshold: float = 0.6
    condition_on_previous_text: bool = False
    prompt_reset_on_temperature: float = 0.5
    suppress_blank: bool = True
    suppress_tokens: tuple[int, ...] = (-1,)
    word_timestamps: bool = False
    vad_filter: bool = False
    vad_parameters: dict[str, Any] | None = None
    max_new_tokens: int | None = None
    chunk_length: int | None = None
    hallucination_silence_threshold: float | None = None
    hotwords: str | None = None
    language_detection_threshold: float = 0.5
    language_detection_segments: int = 1

    @classmethod
    def load(cls, path: Path | None) -> "WorkerOptions":
        if path is None:
            return cls()
        try:
            raw = orjson.loads(path.read_bytes())
        except (OSError, orjson.JSONDecodeError) as exc:
            raise WorkerError("invalid_options", f"cannot read options JSON: {exc}", INPUT_ERROR) from exc
        return cls.from_mapping(raw)

    @classmethod
    def from_mapping(cls, raw: object) -> "WorkerOptions":
        """Validate a raw options object received through any protocol adapter."""
        if not isinstance(raw, dict):
            raise WorkerError("invalid_options", "options must be an object", INPUT_ERROR)
        unknown = sorted(set(raw) - _ALLOWED_KEYS)
        if unknown:
            raise WorkerError(
                "unsupported_option", f"unsupported worker option(s): {', '.join(unknown)}", INPUT_ERROR
            )
        try:
            result = cls(**raw)
        except (TypeError, ValueError) as exc:
            raise WorkerError("invalid_options", f"invalid worker options: {exc}", INPUT_ERROR) from exc
        result.validate()
        return result

    def validate(self) -> None:
        if self.compute_type not in {"int8", "int8_float32", "int16", "float16", "float32", "bfloat16"}:
            raise WorkerError("invalid_options", "unsupported compute_type", INPUT_ERROR)
        if not isinstance(self.beam_size, int) or isinstance(self.beam_size, bool) or not 1 <= self.beam_size <= 20:
            raise WorkerError("invalid_options", "beam_size must be between 1 and 20", INPUT_ERROR)
        if self.best_of is not None and (not isinstance(self.best_of, int) or isinstance(self.best_of, bool) or not 1 <= self.best_of <= 20):
            raise WorkerError("invalid_options", "best_of must be between 1 and 20", INPUT_ERROR)
        if not isinstance(self.no_repeat_ngram_size, int) or isinstance(self.no_repeat_ngram_size, bool) or self.no_repeat_ngram_size < 0 or self.no_repeat_ngram_size > 20:
            raise WorkerError("invalid_options", "no_repeat_ngram_size is out of range", INPUT_ERROR)
        temps = (self.temperature,) if isinstance(self.temperature, (int, float)) else self.temperature
        if not temps or any(not _finite_number(x) or not 0 <= x <= 1 for x in temps):
            raise WorkerError("invalid_options", "temperature must contain values between 0 and 1", INPUT_ERROR)
        for name in (
            "patience", "length_penalty", "repetition_penalty", "compression_ratio_threshold",
            "log_prob_threshold", "no_speech_threshold", "prompt_reset_on_temperature",
            "language_detection_threshold",
        ):
            value = getattr(self, name)
            if not _finite_number(value):
                raise WorkerError("invalid_options", f"{name} must be finite", INPUT_ERROR)
        if self.repetition_penalty <= 0:
            raise WorkerError("invalid_options", "repetition_penalty must be positive", INPUT_ERROR)
        if self.chunk_length is not None and not 1 <= self.chunk_length <= 30:
            raise WorkerError("invalid_options", "chunk_length must be between 1 and 30", INPUT_ERROR)
        if self.max_new_tokens is not None and self.max_new_tokens < 1:
            raise WorkerError("invalid_options", "max_new_tokens must be positive", INPUT_ERROR)
        if self.word_timestamps and self.vad_filter and self.hallucination_silence_threshold is not None:
            # This combination is permitted by faster-whisper; the condition exists
            # to make sure the related value is finite, not to silently rewrite it.
            if not _finite_number(self.hallucination_silence_threshold):
                raise WorkerError("invalid_options", "hallucination_silence_threshold must be finite", INPUT_ERROR)
        if self.language_detection_segments < 1 or self.language_detection_segments > 20:
            raise WorkerError("invalid_options", "language_detection_segments must be between 1 and 20", INPUT_ERROR)
        if self.suppress_tokens and any(not isinstance(token, int) or isinstance(token, bool) for token in self.suppress_tokens):
            raise WorkerError("invalid_options", "suppress_tokens must be integer values", INPUT_ERROR)

    def to_transcribe_kwargs(self) -> dict[str, Any]:
        self.validate()
        values = {
            "beam_size": self.beam_size,
            "best_of": self.best_of,
            "patience": self.patience,
            "length_penalty": self.length_penalty,
            "repetition_penalty": self.repetition_penalty,
            "no_repeat_ngram_size": self.no_repeat_ngram_size,
            "temperature": list(self.temperature) if isinstance(self.temperature, tuple) else self.temperature,
            "compression_ratio_threshold": self.compression_ratio_threshold,
            "log_prob_threshold": self.log_prob_threshold,
            "no_speech_threshold": self.no_speech_threshold,
            "condition_on_previous_text": self.condition_on_previous_text,
            "prompt_reset_on_temperature": self.prompt_reset_on_temperature,
            "suppress_blank": self.suppress_blank,
            "suppress_tokens": list(self.suppress_tokens),
            "word_timestamps": self.word_timestamps,
            "vad_filter": self.vad_filter,
        }
        if self.vad_parameters is not None:
            values["vad_parameters"] = self.vad_parameters
        for key in ("max_new_tokens", "chunk_length", "hallucination_silence_threshold", "hotwords"):
            value = getattr(self, key)
            if value is not None:
                values[key] = value
        if self.language_detection_threshold is not None:
            values["language_detection_threshold"] = self.language_detection_threshold
            values["language_detection_segments"] = self.language_detection_segments
        return values


def _finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
