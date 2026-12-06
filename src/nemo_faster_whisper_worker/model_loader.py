"""Load a local CTranslate2 model after validating the bundled runtime."""

from __future__ import annotations

from collections.abc import Iterable
import json
import stat
from pathlib import Path
from time import perf_counter
from typing import Protocol, cast

from .compatibility import install_faster_whisper_compatibility, validate_runtime_versions
from .errors import MODEL_ERROR, RUNTIME_ERROR, WorkerError
from .protocols.v1.models import FasterWhisperOptionsV1
from .secure_io import read_regular_file_bounded


class WhisperSegmentLike(Protocol):
    start: float
    end: float
    text: str


class WhisperInfoLike(Protocol):
    language: str | None


class FasterWhisperModel(Protocol):
    def transcribe(
        self, audio: str, **kwargs: object
    ) -> tuple[Iterable[WhisperSegmentLike], WhisperInfoLike]: ...


def validate_model_directory(path: Path) -> None:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise WorkerError("model_unavailable", "model directory is unavailable", MODEL_ERROR) from exc
    if path.is_symlink() or not stat.S_ISDIR(metadata.st_mode):
        raise WorkerError("invalid_model", "--model must reference a real CTranslate2 directory", MODEL_ERROR)

    model_file = path / "model.bin"
    try:
        model_metadata = model_file.lstat()
    except OSError as exc:
        raise WorkerError("incomplete_model", "model directory is missing model.bin", MODEL_ERROR) from exc
    if model_file.is_symlink() or not stat.S_ISREG(model_metadata.st_mode) or model_metadata.st_size <= 0:
        raise WorkerError("incomplete_model", "model.bin must be a non-empty regular file", MODEL_ERROR)

    config_path = path / "config.json"
    try:
        config_bytes = read_regular_file_bounded(config_path, 1024 * 1024, "model_config")
        config = json.loads(config_bytes)
    except WorkerError as exc:
        raise WorkerError(
            "invalid_model_config",
            "model config.json is unreadable, unsafe, or exceeds the 1 MiB limit",
            MODEL_ERROR,
        ) from exc
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise WorkerError("invalid_model_config", "model config.json is unreadable or invalid", MODEL_ERROR) from exc
    if not isinstance(config, dict):
        raise WorkerError("invalid_model_config", "model config.json must contain a JSON object", MODEL_ERROR)


def load_model(
    path: Path,
    threads: int,
    options: FasterWhisperOptionsV1,
) -> tuple[FasterWhisperModel, float]:
    validate_runtime_versions()
    validate_model_directory(path)
    try:
        # Patch the helper before importing/initializing model internals. This
        # converts tuples to the list[int] accepted by the CTranslate2 binding.
        install_faster_whisper_compatibility()
        from faster_whisper import WhisperModel
    except WorkerError:
        raise
    except Exception as exc:
        raise WorkerError(
            "runtime_unavailable",
            f"faster-whisper runtime cannot be initialized: {type(exc).__name__}",
            RUNTIME_ERROR,
        ) from exc

    started = perf_counter()
    try:
        model = WhisperModel(
            model_size_or_path=str(path),
            device="cpu",
            device_index=0,
            compute_type=options.compute_type,
            cpu_threads=threads,
            num_workers=1,
            local_files_only=True,
        )
    except Exception as exc:
        raise WorkerError(
            "model_load_failed",
            f"CTranslate2 model could not be loaded ({type(exc).__name__})",
            MODEL_ERROR,
        ) from exc
    return cast(FasterWhisperModel, model), perf_counter() - started
