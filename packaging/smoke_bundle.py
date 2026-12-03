#!/usr/bin/env python3
"""Run an extracted worker bundle without relying on the source tree or host Python."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_launcher(launcher: Path, arguments: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            [str(launcher), *arguments],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(f"bundle smoke test timed out for {arguments!r}") from exc
    if result.returncode:
        raise SystemExit(
            f"bundle command {arguments!r} failed with exit code {result.returncode}: "
            f"{result.stderr.strip() or result.stdout.strip()}"
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    archive_path = args.archive.resolve()
    if not archive_path.is_file():
        raise SystemExit(f"archive not found: {archive_path}")

    verification = subprocess.run(
        [sys.executable, str(ROOT / "packaging/verify_bundle.py"), str(archive_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if verification.returncode:
        raise SystemExit(verification.stderr.strip() or verification.stdout.strip())

    with tempfile.TemporaryDirectory(prefix="nemo-fw-smoke-") as temporary:
        temporary_root = Path(temporary)
        extracted = temporary_root / "extracted"
        extracted.mkdir()
        if archive_path.suffix == ".zip":
            with zipfile.ZipFile(archive_path) as archive:
                archive.extractall(extracted)
        else:
            with tarfile.open(archive_path, "r:gz") as archive:
                archive.extractall(extracted, filter="data")

        bundle_roots = [path for path in extracted.iterdir() if path.is_dir()]
        if len(bundle_roots) != 1:
            raise SystemExit("archive must contain exactly one top-level bundle directory")
        bundle_root = bundle_roots[0]
        manifest = json.loads((bundle_root / "manifest.json").read_text(encoding="utf-8"))
        target_os = manifest["target"]["os"]
        launcher = (
            bundle_root / "nemo-faster-whisper-worker.exe"
            if target_os == "windows"
            else bundle_root / "bin/nemo-faster-whisper-worker"
        )
        if not launcher.is_file():
            raise SystemExit(f"worker launcher is missing: {launcher}")

        # Remove environment hints that could make this test accidentally use a
        # developer's Python installation or virtual environment.
        env = os.environ.copy()
        for key in (
            "PYTHONHOME",
            "PYTHONPATH",
            "PYTHONUSERBASE",
            "PYTHONSTARTUP",
            "VIRTUAL_ENV",
            "CONDA_PREFIX",
            "UV_PROJECT_ENVIRONMENT",
            "UV_CACHE_DIR",
        ):
            env.pop(key, None)
        if os.name == "nt":
            system_root = env.get("SystemRoot", r"C:\Windows")
            env["PATH"] = str(Path(system_root) / "System32")
        else:
            env["PATH"] = os.defpath

        version = run_launcher(launcher, ["--version"], temporary_root, env).stdout.strip()
        if version != manifest["worker_version"]:
            raise SystemExit(
                f"launcher version {version!r} does not match manifest {manifest['worker_version']!r}"
            )

        capabilities_result = run_launcher(
            launcher, ["--capabilities", "--json"], temporary_root, env
        )
        capabilities = json.loads(capabilities_result.stdout)
        if capabilities.get("worker_version") != version:
            raise SystemExit("--capabilities returned a different worker version")
        if capabilities.get("supported_protocol_versions") != manifest["supported_protocol_versions"]:
            raise SystemExit("--capabilities protocol list does not match the manifest")

        diagnostics_result = run_launcher(
            launcher, ["--diagnostics", "--json"], temporary_root, env
        )
        diagnostics = json.loads(diagnostics_result.stdout)
        if diagnostics.get("ok") is not True:
            raise SystemExit(f"bundle native import diagnostics failed: {diagnostics.get('imports')}")

    print(
        f"bundle startup, capabilities and native imports passed after relocation: "
        f"{manifest['target']['os']}/{manifest['target']['architecture']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
