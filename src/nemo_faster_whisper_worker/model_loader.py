"""Load only a local CTranslate2 model shipped/managed by Nemo."""

from __future__ import annotations

from pathlib import Path
from time import perf_counter
from typing import Any

from .errors import MODEL_ERROR, RUNTIME_ERROR, WorkerError
from .options import WorkerOptions


def validate_model_directory(path: Path) -> None:
    try:
        info = path.lstat()
    except OSError as exc:
        raise WorkerError("model_unavailable", f"model directory is unavailable: {exc}", MODEL_ERROR) from exc
    if path.is_symlink() or not path.is_dir():
        raise WorkerError("invalid_model", "--model must reference a real CTranslate2 directory", MODEL_ERROR)
    required = ("config.json", "model.bin")
    missing = [name for name in required if not (path / name).is_file() or (path / name).is_symlink()]
    if missing:
        raise WorkerError("incomplete_model", f"model directory is missing: {', '.join(missing)}", MODEL_ERROR)
    if info.st_mode == 0:
        raise WorkerError("invalid_model", "model directory is not accessible", MODEL_ERROR)


def load_model(path: Path, threads: int, options: WorkerOptions) -> tuple[Any, float]:
    validate_model_directory(path)
    try:
        from faster_whisper import WhisperModel
    except Exception as exc:
        raise WorkerError("runtime_unavailable", f"faster-whisper cannot be imported: {exc}", RUNTIME_ERROR) from exc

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
        raise WorkerError("model_load_failed", f"CTranslate2 model could not be loaded: {exc}", MODEL_ERROR) from exc
    return model, perf_counter() - started
