#!/usr/bin/env python3
"""Run the exact local quality gates used by Worker CI."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(label: str, command: list[str]) -> None:
    print(f"\n==> {label}", flush=True)
    print("$ " + " ".join(command), flush=True)
    completed = subprocess.run(command, cwd=ROOT, check=False)
    if completed.returncode:
        raise SystemExit(completed.returncode)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-only", action="store_true", help="skip Rust launcher checks")
    args = parser.parse_args()

    run(
        "Python syntax compilation",
        [
            sys.executable,
            "-m",
            "compileall",
            "-q",
            "src",
            "tests",
            "scripts",
            "packaging",
        ],
    )
    run("Ruff lint", [sys.executable, "-m", "ruff", "check", "src", "tests", "scripts", "packaging"])
    run("Unit and contract tests", [sys.executable, "-m", "pytest", "-ra"])

    if args.python_only:
        print("\nPython checks passed; Rust launcher checks were explicitly skipped.", flush=True)
        return 0

    cargo = shutil.which("cargo")
    if cargo is None:
        raise SystemExit("cargo was not found; install the Rust stable toolchain or use --python-only")

    run("Rust formatting", [cargo, "fmt", "--manifest-path", "launcher/Cargo.toml", "--", "--check"])
    run(
        "Rust Clippy",
        [cargo, "clippy", "--manifest-path", "launcher/Cargo.toml", "--all-targets", "--", "-D", "warnings"],
    )
    run("Rust launcher tests", [cargo, "test", "--manifest-path", "launcher/Cargo.toml"])
    run("Rust launcher release build", [cargo, "build", "--release", "--manifest-path", "launcher/Cargo.toml"])
    print("\nAll worker checks passed.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
