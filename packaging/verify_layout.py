#!/usr/bin/env python3
"""Verify a non-distributable worker source-layout archive without extracting it."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

MAX_ARCHIVE_ENTRIES = 20_000
MAX_UNCOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 32 * 1024 * 1024
DIGEST_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def safe_member(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/") or "\x00" in name:
        return False
    raw_parts = name.split("/")
    if any(part in {"", ".", ".."} for part in raw_parts):
        return False
    path = PurePosixPath(name)
    if path.parts and re.match(r"^[A-Za-z]:", path.parts[0]):
        return False
    return True


def validate_manifest(manifest: object) -> dict[str, object]:
    if not isinstance(manifest, dict):
        raise SystemExit("layout manifest must be a JSON object")
    expected = {
        "layout_schema_version": 1,
        "archive_kind": "nemo-faster-whisper-worker-layout-only",
        "distributable": False,
        "build_mode": "source-layout-only",
        "component": "nemo-faster-whisper-worker",
    }
    for key, value in expected.items():
        if manifest.get(key) != value:
            raise SystemExit(f"layout manifest has an invalid {key}")
    included = manifest.get("included")
    if not isinstance(included, dict):
        raise SystemExit("layout manifest included section is missing")
    required_flags = {
        "worker_python_sources": True,
        "schemas": True,
        "licenses": True,
        "native_launcher": False,
        "private_cpython": False,
        "third_party_runtime_packages": False,
        "release_manifest": False,
    }
    if included != required_flags:
        raise SystemExit("layout manifest included flags are inconsistent")
    if manifest.get("supported_protocol_versions") != [1]:
        raise SystemExit("layout manifest protocol versions are unsupported")
    target = manifest.get("target")
    if not isinstance(target, dict) or target.get("os") not in {"linux", "windows", "macos"}:
        raise SystemExit("layout manifest target is invalid")
    if target.get("architecture") not in {"x86_64", "arm64", "aarch64"}:
        raise SystemExit("layout manifest architecture is invalid")
    expected_layout = manifest.get("expected_release_layout")
    if not isinstance(expected_layout, dict) or not all(
        isinstance(expected_layout.get(key), str)
        and safe_member(expected_layout[key])
        for key in ("launcher_path", "private_python_path", "private_site_packages_path")
    ):
        raise SystemExit("layout manifest expected release layout is invalid")
    entry_point = manifest.get("entry_point")
    if not isinstance(entry_point, dict) or entry_point.get("python_callable") != "nemo_faster_whisper_worker.cli:main":
        raise SystemExit("layout manifest worker entry point is invalid")
    limitations = manifest.get("limitations")
    if not isinstance(limitations, list) or "not a release bundle" not in limitations:
        raise SystemExit("layout manifest must state that this archive is not a release bundle")
    version = manifest.get("worker_version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise SystemExit("layout manifest worker version is invalid")
    return manifest


def validate_checksums(text: str, files: dict[str, bytes], root: str) -> None:
    seen: set[str] = set()
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line:
            continue
        digest, separator, relative = line.partition("  ")
        if not separator or not DIGEST_PATTERN.fullmatch(digest) or not safe_member(relative):
            raise SystemExit(f"invalid checksum entry at line {line_number}")
        archive_name = f"{root}/{relative}"
        if archive_name in seen:
            raise SystemExit(f"duplicate checksum entry: {relative}")
        seen.add(archive_name)
        content = files.get(archive_name)
        if content is None or hashlib.sha256(content).hexdigest() != digest:
            raise SystemExit(f"missing file or checksum mismatch: {relative}")
    expected = set(files) - {f"{root}/SHA256SUMS"}
    if seen != expected:
        raise SystemExit("SHA256SUMS does not cover exactly every regular archive file")


def verify_archive(path: str) -> dict[str, object]:
    archive_path = Path(path)
    files: dict[str, bytes] = {}
    member_roots: set[str] = set()
    if zipfile.is_zipfile(archive_path):
        with zipfile.ZipFile(archive_path) as archive:
            members = archive.infolist()
            if len(members) > MAX_ARCHIVE_ENTRIES:
                raise SystemExit("layout archive contains too many entries")
            total = 0
            seen: set[str] = set()
            for member in members:
                name = member.filename.rstrip("/")
                if not safe_member(name) or name in seen:
                    raise SystemExit(f"unsafe or duplicate archive member: {member.filename}")
                seen.add(name)
                member_roots.add(name.split("/", 1)[0])
                mode = (member.external_attr >> 16) & 0xFFFF
                file_type = stat.S_IFMT(mode)
                if stat.S_ISLNK(mode) or file_type not in {0, stat.S_IFREG, stat.S_IFDIR}:
                    raise SystemExit(f"special archive member is not allowed: {member.filename}")
                if member.is_dir():
                    continue
                if member.file_size > MAX_SINGLE_FILE_BYTES:
                    raise SystemExit(f"layout archive member is too large: {member.filename}")
                total += member.file_size
                if total > MAX_UNCOMPRESSED_BYTES:
                    raise SystemExit("layout archive expands beyond the configured size limit")
                files[member.filename] = archive.read(member)
    else:
        with tarfile.open(archive_path, "r:gz") as archive:
            members = archive.getmembers()
            if len(members) > MAX_ARCHIVE_ENTRIES:
                raise SystemExit("layout archive contains too many entries")
            total = 0
            seen: set[str] = set()
            for member in members:
                name = member.name.rstrip("/")
                if not safe_member(name) or name in seen:
                    raise SystemExit(f"unsafe or duplicate archive member: {member.name}")
                seen.add(name)
                member_roots.add(name.split("/", 1)[0])
                if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                    raise SystemExit(f"special archive member is not allowed: {member.name}")
                if member.isdir():
                    continue
                if not member.isfile() or member.size > MAX_SINGLE_FILE_BYTES:
                    raise SystemExit(f"invalid or oversized archive member: {member.name}")
                total += member.size
                if total > MAX_UNCOMPRESSED_BYTES:
                    raise SystemExit("layout archive expands beyond the configured size limit")
                stream = archive.extractfile(member)
                if stream is None:
                    raise SystemExit(f"cannot read archive member: {member.name}")
                files[member.name] = stream.read()

    manifests = [name for name in files if name.endswith("/manifest.layout.json")]
    if len(manifests) != 1:
        raise SystemExit("layout archive must contain exactly one manifest.layout.json")
    root = manifests[0].rsplit("/", 1)[0]
    if member_roots != {root}:
        raise SystemExit("layout archive must contain exactly one top-level directory")
    manifest = validate_manifest(json.loads(files[manifests[0]]))

    forbidden_fragments = {
        ".venv",
        "site-packages",
        "python.exe",
        "libpython",
        "nemo-faster-whisper-launcher",
    }
    launcher_path = manifest["expected_release_layout"]["launcher_path"]
    if f"{root}/{launcher_path}" in files:
        raise SystemExit("native launcher must not be included in a layout-only archive")
    for name in files:
        relative_parts = name[len(root) + 1 :].split("/")
        if any(part in forbidden_fragments for part in relative_parts):
            raise SystemExit(f"runtime or launcher content is forbidden in layout-only archive: {name}")
        if relative_parts[0] == "runtime" and len(relative_parts) > 1 and relative_parts[1] in {"python", "site-packages"}:
            raise SystemExit(f"private Python runtime content is forbidden in layout-only archive: {name}")
        if name.endswith((".pyc", ".pyo", ".so", ".dylib", ".dll")):
            raise SystemExit(f"compiled runtime content is forbidden in layout-only archive: {name}")

    required = {
        f"{root}/manifest.layout.json",
        f"{root}/SHA256SUMS",
        f"{root}/worker/nemo_faster_whisper_worker/cli.py",
        f"{root}/schemas/worker-event.schema.json",
        f"{root}/LICENSE",
        f"{root}/NOTICE",
    }
    missing = sorted(required - set(files))
    if missing:
        raise SystemExit("layout archive is incomplete: " + ", ".join(missing))
    validate_checksums(files[f"{root}/SHA256SUMS"].decode("utf-8", errors="strict"), files, root)
    print(
        "layout-only archive valid (not distributable): "
        f"{manifest['target']['os']}/{manifest['target']['architecture']}; worker={manifest['worker_version']}"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="layout-only archive to verify")
    args = parser.parse_args()
    verify_archive(args.archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
