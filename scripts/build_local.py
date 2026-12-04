#!/usr/bin/env python3
"""Build and smoke-test a relocatable worker bundle on its native target OS."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {
    ("Linux", "x86_64"): "linux-x86_64",
    ("Windows", "x86_64"): "windows-x86_64",
    ("Darwin", "x86_64"): "macos-x86_64",
    ("Darwin", "arm64"): "macos-aarch64",
    ("Darwin", "aarch64"): "macos-aarch64",
}


def run(command: list[str], *, label: str) -> None:
    print(f"\n==> {label}", flush=True)
    print("$ " + " ".join(command), flush=True)
    completed = subprocess.run(command, cwd=ROOT, check=False)
    if completed.returncode:
        raise SystemExit(completed.returncode)


def find_runtime_python(runtime: Path, target: str) -> Path:
    candidates = (
        [runtime / "python.exe"]
        if target == "windows-x86_64"
        else [
            runtime / "bin/python3",
            *sorted(runtime.glob("bin/python3.*"), reverse=True),
            runtime / "bin/python",
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise SystemExit(f"private CPython executable not found in {runtime}")


def default_target() -> str:
    machine = platform.machine().lower()
    machine = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    target = TARGETS.get((platform.system(), machine))
    if target is None:
        raise SystemExit(
            f"unsupported build host: {platform.system()} {machine}; "
            "build only on one of the four native release targets"
        )
    return target


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=sorted(set(TARGETS.values())), default=None)
    parser.add_argument(
        "--layout-only",
        action="store_true",
        help="assemble and verify a non-distributable source layout without CPython, wheels or the native launcher",
    )
    parser.add_argument(
        "--python-runtime",
        type=Path,
        default=os.environ.get("NEMO_WORKER_PYTHON_RUNTIME"),
        help="extracted python-build-standalone runtime (or NEMO_WORKER_PYTHON_RUNTIME)",
    )
    parser.add_argument("--runtime-version", default=os.environ.get("NEMO_WORKER_RUNTIME_VERSION"))
    parser.add_argument(
        "--runtime-revision",
        default=os.environ.get("NEMO_WORKER_RUNTIME_REVISION", "local-development"),
    )
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    target = args.target or default_target()
    expected = default_target()
    if target != expected:
        raise SystemExit(f"cross-building is not supported: this host can only build {expected}")

    if args.layout_only:
        output_dir = args.output_dir.expanduser().resolve() / "layout-only"
        run(
            [
                sys.executable,
                "packaging/build_layout.py",
                "--target",
                target,
                "--output-dir",
                str(output_dir),
            ],
            label="Assemble a non-distributable worker source layout (no private Python runtime)",
        )
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        targets = tomllib.loads((ROOT / "packaging/targets.toml").read_text(encoding="utf-8"))
        extension = targets["targets"][target]["archive"]
        archive = output_dir / f"nemo-faster-whisper-worker-layout-v{project['version']}-{target}.{extension}"
        if not archive.is_file():
            raise SystemExit(f"layout build completed but expected archive was not produced: {archive}")
        run(
            [sys.executable, "packaging/verify_layout.py", str(archive)],
            label="Verify layout-only archive, source files and complete checksums",
        )
        print(f"\nLayout-only archive verified (NOT distributable): {archive}", flush=True)
        return 0

    if not (ROOT / "uv.lock").is_file():
        raise SystemExit("uv.lock is required; run ./scripts/setup-dev.sh and commit the reviewed lockfile")
    if args.python_runtime is None:
        raise SystemExit(
            "--python-runtime is required; provide an extracted, target-native "
            "python-build-standalone directory"
        )

    runtime_dir = args.python_runtime.expanduser().resolve()
    runtime_python = find_runtime_python(runtime_dir, target)
    probe = subprocess.run(
        [str(runtime_python), "--version"],
        check=False,
        capture_output=True,
        text=True,
    )
    if probe.returncode:
        raise SystemExit(f"private CPython runtime failed its startup probe: {probe.stderr.strip()}")
    detected_version = (probe.stdout or probe.stderr).strip().removeprefix("Python ")
    runtime_version = args.runtime_version or detected_version
    if runtime_version != detected_version:
        raise SystemExit(
            f"runtime version mismatch: requested {runtime_version}, runtime reports {detected_version}"
        )
    if not args.runtime_revision.strip():
        raise SystemExit("runtime revision must not be empty")

    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("uv was not found on PATH")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="nemo-fw-local-build-") as temporary:
        temporary_root = Path(temporary)
        requirements = temporary_root / "runtime-requirements.txt"
        site_packages = temporary_root / "site-packages"
        site_packages.mkdir()

        run(
            [
                uv,
                "export",
                "--locked",
                "--no-dev",
                "--no-emit-project",
                "--format",
                "requirements.txt",
                "--output-file",
                str(requirements),
            ],
            label="Export exact runtime requirements from uv.lock",
        )
        run(
            [
                uv,
                "pip",
                "install",
                "--python",
                str(runtime_python),
                "--target",
                str(site_packages),
                "--require-hashes",
                "--no-deps",
                "--requirements",
                str(requirements),
            ],
            label="Install locked wheels into the private target runtime",
        )
        run(
            [
                sys.executable,
                "packaging/build.py",
                "--target",
                target,
                "--python-runtime",
                str(runtime_dir),
                "--site-packages",
                str(site_packages),
                "--runtime-version",
                runtime_version,
                "--runtime-revision",
                args.runtime_revision,
                "--output-dir",
                str(args.output_dir.resolve()),
            ],
            label="Assemble native worker archive",
        )

    targets = tomllib.loads((ROOT / "packaging/targets.toml").read_text(encoding="utf-8"))
    archive_extension = targets["targets"][target]["archive"]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    archive = args.output_dir / (
        f"nemo-faster-whisper-worker-v{project['version']}-{target}.{archive_extension}"
    )
    if not archive.is_file():
        raise SystemExit(f"packaging completed but expected archive was not produced: {archive}")
    run(
        [sys.executable, "packaging/verify_bundle.py", str(archive)],
        label="Verify archive paths, manifest, schemas and checksums",
    )
    run(
        [sys.executable, "packaging/smoke_bundle.py", str(archive)],
        label="Smoke-test the extracted bundle from an unrelated working directory",
    )
    print(f"\nLocal bundle qualified: {archive}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
