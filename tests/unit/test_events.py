import io
import json

import jsonschema

from nemo_faster_whisper_worker.events import EventEmitter


SCHEMA = json.load(open("schemas/worker-event.schema.json", encoding="utf-8"))


def test_event_envelope_matches_nemo_schema_and_is_monotone() -> None:
    stream = io.BytesIO()
    emitter = EventEmitter(True, request_id="request-123", stream=stream)
    emitter.emit("started", {})
    emitter.emit("segment_processed", {
        "segments_processed": 1,
        "audio_position_seconds": 1.2,
        "audio_duration_seconds": 10.0,
        "percent": 12,
    })
    records = [json.loads(line) for line in stream.getvalue().splitlines()]
    for record in records:
        jsonschema.validate(record, SCHEMA)
    assert [record["sequence"] for record in records] == [1, 2]
    assert all(record["request_id"] == "request-123" for record in records)


def test_segment_event_schema_rejects_transcript_text() -> None:
    record = {
        "protocol_version": 1,
        "request_id": "r",
        "sequence": 1,
        "event": "segment_processed",
        "timestamp_monotonic_ms": 1,
        "payload": {
            "segments_processed": 1,
            "audio_position_seconds": 1.0,
            "audio_duration_seconds": 10.0,
            "text": "secret transcript",
        },
    }
    assert not jsonschema.Draft202012Validator(SCHEMA).is_valid(record)


def test_disabled_emitter_is_silent() -> None:
    stream = io.BytesIO()
    EventEmitter(False, stream=stream).emit("started", {})
    assert stream.getvalue() == b""


def test_event_payloads_are_typed_and_unknown_fields_are_rejected() -> None:
    import pytest
    from pydantic import ValidationError
    from nemo_faster_whisper_worker.protocols.v1.ingest import ingest_event

    with pytest.raises(ValidationError):
        ingest_event({
            "protocol_version": 1,
            "request_id": "request-123",
            "sequence": 1,
            "event": "started",
            "timestamp_monotonic_ms": 0,
            "payload": {"uncontracted": True},
        })
    stream = io.BytesIO()
    emitter = EventEmitter(True, request_id="request-123", stream=stream)
    emitter.emit("model_loaded", {"model_load_seconds": 0.25})
    record = json.loads(stream.getvalue().splitlines()[0])
    jsonschema.validate(record, SCHEMA)


class ShortWriteStream:
    def write(self, data: bytes) -> int:
        return max(0, len(data) - 1)

    def flush(self) -> None:
        return None


def test_event_emitter_rejects_short_writes() -> None:
    import pytest

    emitter = EventEmitter(True, request_id="request-123", stream=ShortWriteStream())  # type: ignore[arg-type]
    with pytest.raises(OSError, match="short write"):
        emitter.emit("started", {})
    assert emitter._sequence == 0
