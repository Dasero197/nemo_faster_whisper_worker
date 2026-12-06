"""Atomic writer for the whisper.cpp JSON subset consumed by Nemo."""

from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path
from typing import BinaryIO, Callable, Iterable, Protocol

import orjson

from .errors import OUTPUT_ERROR, WorkerError
from .protocols import get_protocol

MAX_JSON_BYTES = 64 * 1024 * 1024
MAX_SEGMENTS = 250_000


class WhisperSegmentLike(Protocol):
    start: float
    end: float
    text: str


class BoundedWriter:
    def __init__(self, stream: BinaryIO, limit: int = MAX_JSON_BYTES) -> None:
        self.stream = stream
        self.limit = limit
        self.written = 0

    def write(self, data: bytes) -> None:
        next_size = self.written + len(data)
        if next_size > self.limit:
            raise WorkerError("result_too_large", f"Whisper JSON exceeds {self.limit} bytes", OUTPUT_ERROR)
        written = self.stream.write(data)
        if written != len(data):
            raise WorkerError("output_write_failed", "short write while writing Whisper JSON", OUTPUT_ERROR)
        self.written = next_size


def output_path_from_prefix(prefix: Path) -> Path:
    # Deliberate string concatenation: a prefix may itself contain dots.
    return Path(f"{prefix}.json")


def _timestamp(milliseconds: int) -> str:
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def _offset(seconds: object, *, end: bool = False) -> int:
    if (
        isinstance(seconds, bool)
        or not isinstance(seconds, (int, float))
        or seconds < 0
        or not math.isfinite(seconds)
    ):
        raise WorkerError(
            "invalid_segment_timestamp",
            "faster-whisper returned a non-finite or negative timestamp",
            OUTPUT_ERROR,
        )
    milliseconds = seconds * 1000
    return int(milliseconds + 0.999999999) if end else int(milliseconds)


def write_whisper_json(
    prefix: Path,
    language: str | None,
    segments: Iterable[WhisperSegmentLike],
    on_segment: Callable[[int, float], None],
    on_result_writing: Callable[[], None] | None = None,
    protocol_version: int = 1,
) -> tuple[Path, int]:
    target = output_path_from_prefix(prefix)
    parent = target.parent if str(target.parent) not in ("", ".") else Path(".")
    if not parent.is_dir():
        raise WorkerError("output_directory_missing", "output parent directory does not exist", OUTPUT_ERROR)
    if target.exists() or target.is_symlink():
        raise WorkerError("output_exists", f"refusing to overwrite existing output: {target}", OUTPUT_ERROR)

    protocol = get_protocol(protocol_version)
    validated_metadata = protocol.ingest_metadata({"language": language}).model_dump(mode="json")
    temporary_name: str | None = None
    count = 0
    previous_start_ms = 0
    try:
        with tempfile.NamedTemporaryFile(
            mode="w+b",
            prefix=".nemo-whisper-",
            suffix=".tmp",
            dir=parent,
            delete=False,
        ) as temporary:
            temporary_name = temporary.name
            writer = BoundedWriter(temporary)
            writer.write(
                orjson.dumps({"protocol_version": protocol_version, "result": validated_metadata})[:-1]
            )
            writer.write(b',"transcription":[')
            for segment in segments:
                count += 1
                if count > MAX_SEGMENTS:
                    raise WorkerError(
                        "segment_limit_exceeded",
                        f"transcription exceeds {MAX_SEGMENTS} segments",
                        OUTPUT_ERROR,
                    )
                start_ms = _offset(segment.start)
                end_ms = _offset(segment.end, end=True)
                if end_ms <= start_ms:
                    raise WorkerError(
                        "invalid_segment_timestamp",
                        "faster-whisper returned a segment with end <= start",
                        OUTPUT_ERROR,
                    )
                if count > 1 and start_ms < previous_start_ms:
                    raise WorkerError(
                        "out_of_order_segment",
                        "faster-whisper returned segments out of chronological order",
                        OUTPUT_ERROR,
                    )
                previous_start_ms = start_ms
                if not isinstance(segment.text, str):
                    raise WorkerError(
                        "invalid_segment_text",
                        "faster-whisper returned a non-string segment text",
                        OUTPUT_ERROR,
                    )
                raw_item = {
                    "timestamps": {"from": _timestamp(start_ms), "to": _timestamp(end_ms)},
                    "offsets": {"from": start_ms, "to": end_ms},
                    "text": segment.text,
                }
                item = protocol.ingest_segment(raw_item).model_dump(mode="json", by_alias=True)
                if count > 1:
                    writer.write(b",")
                writer.write(orjson.dumps(item))
                on_segment(count, segment.end)
            if on_result_writing is not None:
                on_result_writing()
            writer.write(b"]}")
            temporary.flush()
            os.fsync(temporary.fileno())
        # Atomic no-overwrite commit: temporary and target are in the same directory.
        try:
            os.link(temporary_name, target)
        except FileExistsError as exc:
            raise WorkerError(
                "output_exists", f"refusing to overwrite existing output: {target}", OUTPUT_ERROR
            ) from exc
        os.unlink(temporary_name)
        temporary_name = None
        try:
            directory_fd = os.open(parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            # Directory fsync is not supported on every filesystem/platform.
            pass
        return target, count
    except WorkerError:
        raise
    except OSError as exc:
        raise WorkerError("output_write_failed", f"could not write Whisper JSON ({type(exc).__name__})", OUTPUT_ERROR) from exc
    finally:
        if temporary_name is not None:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
