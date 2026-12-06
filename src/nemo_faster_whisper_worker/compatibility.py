"""Runtime compatibility checks and narrow upstream API adapters."""

from __future__ import annotations

import importlib
import importlib.metadata
import re
from functools import wraps
from types import ModuleType
from typing import Callable, TypeVar, cast

from .errors import COMPATIBILITY_ERROR, RUNTIME_ERROR, WorkerError

VersionTuple = tuple[int, int, int]
TokenFunction = TypeVar("TokenFunction", bound=Callable[..., object])

# faster-whisper 1.2.1 still calls av.open(..., metadata_errors="ignore").
# PyAV 19 removed that keyword; the compatible range is therefore <19.
REQUIRED_VERSIONS: dict[str, tuple[VersionTuple, VersionTuple]] = {
    "faster-whisper": ((1, 2, 1), (2, 0, 0)),
    "ctranslate2": ((4, 9, 2), (5, 0, 0)),
    "av": ((18, 1, 1), (19, 0, 0)),
    "orjson": ((3, 13, 0), (4, 0, 0)),
    "pydantic": ((2, 14, 4), (3, 0, 0)),
}


class RuntimePackageVersionError(RuntimeError):
    """Installed runtime package version is outside the qualified range."""


def _parse_stable_version(value: str) -> VersionTuple:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", value)
    if match is None:
        raise ValueError(f"expected a stable semantic version, got {value!r}")
    return cast(VersionTuple, tuple(int(part) for part in match.groups()))


def installed_package_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    for distribution in REQUIRED_VERSIONS:
        try:
            versions[distribution] = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError as exc:
            raise WorkerError(
                "runtime_dependency_missing",
                f"required runtime dependency is missing: {distribution}",
                RUNTIME_ERROR,
            ) from exc
    return versions


def validate_runtime_versions(versions: dict[str, str] | None = None) -> dict[str, str]:
    """Fail before model loading when the bundled dependency set is unqualified."""
    installed = versions if versions is not None else installed_package_versions()
    issues: list[str] = []
    for distribution, (minimum, exclusive_maximum) in REQUIRED_VERSIONS.items():
        raw_version = installed.get(distribution)
        if raw_version is None:
            issues.append(f"{distribution} is not installed")
            continue
        try:
            parsed = _parse_stable_version(raw_version)
        except ValueError:
            issues.append(f"{distribution} has an unsupported version format")
            continue
        if not minimum <= parsed < exclusive_maximum:
            issues.append(
                f"{distribution} {raw_version} is outside the qualified range "
                f">={'.'.join(map(str, minimum))},<{'.'.join(map(str, exclusive_maximum))}"
            )
    if issues:
        raise WorkerError(
            "runtime_incompatible",
            "; ".join(issues),
            COMPATIBILITY_ERROR,
        )
    return installed


def _normalize_suppressed_tokens(function: TokenFunction) -> TokenFunction:
    """Convert faster-whisper's tuple to the list required by CTranslate2 pybind."""
    if getattr(function, "__nemo_returns_list_tokens__", False):
        return function

    @wraps(function)
    def wrapped(*args: object, **kwargs: object) -> object:
        result = function(*args, **kwargs)
        if result is None:
            return None
        if isinstance(result, tuple):
            normalized: object = list(result)
        else:
            normalized = result
        if not isinstance(normalized, list):
            raise TypeError("faster-whisper suppressed-token helper must return a list or tuple")
        if any(type(token) is not int for token in normalized):
            raise TypeError("faster-whisper suppressed-token values must be integers")
        return normalized

    setattr(wrapped, "__nemo_returns_list_tokens__", True)
    return cast(TokenFunction, wrapped)


def install_faster_whisper_compatibility() -> None:
    """Install the narrow compatibility fix before the first model is loaded."""
    module: ModuleType = importlib.import_module("faster_whisper.transcribe")
    original = getattr(module, "get_suppressed_tokens", None)
    if not callable(original):
        raise WorkerError(
            "faster_whisper_api_incompatible",
            "faster-whisper does not expose the expected suppressed-token helper",
            COMPATIBILITY_ERROR,
        )
    setattr(module, "get_suppressed_tokens", _normalize_suppressed_tokens(original))
