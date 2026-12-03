"""Machine-readable capabilities and runtime diagnostics."""

from __future__ import annotations

import importlib.metadata
import platform
import sys
from typing import Any

from . import __version__
from .protocols import SUPPORTED_PROTOCOL_VERSIONS


def capabilities() -> dict[str, Any]:
    return {
        "manifest_schema_version": 1,
        "component": "nemo-faster-whisper-worker",
        "worker_version": __version__,
        "supported_protocol_versions": list(SUPPORTED_PROTOCOL_VERSIONS),
        "target": {
            "os": _target_os(),
            "architecture": _target_architecture(),
            "libc": _libc_name(),
            "minimum_os": None,
        },
        "runtime": {
            "implementation": sys.implementation.name,
            "version": platform.python_version(),
        },
        "packages": {
            name: _version(name)
            for name in ("faster-whisper", "ctranslate2", "av", "orjson", "pydantic")
        },
        "defaults": {"device": "cpu", "compute_type": "int8"},
        "features": ["transcribe", "whisper-json-output", "jsonl-progress-events", "cpu-int8"],
        "protocol_compatibility": "all published protocol versions listed above",
    }


def diagnostics() -> dict[str, Any]:
    result: dict[str, Any] = {"ok": True, "capabilities": capabilities(), "imports": {}}
    for module in ("faster_whisper", "ctranslate2", "av", "orjson", "pydantic"):
        try:
            imported = __import__(module)
            result["imports"][module] = {"ok": True, "version": getattr(imported, "__version__", None)}
        except Exception as exc:
            result["imports"][module] = {"ok": False, "error": str(exc)}
            result["ok"] = False
    return result


def _version(distribution: str) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def _target_os() -> str:
    return {"Linux": "linux", "Windows": "windows", "Darwin": "macos"}.get(platform.system(), platform.system().lower())


def _target_architecture() -> str:
    machine = platform.machine().lower()
    if machine in {"amd64", "x86_64"}:
        return "x86_64"
    if machine in {"arm64", "aarch64"}:
        return "arm64"
    return machine


def _libc_name() -> str | None:
    if platform.system() != "Linux":
        return None
    libc, _ = platform.libc_ver()
    return "glibc" if libc.lower() == "glibc" else libc.lower() or None
