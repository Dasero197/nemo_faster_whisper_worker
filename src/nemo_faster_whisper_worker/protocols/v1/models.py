"""Pydantic wire models for Nemo protocol v1."""

from __future__ import annotations

import re
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator


_TIMESTAMP_PATTERN = re.compile(r"^[0-9]+:[0-5][0-9]:[0-5][0-9]\.[0-9]{3}$")


def _timestamp_to_ms(value: str) -> int:
    hours, minutes, remainder = value.split(":", 2)
    seconds, milliseconds = remainder.split(".", 1)
    return (((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000) + int(milliseconds)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)



class FasterWhisperOptionsV1(StrictModel):
    """Versioned set of decoding options accepted by the v1 start request."""

    compute_type: Literal["int8", "int8_float32", "int16", "float16", "float32", "bfloat16"] = "int8"
    beam_size: int = Field(default=5, ge=1, le=20)
    best_of: int = Field(default=5, ge=1, le=20)
    patience: FiniteFloat = 1.0
    length_penalty: FiniteFloat = 1.0
    repetition_penalty: FiniteFloat = Field(default=1.0, gt=0)
    no_repeat_ngram_size: int = Field(default=0, ge=0, le=20)
    temperature: FiniteFloat | list[FiniteFloat] = Field(
        default_factory=lambda: [0.0, 0.2, 0.4, 0.6]
    )
    compression_ratio_threshold: FiniteFloat = 2.4
    log_prob_threshold: FiniteFloat = -1.0
    no_speech_threshold: FiniteFloat = 0.6
    condition_on_previous_text: bool = False
    prompt_reset_on_temperature: FiniteFloat = 0.5
    suppress_blank: bool = True
    suppress_tokens: list[int] = Field(default_factory=lambda: [-1])
    word_timestamps: bool = False
    vad_filter: bool = False
    vad_parameters: dict[str, object] | None = None
    max_new_tokens: int | None = Field(default=None, ge=1)
    chunk_length: int | None = Field(default=None, ge=1, le=30)
    hallucination_silence_threshold: FiniteFloat | None = None
    hotwords: str | None = None
    language_detection_threshold: FiniteFloat = Field(default=0.5, ge=0, le=1)
    language_detection_segments: int = Field(default=1, ge=1, le=20)

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_best_of_null(cls, value: object) -> object:
        """Protocol v1 previously accepted null; normalize it to the API default."""
        if isinstance(value, dict) and value.get("best_of", 5) is None:
            normalized = dict(value)
            normalized["best_of"] = 5
            return normalized
        return value

    @field_validator("temperature")
    @classmethod
    def validate_temperature(
        cls, value: FiniteFloat | list[FiniteFloat]
    ) -> FiniteFloat | list[FiniteFloat]:
        values = value if isinstance(value, list) else [value]
        if not values or any(not 0 <= item <= 1 for item in values):
            raise ValueError("temperature values must be between 0 and 1")
        return value

    @field_validator("suppress_tokens")
    @classmethod
    def validate_suppress_tokens(cls, values: list[int]) -> list[int]:
        if any(isinstance(value, bool) for value in values):
            raise ValueError("suppress_tokens must contain integers")
        return values

    def to_transcribe_kwargs(self) -> dict[str, object]:
        """Return validated faster-whisper options, excluding model-load-only values."""
        raw = self.model_dump(
            mode="python",
            exclude={"compute_type"},
            exclude_none=True,
        )
        # CTranslate2's pybind API requires a concrete list[int], never a tuple.
        raw["suppress_tokens"] = list(self.suppress_tokens)
        return cast(dict[str, object], raw)


class WorkerRequestV1(StrictModel):
    protocol_version: Literal[1]
    request_id: str = Field(min_length=1, max_length=128)
    audio_path: str = Field(min_length=1, max_length=32_768)
    model_path: str = Field(min_length=1, max_length=32_768)
    output_prefix: str = Field(min_length=1, max_length=32_768)
    threads: int = Field(ge=1, le=64)
    language: str = Field(min_length=2, max_length=16)
    initial_prompt: str | None = Field(default=None, max_length=4_000)
    options: FasterWhisperOptionsV1 = Field(default_factory=FasterWhisperOptionsV1)
    emit_progress: bool = False

    @field_validator("request_id")
    @classmethod
    def validate_request_id(cls, value: str) -> str:
        if not value.strip() or any(ord(char) < 32 for char in value):
            raise ValueError("request_id must be a non-empty printable string")
        return value

    @field_validator("audio_path", "model_path", "output_prefix")
    @classmethod
    def validate_path_string(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("path must be non-empty and contain no NUL byte")
        return value

    @field_validator("language")
    @classmethod
    def validate_language(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized != "auto" and (
            not 2 <= len(normalized) <= 3
            or not normalized.isascii()
            or not normalized.isalpha()
        ):
            raise ValueError("language must be `auto` or a two/three-letter code")
        return normalized

    @model_validator(mode="after")
    def validate_prompt(self) -> "WorkerRequestV1":
        if self.initial_prompt is not None and any(
            ord(char) < 32 and not char.isspace() for char in self.initial_prompt
        ):
            raise ValueError("initial_prompt contains a forbidden control character")
        return self


class TimestampPairV1(StrictModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    from_: str = Field(alias="from")
    to: str


class OffsetPairV1(StrictModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    from_: int = Field(alias="from", ge=0)
    to: int = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self) -> "OffsetPairV1":
        if self.from_ >= self.to:
            raise ValueError("segment offsets must satisfy start < end")
        return self


class TranscriptionSegmentV1(StrictModel):
    timestamps: TimestampPairV1
    offsets: OffsetPairV1
    text: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_offsets(self) -> "TranscriptionSegmentV1":
        if not _TIMESTAMP_PATTERN.fullmatch(self.timestamps.from_):
            raise ValueError("invalid `timestamps.from` format")
        if not _TIMESTAMP_PATTERN.fullmatch(self.timestamps.to):
            raise ValueError("invalid `timestamps.to` format")
        if _timestamp_to_ms(self.timestamps.from_) != self.offsets.from_:
            raise ValueError("timestamps.from does not match offsets.from")
        if _timestamp_to_ms(self.timestamps.to) != self.offsets.to:
            raise ValueError("timestamps.to does not match offsets.to")
        if not self.text.strip():
            raise ValueError("segment text must not be blank")
        if any(ord(char) < 32 and not char.isspace() for char in self.text):
            raise ValueError("segment text contains a forbidden control character")
        return self


class TranscriptionMetadataV1(StrictModel):
    language: str | None

    @field_validator("language")
    @classmethod
    def validate_detected_language(cls, language: str | None) -> str | None:
        if language is not None and (
            not 2 <= len(language) <= 3 or not language.isascii() or not language.isalpha()
        ):
            raise ValueError("result.language must be a two/three-letter language code or null")
        return language


class TranscriptionResultV1(StrictModel):
    protocol_version: Literal[1]
    result: TranscriptionMetadataV1
    transcription: list[TranscriptionSegmentV1] = Field(max_length=250_000)

    @model_validator(mode="after")
    def validate_segment_order(self) -> "TranscriptionResultV1":
        previous_start = 0
        for index, segment in enumerate(self.transcription):
            start = segment.offsets.from_
            if index > 0 and start < previous_start:
                raise ValueError("transcription segments must be chronological")
            previous_start = start
        return self


class EmptyPayloadV1(StrictModel):
    pass


class ModelLoadedPayloadV1(StrictModel):
    model_load_seconds: FiniteFloat = Field(ge=0)


class TranscriptionStartedPayloadV1(StrictModel):
    audio_duration_seconds: FiniteFloat | None = Field(default=None, gt=0)
    language: str = Field(min_length=2, max_length=16)
    threads: int = Field(ge=1, le=64)
    compute_type: str = Field(min_length=1, max_length=32)


class MessagePayloadV1(StrictModel):
    code: str | None = Field(default=None, max_length=128)
    message: str = Field(min_length=1, max_length=512)


class SegmentProcessedPayloadV1(StrictModel):
    segments_processed: int = Field(ge=1)
    audio_position_seconds: FiniteFloat = Field(ge=0)
    audio_duration_seconds: FiniteFloat | None = Field(default=None, gt=0)
    percent: int | None = Field(default=None, ge=0, le=99)


class CompletedPayloadV1(StrictModel):
    output_path: str = Field(min_length=1)
    segments_processed: int = Field(ge=0)
    model_load_seconds: FiniteFloat = Field(ge=0)
    transcription_seconds: FiniteFloat = Field(ge=0)
    audio_duration_seconds: FiniteFloat | None = Field(default=None, gt=0)


class FailedPayloadV1(StrictModel):
    code: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=512)


class WorkerEventV1(StrictModel):
    protocol_version: Literal[1]
    request_id: str = Field(min_length=1, max_length=128)
    sequence: int = Field(ge=1)
    event: Literal[
        "started",
        "model_loading",
        "model_loaded",
        "transcription_started",
        "segment_processed",
        "warning",
        "diagnostic",
        "result_writing",
        "completed",
        "failed",
    ]
    timestamp_monotonic_ms: int = Field(ge=0)
    payload: dict[str, object]

    @field_validator("request_id")
    @classmethod
    def validate_event_request_id(cls, value: str) -> str:
        if not value.strip() or any(ord(char) < 32 for char in value):
            raise ValueError("request_id must be a non-empty printable string")
        return value

    @model_validator(mode="after")
    def validate_payload(self) -> "WorkerEventV1":
        models = {
            "started": EmptyPayloadV1,
            "model_loading": EmptyPayloadV1,
            "model_loaded": ModelLoadedPayloadV1,
            "transcription_started": TranscriptionStartedPayloadV1,
            "segment_processed": SegmentProcessedPayloadV1,
            "warning": MessagePayloadV1,
            "diagnostic": MessagePayloadV1,
            "result_writing": EmptyPayloadV1,
            "completed": CompletedPayloadV1,
            "failed": FailedPayloadV1,
        }
        models[self.event].model_validate(self.payload)
        return self
