"""Compatibility helpers for loading strictly validated worker options."""

from __future__ import annotations

from pathlib import Path

import orjson
from pydantic import ValidationError

from .errors import INPUT_ERROR, WorkerError
from .protocols.v1.models import FasterWhisperOptionsV1
from .secure_io import read_regular_file_bounded

MAX_OPTIONS_BYTES = 1024 * 1024


class WorkerOptions(FasterWhisperOptionsV1):
    """Strongly typed decoding options with bounded file/mapping loaders."""

    @classmethod
    def load(cls, path: Path | None) -> WorkerOptions:
        if path is None:
            return cls()
        try:
            raw = orjson.loads(read_regular_file_bounded(path, MAX_OPTIONS_BYTES, "options"))
        except WorkerError:
            raise
        except orjson.JSONDecodeError as exc:
            raise WorkerError("invalid_options", "options file is not valid JSON", INPUT_ERROR) from exc
        return cls.from_mapping(raw)

    @classmethod
    def from_mapping(cls, raw: object) -> WorkerOptions:
        if not isinstance(raw, dict):
            raise WorkerError("invalid_options", "options must be a JSON object", INPUT_ERROR)
        try:
            return cls.model_validate(raw)
        except ValidationError as exc:
            errors = exc.errors(include_url=False)
            unknown = [
                str(error["loc"][0])
                for error in errors
                if error["type"] == "extra_forbidden" and error.get("loc")
            ]
            if unknown:
                names = ", ".join(sorted(set(unknown)))
                raise WorkerError(
                    "unsupported_option", f"unsupported worker option(s): {names}", INPUT_ERROR
                ) from exc
            details = "; ".join(
                f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
                for error in errors[:8]
            )
            raise WorkerError("invalid_options", f"invalid worker options: {details}", INPUT_ERROR) from exc
