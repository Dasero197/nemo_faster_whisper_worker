#!/usr/bin/env python3
"""Assemble a non-distributable source-layout archive without a private runtime."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUPPORTED_TARGETS = {
    "linux-x86_64": ("Linux", {"x86_64", "amd64"}),
    "windows-x86_64": ("Windows", {"x86_64", "amd64"}),
    "macos-x86_64": ("Darwin", {"x86_64", "amd64"}),
    "macos-aarch64": ("Darwin", {"arm64", "aarch64"}),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=sorted(SUPPORTED_TARGETS), required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def reject_symlinks(root: Path) -> None:
    for path in root.rglob("*"):
        if path.is_symlink():
            raise SystemExit(f"source layout refuses symlinks: {path.relative_to(root)}")


def copy_source_tree(source: Path, destination: Path) -> None:
    if not source.is_dir():
        raise SystemExit(f"required source directory is missing: {source}")
    reject_symlinks(source)
    shutil.copytree(
        source,
        destination,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
    )


def main() -> int:
    args = parse_args()
    expected_os, expected_architectures = SUPPORTED_TARGETS[args.target]
    actual_os = platform.system()
    actual_arch = platform.machine().lower()
    if actual_os != expected_os or actual_arch not in expected_architectures:
        raise SystemExit(
            "layout-only archives are native-host artifacts; "
            f"expected {expected_os}/{sorted(expected_architectures)}, got {actual_os}/{actual_arch}"
        )

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project.get("version")
    if not isinstance(version, str) or not version or any(ch.isspace() for ch in version):
        raise SystemExit("pyproject.toml contains an invalid project version")
    entry_points = project.get("scripts")
    expected_entry_point = "nemo_faster_whisper_worker.cli:main"
    if not isinstance(entry_points, dict) or entry_points.get("nemo-faster-whisper-worker") != expected_entry_point:
        raise SystemExit("pyproject.toml does not declare the expected worker console entry point")

    version_source = ROOT / "src/nemo_faster_whisper_worker/__init__.py"
    source_text = version_source.read_text(encoding="utf-8")
    if f'__version__ = "{version}"' not in source_text and f"__version__ = '{version}'" not in source_text:
        raise SystemExit("pyproject.toml version and worker __version__ do not match")

    target_config = tomllib.loads((ROOT / "packaging/targets.toml").read_text(encoding="utf-8"))["targets"][args.target]
    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    root_name = f"nemo-faster-whisper-worker-layout-v{version}-{args.target}"

    with tempfile.TemporaryDirectory(prefix="nemo-fw-layout-") as temporary:
        staging = Path(temporary) / root_name
        (staging / "worker").mkdir(parents=True)
        (staging / "runtime").mkdir()
        if target_config["os"] == "windows":
            launcher_relative = "nemo-faster-whisper-worker.exe"
            (staging / "launcher-layout-only.txt").write_text(
                "The native Windows launcher is intentionally omitted from layout-only archives.\n",
                encoding="utf-8",
            )
        else:
            launcher_relative = "bin/nemo-faster-whisper-worker"
            (staging / "bin").mkdir()
            (staging / "bin/LAUNCHER_OMITTED_LAYOUT_ONLY.txt").write_text(
                "The native launcher is intentionally omitted from layout-only archives.\n",
                encoding="utf-8",
            )
        (staging / "runtime/PRIVATE_RUNTIME_OMITTED_LAYOUT_ONLY.txt").write_text(
            "No CPython runtime or third-party runtime packages are included.\n",
            encoding="utf-8",
        )

        copy_source_tree(ROOT / "src/nemo_faster_whisper_worker", staging / "worker/nemo_faster_whisper_worker")
        copy_source_tree(ROOT / "schemas", staging / "schemas")
        for filename in ("README.md", "NOTICE", "LICENSE", "pyproject.toml"):
            source = ROOT / filename
            if not source.is_file() or source.is_symlink():
                raise SystemExit(f"required non-symlink source file is missing: {filename}")
            shutil.copy2(source, staging / ("README.txt" if filename == "README.md" else filename))
        copy_source_tree(ROOT / "LICENSES", staging / "LICENSES")

        manifest = {
            "layout_schema_version": 1,
            "archive_kind": "nemo-faster-whisper-worker-layout-only",
            "distributable": False,
            "build_mode": "source-layout-only",
            "component": "nemo-faster-whisper-worker",
            "worker_version": version,
            "supported_protocol_versions": [1],
            "target": {
                "os": target_config["os"],
                "architecture": target_config["architecture"],
                "libc": target_config["libc"] or None,
            },
            "entry_point": {
                "command": "nemo-faster-whisper-worker",
                "python_callable": expected_entry_point,
                "source_path": "worker/nemo_faster_whisper_worker/cli.py",
            },
            "expected_release_layout": {
                "launcher_path": launcher_relative,
                "private_python_path": "runtime/python",
                "private_site_packages_path": "runtime/site-packages",
            },
            "included": {
                "worker_python_sources": True,
                "schemas": True,
                "licenses": True,
                "native_launcher": False,
                "private_cpython": False,
                "third_party_runtime_packages": False,
                "release_manifest": False,
            },
            "limitations": [
                "not installable by Nemo",
                "not a release bundle",
                "does not validate CPython relocation",
                "does not validate native runtime dependencies",
                "does not include faster-whisper or CTranslate2 wheels",
                "does not include a native launcher",
            ],
        }
        (staging / "manifest.layout.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        checksummed = sorted(path for path in staging.rglob("*") if path.is_file())
        checksums = "".join(
            f"{sha256(path)}  {path.relative_to(staging).as_posix()}\n" for path in checksummed
        )
        (staging / "SHA256SUMS").write_text(checksums, encoding="utf-8")

        archive_extension = target_config["archive"]
        archive_path = output_dir / f"{root_name}.{archive_extension}"
        if archive_extension == "zip":
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for path in sorted(staging.rglob("*")):
                    if path.is_file():
                        archive.write(path, (Path(root_name) / path.relative_to(staging)).as_posix())
        else:
            with tarfile.open(archive_path, "w:gz", dereference=False) as archive:
                archive.add(staging, arcname=root_name, recursive=True)

    print(f"created non-distributable layout archive {archive_path} ({sha256(archive_path)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
