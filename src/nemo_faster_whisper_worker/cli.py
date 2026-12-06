"""Command-line entry point with bounded input and explicit protocol negotiation."""

from __future__ import annotations

import argparse
import logging
import sys
import traceback
import uuid
from pathlib import Path

import orjson
from pydantic import ValidationError

from .arguments import build_parser
from .diagnostics import capabilities, diagnostics, diagnostics_exit_code
from .errors import (
    COMPATIBILITY_ERROR,
    INPUT_ERROR,
    INTERNAL_ERROR,
    UNSUPPORTED_PROTOCOL_ERROR,
    USAGE_ERROR,
    WorkerError,
)
from .events import EventEmitter
from .internal import TranscriptionJob
from .logging_config import configure_logging
from .protocols import get_protocol
from .protocols.errors import UnsupportedProtocolError
from .runtime_paths import configure_private_runtime
from .secure_io import read_regular_file_bounded
from .transcriber import transcribe

LOGGER = logging.getLogger(__name__)
MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_OPTIONS_BYTES = 1024 * 1024


def _read_json_file(path: Path, maximum_bytes: int, label: str) -> object:
    try:
        return orjson.loads(read_regular_file_bounded(path, maximum_bytes, label))
    except orjson.JSONDecodeError as exc:
        raise WorkerError(f"invalid_{label}", f"{label} file is not valid JSON", INPUT_ERROR) from exc


def _read_request(path: Path | None, args: argparse.Namespace) -> object:
    if path is not None:
        if str(path) == "-":
            raw_bytes = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
            if len(raw_bytes) > MAX_REQUEST_BYTES:
                raise WorkerError("invalid_request", "request JSON exceeds the size limit", INPUT_ERROR)
            try:
                return orjson.loads(raw_bytes)
            except orjson.JSONDecodeError as exc:
                raise WorkerError("invalid_request", "startup request is not valid JSON", INPUT_ERROR) from exc
        return _read_json_file(path, MAX_REQUEST_BYTES, "request")

    # Compatibility adapter for Nemo builds using whisper-cli's argument shape.
    missing = [
        name
        for name in ("output_file", "threads", "language", "model", "file")
        if getattr(args, name) is None
    ]
    if missing or not args.output_json:
        raise WorkerError(
            "invalid_request",
            "transcription requires --request-json or the complete legacy whisper-cli argument set",
            USAGE_ERROR,
        )
    if not args.no_gpu or not args.no_prints:
        raise WorkerError("invalid_request", "legacy invocation requires --no-gpu and --no-prints", USAGE_ERROR)
    options: object = {}
    if args.options_json is not None:
        options = _read_json_file(args.options_json, MAX_OPTIONS_BYTES, "options")
    return {
        "protocol_version": args.protocol_version,
        "request_id": args.request_id or str(uuid.uuid4()),
        "audio_path": str(args.file),
        "model_path": str(args.model),
        "output_prefix": str(args.output_file),
        "threads": args.threads,
        "language": args.language,
        "initial_prompt": args.prompt,
        "options": options,
        "emit_progress": bool(args.print_progress),
    }


def _log_exception_frames(message: str, error: BaseException) -> None:
    """Log stack frames without exception reprs that may contain huge native buffers."""
    frames = "".join(traceback.format_tb(error.__traceback__))
    if frames:
        LOGGER.error("%s (cause=%s)\nException stack frames:\n%s", message, type(error).__name__, frames.rstrip())
    else:
        LOGGER.error("%s (cause=%s)", message, type(error).__name__)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except ValueError as exc:
        print(f"error[usage]: {type(exc).__name__}", file=sys.stderr)
        return USAGE_ERROR

    try:
        configure_logging(args.log_level)
    except (OSError, ValueError) as exc:
        print(f"error[internal_error]: cannot initialize worker file logging ({type(exc).__name__})", file=sys.stderr)
        return INTERNAL_ERROR

    try:
        configure_private_runtime()
    except OSError as exc:
        _log_exception_frames("Could not configure the private native runtime", exc)
        print("error[native_environment_incompatible]: private native runtime is unavailable", file=sys.stderr)
        return COMPATIBILITY_ERROR
    except Exception as exc:
        _log_exception_frames("Unexpected failure while configuring the private runtime", exc)
        print(f"error[internal_error]: {type(exc).__name__}", file=sys.stderr)
        return INTERNAL_ERROR

    if args.capabilities:
        if not args.json:
            print("--capabilities requires --json", file=sys.stderr)
            return USAGE_ERROR
        sys.stdout.buffer.write(orjson.dumps(capabilities()) + b"\n")
        return 0
    if args.diagnostics:
        if not args.json:
            print("--diagnostics requires --json", file=sys.stderr)
            return USAGE_ERROR
        result = diagnostics()
        sys.stdout.buffer.write(orjson.dumps(result) + b"\n")
        return diagnostics_exit_code(result)

    if args.protocol_version is None and args.request_json is None and args.output_json:
        args.protocol_version = 1
    if args.protocol_version is None:
        print("error: transcription requires --protocol-version", file=sys.stderr)
        return USAGE_ERROR
    try:
        protocol = get_protocol(args.protocol_version)
    except UnsupportedProtocolError as exc:
        print(f"error[unsupported_protocol]: {exc}", file=sys.stderr)
        return UNSUPPORTED_PROTOCOL_ERROR

    request: TranscriptionJob | None = None
    emitter: EventEmitter | None = None
    try:
        raw_request = _read_request(args.request_json, args)
        request = protocol.ingest_request(raw_request)
        if request.protocol_version != args.protocol_version:
            raise WorkerError(
                "protocol_version_mismatch",
                "--protocol-version does not match request.protocol_version",
                INPUT_ERROR,
            )
        emitter = EventEmitter(
            enabled=request.emit_progress,
            request_id=request.request_id,
            protocol_version=args.protocol_version,
        )
        transcribe(request, emitter)
        return 0
    except WorkerError as exc:
        _emit_failure(request, emitter, exc.code)
        cause = exc.__cause__
        if cause is not None:
            _log_exception_frames(f"Worker operation failed [{exc.code}]: {exc.message}", cause)
        else:
            LOGGER.error("Worker operation failed [%s]: %s", exc.code, exc.message)
        print(f"error[{exc.code}]: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except (OSError, ValidationError, ValueError) as exc:
        _emit_failure(request, emitter, "invalid_request")
        _log_exception_frames("Invalid worker request", exc)
        print(f"error[invalid_request]: {type(exc).__name__}", file=sys.stderr)
        return INPUT_ERROR
    except Exception as exc:
        _emit_failure(request, emitter, "internal_error")
        _log_exception_frames("Unexpected worker failure", exc)
        print(f"error[internal_error]: {type(exc).__name__}", file=sys.stderr)
        return INTERNAL_ERROR


def _emit_failure(
    request: TranscriptionJob | None,
    emitter: EventEmitter | None,
    code: str,
) -> None:
    if emitter is None or request is None or not request.emit_progress:
        return
    try:
        emitter.emit(
            "failed",
            {"code": code, "message": "worker execution failed; details are available on stderr"},
        )
    except Exception as exc:
        _log_exception_frames("Could not emit worker failure event", exc)
