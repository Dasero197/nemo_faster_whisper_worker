from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from nemo_faster_whisper_worker.protocols import SUPPORTED_PROTOCOL_VERSIONS, get_protocol
from nemo_faster_whisper_worker.protocols.errors import UnsupportedProtocolError
from nemo_faster_whisper_worker.protocols.v1.models import (
    TranscriptionResultV1,
    WorkerEventV1,
    WorkerRequestV1,
)


def valid_request() -> dict[str, object]:
    return {
        "protocol_version": 1,
        "request_id": "request-1",
        "audio_path": "/tmp/audio.wav",
        "model_path": "/tmp/model-ctranslate2",
        "output_prefix": "/tmp/transcript",
        "threads": 4,
        "language": "auto",
        "initial_prompt": None,
        "options": {"beam_size": 5},
        "emit_progress": True,
    }


def test_registry_advertises_and_resolves_immutable_v1_adapter() -> None:
    assert SUPPORTED_PROTOCOL_VERSIONS == (1,)
    protocol = get_protocol(1)
    request = protocol.ingest_request(valid_request())
    assert request.protocol_version == 1
    assert request.threads == 4
    assert request.model_path.name == "model-ctranslate2"


def test_registry_uses_dedicated_error_for_unknown_protocol() -> None:
    with pytest.raises(UnsupportedProtocolError) as error:
        get_protocol(99)
    assert error.value.requested == 99
    assert error.value.supported == (1,)


def test_request_model_rejects_unknown_fields_and_unsafe_values() -> None:
    raw = valid_request()
    raw["silent_fallback"] = True
    with pytest.raises(ValidationError):
        WorkerRequestV1.model_validate(raw)

    raw = valid_request()
    raw["threads"] = 0
    with pytest.raises(ValidationError):
        WorkerRequestV1.model_validate(raw)


def test_request_ingest_requires_cli_protocol_to_match_body() -> None:
    raw = valid_request()
    raw["protocol_version"] = 2
    with pytest.raises(ValidationError):
        get_protocol(1).ingest_request(raw)


def test_segment_and_result_models_validate_versioned_whisper_json() -> None:
    raw = {
        "protocol_version": 1,
        "result": {"language": "fr"},
        "transcription": [
            {
                "timestamps": {"from": "00:00:00.000", "to": "00:00:01.000"},
                "offsets": {"from": 0, "to": 1000},
                "text": "Bonjour Nemo.",
            }
        ],
    }
    result = get_protocol(1).ingest_result(raw)
    assert isinstance(result, TranscriptionResultV1)
    assert result.transcription[0].offsets.to == 1000
    assert result.transcription[0].model_dump(mode="json", by_alias=True)["offsets"] == {
        "from": 0,
        "to": 1000,
    }
    bad = json.loads(json.dumps(raw))
    bad["protocol_version"] = 7
    with pytest.raises(ValidationError):
        get_protocol(1).ingest_result(bad)
    bad = json.loads(json.dumps(raw))
    bad["transcription"][0]["offsets"]["to"] = 0
    with pytest.raises(ValidationError):
        get_protocol(1).ingest_result(bad)


def test_segment_event_rejects_transcription_content_recursively() -> None:
    raw = {
        "protocol_version": 1,
        "request_id": "request-1",
        "sequence": 1,
        "event": "segment_processed",
        "timestamp_monotonic_ms": 10,
        "payload": {
            "segments_processed": 1,
            "audio_position_seconds": 1.0,
            "audio_duration_seconds": 12.0,
            "details": {"text": "recognized words must never be on stdout"},
        },
    }
    with pytest.raises(ValidationError):
        WorkerEventV1.model_validate(raw)


def test_event_ingest_rejects_wrong_sequence_field_shape() -> None:
    raw = {
        "protocol_version": 1,
        "request_id": "request-1",
        "sequence": "1",
        "event": "started",
        "timestamp_monotonic_ms": 10,
        "payload": {},
    }
    with pytest.raises(ValidationError):
        get_protocol(1).ingest_event(raw)


def test_unknown_protocol_exit_code_is_stable(capsys: pytest.CaptureFixture[str]) -> None:
    from nemo_faster_whisper_worker.cli import main

    result = main(["--protocol-version", "77", "--request-json", "-"])
    assert result == 16
    assert "unsupported_protocol" in capsys.readouterr().err


def test_result_segment_requires_both_timestamp_and_offset_boundaries() -> None:
    raw = {
        "timestamps": {"from": "00:00:00.000", "to": "00:00:01.000"},
        "offsets": {"from": 0, "to": 1000},
        "text": "Hello",
    }
    from nemo_faster_whisper_worker.protocols.v1.models import TranscriptionSegmentV1

    assert TranscriptionSegmentV1.model_validate(raw).offsets.to == 1000
    for field in ("timestamps", "offsets"):
        invalid = dict(raw)
        invalid[field] = {"from": raw[field]["from"]}
        with pytest.raises(ValidationError):
            TranscriptionSegmentV1.model_validate(invalid)


def test_typed_event_payloads_reject_unknown_fields() -> None:
    raw = {
        "protocol_version": 1,
        "request_id": "request-1",
        "sequence": 1,
        "event": "started",
        "timestamp_monotonic_ms": 1,
        "payload": {"audio_name": "must not become protocol data"},
    }
    with pytest.raises(ValidationError):
        WorkerEventV1.model_validate(raw)


def test_result_ingest_rejects_timestamp_offset_mismatch_and_out_of_order_segments() -> None:
    base = {
        "protocol_version": 1,
        "result": {"language": "fr"},
        "transcription": [
            {
                "timestamps": {"from": "00:00:01.000", "to": "00:00:02.000"},
                "offsets": {"from": 1000, "to": 2000},
                "text": "first",
            },
            {
                "timestamps": {"from": "00:00:02.000", "to": "00:00:03.000"},
                "offsets": {"from": 2000, "to": 3000},
                "text": "second",
            },
        ],
    }
    get_protocol(1).ingest_result(base)
    mismatch = json.loads(json.dumps(base))
    mismatch["transcription"][0]["timestamps"]["to"] = "00:00:03.000"
    with pytest.raises(ValidationError):
        get_protocol(1).ingest_result(mismatch)
    out_of_order = json.loads(json.dumps(base))
    out_of_order["transcription"][1]["offsets"]["from"] = 500
    out_of_order["transcription"][1]["offsets"]["to"] = 900
    out_of_order["transcription"][1]["timestamps"]["from"] = "00:00:00.500"
    out_of_order["transcription"][1]["timestamps"]["to"] = "00:00:00.900"
    with pytest.raises(ValidationError):
        get_protocol(1).ingest_result(out_of_order)


def test_metadata_ingest_rejects_invalid_detected_language() -> None:
    with pytest.raises(ValidationError):
        get_protocol(1).ingest_metadata({"language": "français"})
    assert get_protocol(1).ingest_metadata({"language": None}).language is None


def test_legacy_null_best_of_is_normalized_to_a_valid_native_integer() -> None:
    raw = valid_request()
    raw["options"] = {"best_of": None}
    request = get_protocol(1).ingest_request(raw)
    assert request.options.best_of == 5
    kwargs = request.options.to_transcribe_kwargs()
    assert type(kwargs["best_of"]) is int
    assert kwargs["best_of"] == 5


def test_default_options_are_immutable_per_instance_and_native_safe() -> None:
    from nemo_faster_whisper_worker.protocols.v1.models import FasterWhisperOptionsV1

    first = FasterWhisperOptionsV1()
    second = FasterWhisperOptionsV1()
    first.suppress_tokens.append(42)
    assert second.suppress_tokens == [-1]
    kwargs = second.to_transcribe_kwargs()
    assert kwargs["best_of"] == 5
    assert kwargs["suppress_tokens"] == [-1]
    assert isinstance(kwargs["suppress_tokens"], list)
