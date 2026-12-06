"""Small bounded file-reading primitives for untrusted CLI paths."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from .errors import INPUT_ERROR, WorkerError


def _is_reparse_point(metadata: os.stat_result) -> bool:
    reparse_point = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    attributes = getattr(metadata, "st_file_attributes", 0)
    return bool(reparse_point and attributes & reparse_point)


def _require_regular_non_link(metadata: os.stat_result, label: str) -> None:
    if stat.S_ISLNK(metadata.st_mode) or _is_reparse_point(metadata) or not stat.S_ISREG(metadata.st_mode):
        raise WorkerError(
            f"invalid_{label}",
            f"{label} path must be a regular non-link file",
            INPUT_ERROR,
        )


def read_regular_file_bounded(path: Path, maximum_bytes: int, label: str) -> bytes:
    """Read a regular file without following a final-component link.

    O_NOFOLLOW provides an atomic final-component check on POSIX. On platforms
    without it (notably Windows), lstat/fstat identity checks before and after
    opening reject reparse points and path swaps before any bytes are read.
    """
    if maximum_bytes < 0:
        raise ValueError("maximum_bytes must be non-negative")

    descriptor = -1
    try:
        before = path.lstat()
        _require_regular_non_link(before, label)

        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        flags |= getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        descriptor = os.open(path, flags)
        opened = os.fstat(descriptor)
        _require_regular_non_link(opened, label)

        after = path.lstat()
        _require_regular_non_link(after, label)
        if not os.path.samestat(before, opened) or not os.path.samestat(after, opened):
            raise WorkerError(
                f"invalid_{label}", f"{label} changed while it was being opened", INPUT_ERROR
            )

        if opened.st_size > maximum_bytes:
            raise WorkerError(
                f"invalid_{label}", f"{label} exceeds {maximum_bytes} bytes", INPUT_ERROR
            )
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1
            contents = stream.read(maximum_bytes + 1)
        if len(contents) > maximum_bytes:
            raise WorkerError(
                f"invalid_{label}", f"{label} exceeds {maximum_bytes} bytes", INPUT_ERROR
            )
        return contents
    except WorkerError:
        raise
    except OSError as exc:
        raise WorkerError(
            f"invalid_{label}", f"cannot read {label} file ({type(exc).__name__})", INPUT_ERROR
        ) from exc
    finally:
        if descriptor >= 0:
            os.close(descriptor)
