from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from nemo_faster_whisper_worker.errors import TRANSCRIPTION_ERROR, WorkerError
from nemo_faster_whisper_worker.internal import TranscriptionJob
from nemo_faster_whisper_worker.protocols import get_protocol
from nemo_faster_whisper_worker.protocols.v1.models import FasterWhisperOptionsV1
from nemo_faster_whisper_worker.transcriber import transcribe


class RecordingEvents:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, object]]] = []

    def emit(self, event: str, payload: dict[str, object] | None = None) -> None:
        self.events.append((event, payload or {}))


def make_job(tmp_path: Path, *, language: str = "auto") -> TranscriptionJob:
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"fake-wave-audio-data")
    model_path = tmp_path / "model"
    model_path.mkdir()
    (model_path / "config.json").write_text("{}", encoding="utf-8")
    (model_path / "model.bin").write_bytes(b"local-model-marker")
    return TranscriptionJob(
        protocol_version=1,
        request_id="worker-test-request",
        audio_path=audio,
        model_path=model_path,
        output_prefix=tmp_path / "result",
        threads=2,
        language=language,
        initial_prompt="Nemo terminology",
        options=FasterWhisperOptionsV1.model_validate({"beam_size": 3}),
        emit_progress=True,
    )


def test_transcriber_consumes_generator_writes_result_and_emits_non_text_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nemo_faster_whisper_worker import transcriber

    consumed: list[int] = []
    observed_kwargs: dict[str, Any] = {}

    class FakeModel:
        def transcribe(self, audio_path: str, **kwargs: Any) -> tuple[Any, object]:
            assert Path(audio_path).is_file()
            observed_kwargs.update(kwargs)

            def segments():
                for index, item in enumerate(
                    (
                        SimpleNamespace(start=0.0, end=1.25, text="Bonjour Nemo."),
                        SimpleNamespace(start=1.25, end=2.5, text="Deuxième segment."),
                    ),
                    start=1,
                ):
                    consumed.append(index)
                    yield item

            return segments(), SimpleNamespace(language="fr")

    monkeypatch.setattr(transcriber, "load_model", lambda *_: (FakeModel(), 0.125))
    monkeypatch.setattr(transcriber, "audio_duration_seconds", lambda *_: 3.0)
    request = make_job(tmp_path)
    events = RecordingEvents()

    output = transcribe(request, events)  # type: ignore[arg-type]

    assert output == tmp_path / "result.json"
    assert consumed == [1, 2]
    assert observed_kwargs["language"] is None
    assert observed_kwargs["initial_prompt"] == "Nemo terminology"
    assert observed_kwargs["beam_size"] == 3
    assert observed_kwargs["best_of"] == 5
    assert isinstance(observed_kwargs["suppress_tokens"], list)
    payload = json.loads(output.read_text(encoding="utf-8"))
    validated = get_protocol(1).ingest_result(payload)
    assert len(validated.transcription) == 2
    assert validated.result.language == "fr"
    assert [event for event, _ in events.events] == [
        "started",
        "model_loading",
        "model_loaded",
        "transcription_started",
        "segment_processed",
        "segment_processed",
        "result_writing",
        "completed",
    ]
    assert events.events[-1][1]["segments_processed"] == 2
    assert "Bonjour Nemo." not in repr(events.events)
    assert "Deuxième segment." not in repr(events.events)


def test_transcriber_accepts_silence_and_completes_with_zero_segments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nemo_faster_whisper_worker import transcriber

    class SilentModel:
        def transcribe(self, *_: Any, **__: Any) -> tuple[Any, object]:
            return iter(()), SimpleNamespace(language=None)

    monkeypatch.setattr(transcriber, "load_model", lambda *_: (SilentModel(), 0.01))
    monkeypatch.setattr(transcriber, "audio_duration_seconds", lambda *_: None)
    events = RecordingEvents()

    output = transcribe(make_job(tmp_path), events)  # type: ignore[arg-type]

    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["transcription"] == []
    completed_event, completed_payload = events.events[-1]
    assert completed_event == "completed"
    assert completed_payload["output_path"] == str(output)
    assert completed_payload["segments_processed"] == 0
    assert completed_payload["model_load_seconds"] == 0.01
    assert isinstance(completed_payload["transcription_seconds"], float)
    assert completed_payload["audio_duration_seconds"] is None


def test_transcriber_wraps_lazy_generator_errors_and_does_not_publish_partial_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nemo_faster_whisper_worker import transcriber

    class BrokenModel:
        def transcribe(self, *_: Any, **__: Any) -> tuple[Any, object]:
            def segments():
                yield SimpleNamespace(start=0.0, end=1.0, text="partial")
                raise RuntimeError("synthetic decoder failure")

            return segments(), SimpleNamespace(language="en")

    monkeypatch.setattr(transcriber, "load_model", lambda *_: (BrokenModel(), 0.02))
    monkeypatch.setattr(transcriber, "audio_duration_seconds", lambda *_: 2.0)
    request = make_job(tmp_path)
    with pytest.raises(WorkerError) as raised:
        transcribe(request, RecordingEvents())  # type: ignore[arg-type]

    assert raised.value.exit_code == TRANSCRIPTION_ERROR
    assert raised.value.code == "transcription_failed"
    assert not Path(f"{request.output_prefix}.json").exists()
    assert not list(tmp_path.glob(".nemo-whisper-*.tmp"))


def test_transcriber_error_includes_the_original_exception_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nemo_faster_whisper_worker import transcriber

    class BrokenModel:
        def transcribe(self, *_: Any, **__: Any) -> tuple[Any, object]:
            raise TypeError("open() got an unexpected keyword argument 'metadata_errors'")

    monkeypatch.setattr(transcriber, "load_model", lambda *_: (BrokenModel(), 0.02))
    monkeypatch.setattr(transcriber, "audio_duration_seconds", lambda *_: 2.0)

    with pytest.raises(WorkerError) as raised:
        transcribe(make_job(tmp_path), RecordingEvents())  # type: ignore[arg-type]

    assert raised.value.code == "transcription_failed"
    assert "TypeError: open() got an unexpected keyword argument 'metadata_errors'" in raised.value.message


def test_transcriber_refuses_existing_result_without_overwriting_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nemo_faster_whisper_worker import transcriber

    class EmptyModel:
        def transcribe(self, *_: Any, **__: Any) -> tuple[Any, object]:
            return iter(()), SimpleNamespace(language="en")

    monkeypatch.setattr(transcriber, "load_model", lambda *_: (EmptyModel(), 0.02))
    monkeypatch.setattr(transcriber, "audio_duration_seconds", lambda *_: 2.0)
    request = make_job(tmp_path)
    output = Path(f"{request.output_prefix}.json")
    output.write_text("keep-existing-result", encoding="utf-8")

    with pytest.raises(WorkerError, match="refusing to overwrite"):
        transcribe(request, RecordingEvents())  # type: ignore[arg-type]

    assert output.read_text(encoding="utf-8") == "keep-existing-result"
