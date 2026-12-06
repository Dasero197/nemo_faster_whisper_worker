"""Strict CLI parser for service commands and versioned transcription requests."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from . import __version__


class StrictArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ValueError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = StrictArgumentParser(prog="nemo-faster-whisper-worker", allow_abbrev=False)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--capabilities", action="store_true")
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--json", action="store_true", help="emit JSON for service commands")
    parser.add_argument(
        "--log-level",
        type=str.upper,
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        default=os.environ.get("NEMO_FASTER_WHISPER_LOG_LEVEL", "INFO").upper(),
        help="stderr log verbosity (also configurable with NEMO_FASTER_WHISPER_LOG_LEVEL)",
    )
    parser.add_argument(
        "--protocol-version",
        type=int,
        help="Nemo wire protocol requested for this transcription",
    )
    parser.add_argument(
        "--request-json",
        type=Path,
        help="versioned startup request JSON; use '-' to read it from stdin",
    )
    # Legacy whisper-cli-compatible arguments remain as an input adapter for
    # existing Nemo builds; they are normalized into the selected protocol.
    parser.add_argument("--no-gpu", action="store_true", help="V1 is CPU-only")
    parser.add_argument("--no-prints", action="store_true", help="disable interactive output")
    parser.add_argument("--print-progress", action="store_true", help="emit JSONL protocol events on stdout")
    parser.add_argument("--request-id", help="Nemo-generated correlation identifier")
    parser.add_argument("--output-json", action="store_true")
    parser.add_argument("--output-file", type=Path, help="output prefix; worker appends .json")
    parser.add_argument("--threads", type=int)
    parser.add_argument("--language")
    parser.add_argument("--prompt")
    parser.add_argument("--model", type=Path)
    parser.add_argument("--file", type=Path)
    parser.add_argument("--options-json", type=Path)
    return parser
