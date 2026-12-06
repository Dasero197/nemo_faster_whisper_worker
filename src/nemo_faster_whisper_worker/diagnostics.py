"""Machine-readable capabilities and runtime diagnostics."""

from __future__ import annotations

import importlib
import importlib.metadata
import platform
import sys

from . import __version__
from .compatibility import REQUIRED_VERSIONS, validate_runtime_versions
from .errors import COMPATIBILITY_ERROR, RUNTIME_ERROR, WorkerError
from .protocols import SUPPORTED_PROTOCOL_VERSIONS

PACKAGE_NAMES = tuple(REQUIRED_VERSIONS)


def capabilities() -> dict[str, object]:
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
        "packages": {name: _version(name) for name in PACKAGE_NAMES},
        "qualified_package_ranges": {
            name: {
                "minimum_inclusive": ".".join(map(str, minimum)),
                "maximum_exclusive": ".".join(map(str, maximum)),
            }
            for name, (minimum, maximum) in REQUIRED_VERSIONS.items()
        },
        "defaults": {"device": "cpu", "compute_type": "int8", "num_workers": 1},
        "features": [
            "transcribe",
            "whisper-json-output",
            "jsonl-progress-events",
            "cpu-int8",
            "runtime-compatibility-checks",
        ],
        "protocol_compatibility": "all published protocol versions listed above",
    }


def diagnostics() -> dict[str, object]:
    import_results: dict[str, object] = {}
    imports_ok = True
    for distribution_name in PACKAGE_NAMES:
        # ``imports`` describes Python import modules, not distribution names.
        # In particular, the PyPI distribution ``faster-whisper`` is imported
        # as ``faster_whisper``. Nemo validates this key during preflight.
        import_name = (
            "faster_whisper"
            if distribution_name == "faster-whisper"
            else distribution_name
        )
        try:
            imported = importlib.import_module(import_name)
            import_results[import_name] = {
                "ok": True,
                "version": getattr(imported, "__version__", _version(distribution_name)),
            }
        except Exception as exc:
            import_results[import_name] = {
                "ok": False,
                "error_type": type(exc).__name__,
            }
            imports_ok = False

    compatibility: dict[str, object] = {"ok": False, "issues": []}
    if imports_ok:
        try:
            versions = validate_runtime_versions()
            compatibility = {"ok": True, "versions": versions, "issues": []}
        except WorkerError as exc:
            compatibility = {"ok": False, "issues": [exc.message]}

    return {
        "ok": imports_ok and compatibility.get("ok") is True,
        "capabilities": capabilities(),
        "imports": import_results,
        "compatibility": compatibility,
    }


def diagnostics_exit_code(result: dict[str, object]) -> int:
    if result.get("ok") is True:
        return 0

    imports = result.get("imports")
    if not isinstance(imports, dict):
        return COMPATIBILITY_ERROR
    failures = [
        item for item in imports.values() if isinstance(item, dict) and item.get("ok") is False
    ]
    if failures and all(item.get("error_type") == "ModuleNotFoundError" for item in failures):
        return RUNTIME_ERROR
    compatibility = result.get("compatibility")
    if isinstance(compatibility, dict) and compatibility.get("issues"):
        return COMPATIBILITY_ERROR
    if failures and any(item.get("error_type") == "ModuleNotFoundError" for item in failures):
        return RUNTIME_ERROR
    return COMPATIBILITY_ERROR


def _version(distribution: str) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def _target_os() -> str:
    return {
        "Linux": "linux",
        "Windows": "windows",
        "Darwin": "macos",
    }.get(platform.system(), platform.system().lower())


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
