#!/usr/bin/env python3
"""Verify a built bundle's structural and integrity invariants."""

from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import re
import stat
import tarfile
import zipfile
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def safe_member(name: str) -> bool:
    normalized = name.replace("\\", "/")
    parts = normalized.split("/")
    return (
        not normalized.startswith("/")
        and not re.match(r"^[A-Za-z]:", normalized)
        and ".." not in parts
        and "\x00" not in normalized
    )


def safe_link_target(member_name: str, target: str) -> bool:
    normalized = target.replace("\\", "/")
    if not normalized or normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        return False
    normalized_member = member_name.replace("\\", "/")
    archive_root = normalized_member.split("/", 1)[0]
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(normalized_member), normalized))
    return resolved == archive_root or resolved.startswith(archive_root + "/")


def validate_checksum_manifest(text: str, available: set[str], archive_root: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    seen: set[str] = set()
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line:
            continue
        digest, separator, relative = line.partition("  ")
        if not separator or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise SystemExit(f"invalid SHA256SUMS entry at line {line_number}")
        relative = relative.replace("\\", "/")
        if not safe_member(relative) or relative in seen:
            raise SystemExit(f"unsafe or duplicate SHA256SUMS path: {relative}")
        seen.add(relative)
        archive_name = f"{archive_root}/{relative}"
        if archive_name not in available:
            raise SystemExit(f"checksum references a missing archive member: {relative}")
        entries.append((digest, archive_name))
    if not entries:
        raise SystemExit("SHA256SUMS is empty")
    return entries


def validate_checksum_coverage(
    entries: list[tuple[str, str]], required_files: set[str]
) -> None:
    """Require every regular archive file to be protected by SHA256SUMS."""
    checked_files = {archive_name for _, archive_name in entries}
    missing = sorted(required_files - checked_files)
    if missing:
        preview = ", ".join(missing[:5])
        suffix = " ..." if len(missing) > 5 else ""
        raise SystemExit(f"SHA256SUMS does not cover every archive file: {preview}{suffix}")


def required_bundle_paths(manifest: dict[str, object]) -> list[str]:
    target = manifest.get("target")
    if not isinstance(target, dict):
        raise SystemExit("manifest target is invalid")
    required = [
        "manifest.json",
        "SHA256SUMS",
        "LICENSE",
        "NOTICE",
        "worker/nemo_faster_whisper_worker/__main__.py",
        "worker/nemo_faster_whisper_worker/protocols/v1/models.py",
        "runtime/site-packages",
    ]
    if target.get("os") == "windows":
        required.append("nemo-faster-whisper-worker.exe")
    else:
        required.append("bin/nemo-faster-whisper-worker")
    return required


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    path = args.archive
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise SystemExit("archive contains duplicate member names")
            if any(not safe_member(name) for name in names):
                raise SystemExit("unsafe archive member path")
            for info in archive.infolist():
                mode = (info.external_attr >> 16) & 0xFFFF
                if stat.S_ISLNK(mode):
                    target = archive.read(info).decode("utf-8", errors="strict")
                    if not safe_link_target(info.filename, target):
                        raise SystemExit(f"unsafe archive symlink: {info.filename} -> {target}")
            manifest_name = next((n for n in names if n.endswith("/manifest.json")), None)
            if manifest_name is None:
                raise SystemExit("manifest.json missing")
            manifest = json.loads(archive.read(manifest_name))
            root = manifest_name.rsplit("/", 1)[0]
            available = set(names)
            required = required_bundle_paths(manifest)
            for relative in required:
                if relative.endswith("site-packages"):
                    if not any(name.startswith(root + "/" + relative + "/") for name in names):
                        raise SystemExit(f"required bundle directory is empty or missing: {relative}")
                elif root + "/" + relative not in available:
                    raise SystemExit(f"required bundle file missing: {relative}")
            target_os = manifest["target"]["os"]
            runtime_candidates = (
                [root + "/runtime/python/python.exe"]
                if target_os == "windows"
                else [
                    root + "/runtime/python/bin/python3",
                    root + "/runtime/python/bin/python",
                    *[
                        name
                        for name in names
                        if name.startswith(root + "/runtime/python/bin/python3.")
                    ],
                ]
            )
            if not any(candidate in available for candidate in runtime_candidates):
                raise SystemExit("private CPython executable is missing from the bundle")
            checksums = archive.read(root + "/SHA256SUMS").decode("utf-8", errors="strict")
            checksum_entries = validate_checksum_manifest(checksums, available, root)
            expected_files = {name for name in names if not name.endswith("/")} - {root + "/SHA256SUMS"}
            validate_checksum_coverage(checksum_entries, expected_files)
            for digest, archive_name in checksum_entries:
                actual = hashlib.sha256(archive.read(archive_name)).hexdigest()
                if actual != digest:
                    raise SystemExit(f"checksum mismatch: {archive_name}")
    else:
        with tarfile.open(path, "r:gz") as archive:
            members = archive.getmembers()
            member_names = [member.name for member in members]
            if len(member_names) != len(set(member_names)):
                raise SystemExit("archive contains duplicate member names")
            if any(not safe_member(member.name) or member.isdev() for member in members):
                raise SystemExit("unsafe archive member")
            for member in members:
                if member.issym() and not safe_link_target(member.name, member.linkname):
                    raise SystemExit(f"unsafe archive symlink: {member.name} -> {member.linkname}")
                if member.islnk():
                    raise SystemExit(f"hard links are not allowed in worker archives: {member.name}")
            manifest_member = next((m for m in members if m.name.endswith("/manifest.json")), None)
            if manifest_member is None:
                raise SystemExit("manifest.json missing")
            manifest_file = archive.extractfile(manifest_member)
            if manifest_file is None:
                raise SystemExit("cannot read manifest")
            manifest = json.load(manifest_file)
            root = manifest_member.name.rsplit("/", 1)[0]
            available = {member.name for member in members}
            required = required_bundle_paths(manifest)
            for relative in required:
                if relative.endswith("site-packages"):
                    if not any(name.startswith(root + "/" + relative + "/") for name in available):
                        raise SystemExit(f"required bundle directory is empty or missing: {relative}")
                elif root + "/" + relative not in available:
                    raise SystemExit(f"required bundle file missing: {relative}")
            target_os = manifest["target"]["os"]
            runtime_candidates = (
                [root + "/runtime/python/python.exe"]
                if target_os == "windows"
                else [
                    root + "/runtime/python/bin/python3",
                    root + "/runtime/python/bin/python",
                    *[name for name in member_names if name.startswith(root + "/runtime/python/bin/python3.")],
                ]
            )
            if not any(candidate in available for candidate in runtime_candidates):
                raise SystemExit("private CPython executable is missing from the bundle")
            checksums_file = archive.extractfile(root + "/SHA256SUMS")
            if checksums_file is None:
                raise SystemExit("SHA256SUMS missing")
            checksum_text = checksums_file.read().decode("utf-8", errors="strict")
            checksum_entries = validate_checksum_manifest(checksum_text, available, root)
            expected_files = {
                member.name for member in members if member.isfile()
            } - {root + "/SHA256SUMS"}
            validate_checksum_coverage(checksum_entries, expected_files)
            for digest, archive_name in checksum_entries:
                member_file = archive.extractfile(archive_name)
                if member_file is None or hashlib.sha256(member_file.read()).hexdigest() != digest:
                    raise SystemExit(f"checksum mismatch: {archive_name}")
    schema = json.loads((ROOT / "schemas/worker-manifest.schema.json").read_text())
    errors = list(Draft202012Validator(schema).iter_errors(manifest))
    if errors:
        raise SystemExit("manifest schema invalid: " + "; ".join(error.message for error in errors))
    protocols = manifest.get("supported_protocol_versions")
    if not isinstance(protocols, list) or not protocols or any(not isinstance(value, int) or value < 1 for value in protocols):
        raise SystemExit("manifest supported_protocol_versions is empty or invalid")
    if len(set(protocols)) != len(protocols):
        raise SystemExit("manifest supported_protocol_versions contains duplicates")
    print(f"manifest and archive contents valid for {manifest['target']['os']}/{manifest['target']['architecture']}; protocols={protocols}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
