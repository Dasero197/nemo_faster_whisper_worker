"""One-shot faster-whisper transcription orchestration."""

from __future__ import annotations

import logging
from pathlib import Path
from time import perf_counter

from .audio import audio_duration_seconds, validate_audio
from .diagnostics import capabilities
from .errors import TRANSCRIPTION_ERROR, WorkerError
from .events import EventEmitter
from .internal import TranscriptionJob
from .model_loader import load_model, validate_model_directory
from .progress import SegmentProgress
from .whisper_json import write_whisper_json

LOGGER = logging.getLogger(__name__)
MAX_EXCEPTION_SUMMARY = 384


def _exception_summary(error: Exception) -> str:
    message = " ".join(str(error).split())
    if len(message) > MAX_EXCEPTION_SUMMARY:
        message = message[:MAX_EXCEPTION_SUMMARY] + "…"
    return f"{type(error).__name__}: {message}" if message else type(error).__name__


def transcribe(request: TranscriptionJob, events: EventEmitter) -> Path:
    audio_path = request.audio_path
    model_path = request.model_path
    output_prefix = request.output_prefix
    options = request.options

    validate_audio(audio_path)
    validate_model_directory(model_path)

    events.emit("started", {})
    events.emit("model_loading", {})
    LOGGER.debug("ASR runtime package versions: %s", capabilities()["packages"])
    LOGGER.info(
        "Loading faster-whisper model (protocol=%s, threads=%s, compute_type=%s)",
        request.protocol_version,
        request.threads,
        options.compute_type,
    )
    model, model_load_seconds = load_model(model_path, request.threads, options)
    events.emit("model_loaded", {"model_load_seconds": model_load_seconds})

    duration = audio_duration_seconds(audio_path)
    LOGGER.info(
        "Model loaded in %.2fs; starting transcription (audio_duration=%s, language=%s)",
        model_load_seconds,
        duration,
        request.language,
    )
    events.emit(
        "transcription_started",
        {
            "audio_duration_seconds": duration,
            "language": request.language,
            "threads": request.threads,
            "compute_type": options.compute_type,
        },
    )
    kwargs = options.to_transcribe_kwargs()
    kwargs["language"] = None if request.language == "auto" else request.language
    kwargs["initial_prompt"] = request.initial_prompt
    started = perf_counter()
    try:
        segments, info = model.transcribe(str(audio_path), **kwargs)
        output_path, count = write_whisper_json(
            output_prefix,
            info.language,
            segments,
            SegmentProgress(events, duration),
            on_result_writing=lambda: events.emit("result_writing", {}),
            protocol_version=request.protocol_version,
        )
    except WorkerError:
        raise
    except Exception as exc:
        summary = _exception_summary(exc)
        raise WorkerError(
            "transcription_failed",
            f"faster-whisper failed during audio decoding, inference, or result writing: {summary}",
            TRANSCRIPTION_ERROR,
        ) from exc
    transcription_seconds = perf_counter() - started
    events.emit(
        "completed",
        {
            "output_path": str(output_path),
            "segments_processed": count,
            "model_load_seconds": model_load_seconds,
            "transcription_seconds": transcription_seconds,
            "audio_duration_seconds": duration,
        },
    )
    LOGGER.info(
        "Transcription completed (segments=%s, elapsed=%.2fs)",
        count,
        transcription_seconds,
    )
    return output_path
