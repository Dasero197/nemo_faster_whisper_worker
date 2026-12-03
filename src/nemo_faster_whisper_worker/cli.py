"""Command-line entry point with explicit wire-protocol negotiation."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

import orjson
from pydantic import ValidationError

from .arguments import build_parser
from .diagnostics import capabilities, diagnostics
from .errors import (
    INPUT_ERROR,
    UNSUPPORTED_PROTOCOL_ERROR,
    USAGE_ERROR,
    WorkerError,
)
from .events import EventEmitter
from .internal import TranscriptionJob
from .protocols import get_protocol
from .protocols.errors import UnsupportedProtocolError
from .runtime_paths import configure_private_runtime
from .transcriber import transcribe


def _read_request(path: Path | None, args: Any) -> object:
    if path is not None:
        raw_bytes = sys.stdin.buffer.read() if str(path) == "-" else path.read_bytes()
        try:
            return orjson.loads(raw_bytes)
        except orjson.JSONDecodeError as exc:
            raise WorkerError("invalid_request", f"startup request is not valid JSON: {exc}", INPUT_ERROR) from exc

    # Compatibility adapter for Nemo versions using the original whisper-cli
    # argument shape. All execution still enters the selected versioned parser.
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
    if args.options_json is None:
        options: dict[str, Any] = {}
    else:
        options = orjson.loads(args.options_json.read_bytes())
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


def main(argv: list[str] | None = None) -> int:
    configure_private_runtime()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return USAGE_ERROR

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
        return 0 if result["ok"] else 15

    if args.protocol_version is None and args.request_json is None and args.output_json:
        # Compatibility bootstrap: the pre-request-json CLI shape maps to v1.
        args.protocol_version = 1
    if args.protocol_version is None:
        print("error: transcription requires --protocol-version", file=sys.stderr)
        return USAGE_ERROR
    try:
        protocol = get_protocol(args.protocol_version)
    except UnsupportedProtocolError as exc:
        print(f"error[unsupported_protocol]: {exc}", file=sys.stderr)
        return UNSUPPORTED_PROTOCOL_ERROR

    try:
        raw_request = _read_request(args.request_json, args)
        request: TranscriptionJob = protocol.ingest_request(raw_request)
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
        _emit_failure(locals().get("request"), locals().get("emitter"), exc.code)
        print(f"error[{exc.code}]: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except (OSError, ValidationError, ValueError) as exc:
        _emit_failure(locals().get("request"), locals().get("emitter"), "invalid_request")
        print(f"error[invalid_request]: {exc}", file=sys.stderr)
        return INPUT_ERROR
    except Exception as exc:
        _emit_failure(locals().get("request"), locals().get("emitter"), "internal_error")
        print(f"error[internal_error]: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


def _emit_failure(request: Any, emitter: Any, code: str) -> None:
    if emitter is None or request is None or not getattr(request, "emit_progress", False):
        return
    try:
        emitter.emit(
            "failed",
            {"code": code, "message": "worker execution failed; details are available on stderr"},
        )
    except Exception:
        pass
