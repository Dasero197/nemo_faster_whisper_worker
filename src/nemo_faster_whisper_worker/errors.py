"""Stable worker failures and process exit codes."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class WorkerError(Exception):
    code: str
    message: str
    exit_code: int

    def __str__(self) -> str:
        return self.message


INTERNAL_ERROR = 1
USAGE_ERROR = 2
INPUT_ERROR = 10
MODEL_ERROR = 11
RUNTIME_ERROR = 12
TRANSCRIPTION_ERROR = 13
OUTPUT_ERROR = 14
COMPATIBILITY_ERROR = 15

UNSUPPORTED_PROTOCOL_ERROR = 16
