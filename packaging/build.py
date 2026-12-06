#!/usr/bin/env python3
"""Assemble a relocatable worker archive from a qualified private runtime."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
import zipfile
from email.parser import Parser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Legacy Core Metadata classifiers do not always populate the License field.
# Keep this mapping narrow and backed by a vendored SPDX license text.
LICENSE_CLASSIFIER_TO_SPDX = {
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True, choices=("linux-x86_64", "windows-x86_64", "macos-x86_64", "macos-aarch64"))
    parser.add_argument("--python-runtime", type=Path, required=True, help="extracted python-build-standalone CPython directory")
    parser.add_argument("--site-packages", type=Path, required=True, help="site-packages provisioned from the committed uv.lock")
    parser.add_argument("--runtime-version", required=True)
    parser.add_argument("--runtime-revision", required=True)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--minimum-os", default="")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def copy_distribution_licenses(site_packages: Path, license_root: Path) -> None:
    """Copy the license material shipped in every installed wheel's dist-info."""
    license_root.mkdir(parents=True, exist_ok=True)
    records = []
    for metadata_path in sorted(site_packages.glob("*.dist-info/METADATA")):
        metadata = Parser().parsestr(metadata_path.read_text(errors="replace"))
        dist_info = metadata_path.parent
        destination = license_root / dist_info.name
        copied: list[str] = []
        candidates = []
        for pattern in ("LICENSE*", "COPYING*", "NOTICE*"):
            candidates.extend(path for path in dist_info.glob(pattern) if path.is_file())
        # PEP 639 uses ``licenses/``. Some older wheel producers/installers
        # still use ``license_files/``; accept both layouts.
        for directory_name in ("licenses", "license_files"):
            directory = dist_info / directory_name
            if directory.is_dir():
                candidates.extend(path for path in directory.rglob("*") if path.is_file())
        for source in sorted(set(candidates)):
            destination.mkdir(parents=True, exist_ok=True)
            relative = source.relative_to(dist_info)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied.append(target.relative_to(license_root).as_posix())
        license_value = metadata.get("License-Expression") or metadata.get("License") or "UNKNOWN"
        if not license_value or license_value.strip().upper() == "UNKNOWN":
            for classifier in metadata.get_all("Classifier", []):
                mapped_license = LICENSE_CLASSIFIER_TO_SPDX.get(classifier)
                if mapped_license:
                    license_value = mapped_license
                    break
        # tokenizers 0.23.3 declares the Apache Software License classifier,
        # but its wheel metadata contains neither a License field nor a
        # license file in .dist-info. Include the canonical SPDX text instead
        # of silently emitting an unknown/empty third-party notice.
        if license_value == "Apache-2.0" and not copied:
            fallback = ROOT / "LICENSES" / "spdx" / "Apache-2.0.txt"
            if not fallback.is_file():
                raise SystemExit("bundled SPDX license text is missing: Apache-2.0")
            relative = Path("spdx") / fallback.name
            target = license_root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.is_file():
                shutil.copy2(fallback, target)
            copied.append(target.relative_to(license_root).as_posix())
        if license_value == "UNKNOWN" and not copied:
            raise SystemExit(f"license metadata is missing for installed distribution {dist_info.name}")
        records.append({
            "distribution": metadata.get("Name") or dist_info.name,
            "version": metadata.get("Version") or "unknown",
            "license": license_value,
            "license_files": copied,
        })
    if not records:
        raise SystemExit("no wheel dist-info metadata found in the private site-packages directory")
    (license_root / "THIRD_PARTY_LICENSES.json").write_text(json.dumps(records, indent=2, sort_keys=True) + "\n")


def copy_tree(source: Path, target: Path) -> None:
    if not source.is_dir():
        raise SystemExit(f"required directory missing: {source}")
    shutil.copytree(source, target, symlinks=True)


def find_python(runtime: Path, target_os: str) -> Path:
    candidates = [runtime / "python.exe"] if target_os == "windows" else [
        runtime / "bin/python3",
        *sorted(runtime.glob("bin/python3.*"), reverse=True),
        runtime / "bin/python",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise SystemExit(f"private CPython executable not found in {runtime}")


def main() -> int:
    args = parse_args()
    targets = tomllib.loads((ROOT / "packaging/targets.toml").read_text())
    target = targets["targets"][args.target]
    if platform.system().lower() != {"linux": "linux", "windows": "windows", "macos": "darwin"}[target["os"]]:
        raise SystemExit("bundle must be assembled on its native target OS runner")
    machine = platform.machine().lower()
    expected = target["architecture"]
    aliases = {"x86_64": {"x86_64", "amd64"}, "arm64": {"arm64", "aarch64"}}
    if machine not in aliases[expected]:
        raise SystemExit(f"runner architecture mismatch: expected {expected}, got {machine}")
    if not (ROOT / "uv.lock").is_file():
        raise SystemExit("uv.lock is required; generate and review it before packaging")

    launcher_python = find_python(args.python_runtime, target["os"])
    runtime_probe = subprocess.run(
        [
            str(launcher_python),
            "-I",
            "-c",
            "import json,platform,sys; print(json.dumps({'implementation':sys.implementation.name,'version':platform.python_version(),'machine':platform.machine()}))",
        ],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if runtime_probe.returncode != 0:
        raise SystemExit(
            "private CPython runtime failed its startup probe: "
            + (runtime_probe.stderr.strip() or runtime_probe.stdout.strip())
        )
    try:
        runtime_info = json.loads(runtime_probe.stdout)
    except json.JSONDecodeError as exc:
        raise SystemExit("private CPython runtime returned invalid probe data") from exc
    if runtime_info.get("implementation") != "cpython":
        raise SystemExit("worker bundles require CPython, not another Python implementation")
    runtime_machine = str(runtime_info.get("machine", "")).lower()
    architecture_aliases = {
        "x86_64": {"x86_64", "amd64"},
        "arm64": {"arm64", "aarch64"},
    }
    if runtime_machine not in architecture_aliases[target["architecture"]]:
        raise SystemExit(
            f"private CPython architecture mismatch: expected {target['architecture']}, got {runtime_machine}"
        )
    if runtime_info.get("version") != args.runtime_version:
        raise SystemExit(
            f"runtime version mismatch: expected {args.runtime_version}, got {runtime_info.get('version')}"
        )
    with tempfile.TemporaryDirectory(prefix="nemo-fw-build-") as temporary:
        staging = Path(temporary) / f"nemo-faster-whisper-worker-{args.target}"
        (staging / "worker").mkdir(parents=True)
        (staging / "runtime").mkdir()
        copy_tree(ROOT / "src/nemo_faster_whisper_worker", staging / "worker/nemo_faster_whisper_worker")
        copy_tree(args.python_runtime, staging / "runtime/python")
        copy_tree(args.site_packages, staging / "runtime/site-packages")
        shutil.copy2(ROOT / "README.md", staging / "README.txt")
        shutil.copy2(ROOT / "NOTICE", staging / "NOTICE")
        shutil.copytree(ROOT / "LICENSES", staging / "LICENSES")
        shutil.copy2(ROOT / "LICENSE", staging / "LICENSE")
        copy_distribution_licenses(staging / "runtime/site-packages", staging / "LICENSES/third-party")

        launcher_name = "nemo-faster-whisper-worker.exe" if target["os"] == "windows" else "nemo-faster-whisper-worker"
        launcher_dir = staging if target["os"] == "windows" else staging / "bin"
        launcher_dir.mkdir(parents=True, exist_ok=True)
        cargo_target_dir = Path(temporary) / "cargo-target"
        subprocess.run([
            "cargo", "build", "--release", "--manifest-path", str(ROOT / "launcher/Cargo.toml"),
            "--target-dir", str(cargo_target_dir),
        ], check=True)
        built_launcher = cargo_target_dir / "release" / ("nemo-faster-whisper-launcher.exe" if target["os"] == "windows" else "nemo-faster-whisper-launcher")
        if not built_launcher.is_file():
            raise SystemExit(f"native launcher was not produced: {built_launcher}")
        shutil.copy2(built_launcher, launcher_dir / launcher_name)
        if target["os"] != "windows":
            (launcher_dir / launcher_name).chmod(0o755)

        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        worker_version = project["version"]
        version_source = (ROOT / "src/nemo_faster_whisper_worker/__init__.py").read_text(encoding="utf-8")
        version_match = re.search(r"^__version__\s*=\s*[\"']([^\"']+)[\"']", version_source, re.MULTILINE)
        if version_match is None or version_match.group(1) != worker_version:
            raise SystemExit("pyproject.toml version and worker __version__ must match")

        manifest = {
            "manifest_schema_version": 1,
            "component": "nemo-faster-whisper-worker",
            "worker_version": worker_version,
            "supported_protocol_versions": [1],
            "target": {
                "os": target["os"],
                "architecture": target["architecture"],
                "libc": target["libc"] or None,
                "minimum_os": args.minimum_os or None,
            },
            "runtime": {
                "implementation": "CPython",
                "version": args.runtime_version,
                "distribution": "python-build-standalone",
                "distribution_revision": args.runtime_revision,
            },
            "packages": {},
            "defaults": {"device": "cpu", "compute_type": "int8"},
            "features": ["transcribe", "whisper-json-output", "jsonl-progress-events", "cpu-int8"],

        }
        package_metadata = staging / "runtime/site-packages"
        for distribution in ("faster_whisper", "ctranslate2", "av", "orjson", "pydantic"):
            matches = list(package_metadata.glob(f"{distribution.replace('_', '-')}-*.dist-info/METADATA"))
            if not matches:
                # wheel distribution names sometimes use underscores in metadata directories.
                matches = list(package_metadata.glob(f"{distribution}-*.dist-info/METADATA"))
            if not matches:
                raise SystemExit(f"missing installed distribution metadata for {distribution}")
            version = None
            for line in matches[0].read_text(errors="replace").splitlines():
                if line.startswith("Version: "):
                    version = line.partition(": ")[2]
                    break
            if not version:
                raise SystemExit(f"cannot determine installed version for {distribution}")
            manifest["packages"][{"faster_whisper": "faster-whisper"}.get(distribution, distribution)] = version
        (staging / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")

        files = sorted(path for path in staging.rglob("*") if path.is_file())
        checksums = "".join(f"{sha256(path)}  {path.relative_to(staging).as_posix()}\n" for path in files)
        (staging / "SHA256SUMS").write_text(checksums)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        archive_name = f"nemo-faster-whisper-worker-v{worker_version}-{args.target}.{target['archive']}"
        archive_path = args.output_dir / archive_name
        if target["archive"] == "zip":
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for path in sorted(staging.rglob("*")):
                    if path.is_file():
                        archive.write(path, path.relative_to(staging.parent))
        else:
            with tarfile.open(archive_path, "w:gz", dereference=False) as archive:
                archive.add(staging, arcname=staging.name, recursive=True)
        print(f"created {archive_path} ({sha256(archive_path)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
