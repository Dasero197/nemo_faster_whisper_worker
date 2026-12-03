"""V1 ingestion boundary: raw values become validated, immutable protocol models."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ...internal import TranscriptionJob
from .models import (
    TranscriptionMetadataV1,
    TranscriptionResultV1,
    TranscriptionSegmentV1,
    WorkerEventV1,
    WorkerRequestV1,
)


def ingest_request_model(raw: object) -> WorkerRequestV1:
    return WorkerRequestV1.model_validate(raw)


def ingest_request(raw: object) -> TranscriptionJob:
    """Validate the v1 wire request, then map it to the protocol-neutral job."""
    request = ingest_request_model(raw)
    return TranscriptionJob(
        protocol_version=request.protocol_version,
        request_id=request.request_id,
        audio_path=Path(request.audio_path),
        model_path=Path(request.model_path),
        output_prefix=Path(request.output_prefix),
        threads=request.threads,
        language=request.language,
        initial_prompt=request.initial_prompt,
        options=request.options.model_dump(mode="python", exclude_unset=True),
        emit_progress=request.emit_progress,
    )


def ingest_metadata(raw: object) -> TranscriptionMetadataV1:
    return TranscriptionMetadataV1.model_validate(raw)


def ingest_segment(raw: object) -> TranscriptionSegmentV1:
    return TranscriptionSegmentV1.model_validate(raw)


def ingest_result(raw: object) -> TranscriptionResultV1:
    return TranscriptionResultV1.model_validate(raw)


def ingest_event(raw: object) -> WorkerEventV1:
    return WorkerEventV1.model_validate(raw)


def event_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a v1 event payload before serialization."""
    event = ingest_event(raw)
    return event.model_dump(mode="json")
