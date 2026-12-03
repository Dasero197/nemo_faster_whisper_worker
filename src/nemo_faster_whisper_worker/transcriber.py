"""One-shot faster-whisper transcription orchestration."""

from __future__ import annotations

from pathlib import Path
from time import perf_counter
from typing import Any

from .audio import audio_duration_seconds, validate_audio
from .errors import TRANSCRIPTION_ERROR, WorkerError
from .events import EventEmitter
from .internal import TranscriptionJob
from .model_loader import load_model, validate_model_directory
from .options import WorkerOptions
from .progress import SegmentProgress
from .whisper_json import write_whisper_json


def transcribe(request: TranscriptionJob, events: EventEmitter) -> Path:
    audio_path = Path(request.audio_path)
    model_path = Path(request.model_path)
    output_prefix = Path(request.output_prefix)
    options = WorkerOptions.from_mapping(request.options)
    validate_audio(audio_path)
    validate_model_directory(model_path)

    events.emit("started", {})
    events.emit("model_loading", {})
    model, model_load_seconds = load_model(model_path, request.threads, options)
    events.emit("model_loaded", {"model_load_seconds": model_load_seconds})

    duration = audio_duration_seconds(audio_path)
    events.emit("transcription_started", {
        "audio_duration_seconds": duration,
        "language": request.language,
        "threads": request.threads,
        "compute_type": options.compute_type,
    })
    kwargs: dict[str, Any] = options.to_transcribe_kwargs()
    kwargs["language"] = None if request.language == "auto" else request.language
    kwargs["initial_prompt"] = request.initial_prompt
    started = perf_counter()
    try:
        segments, info = model.transcribe(str(audio_path), **kwargs)
        detected_language = getattr(info, "language", None)
        emitter_progress = SegmentProgress(events, duration)
        output_path, count = write_whisper_json(
            output_prefix,
            detected_language,
            segments,
            emitter_progress,
            on_result_writing=lambda: events.emit("result_writing", {}),
            protocol_version=request.protocol_version,
        )
    except WorkerError:
        raise
    except Exception as exc:
        raise WorkerError("transcription_failed", f"faster-whisper transcription failed: {exc}", TRANSCRIPTION_ERROR) from exc
    transcription_seconds = perf_counter() - started
    events.emit("completed", {
        "output_path": str(output_path),
        "segments_processed": count,
        "model_load_seconds": model_load_seconds,
        "transcription_seconds": transcription_seconds,
        "audio_duration_seconds": duration,
    })
    return output_path
