from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "nemo_worker_bundle_verification",
    ROOT / "packaging" / "verify_bundle.py",
)
assert SPEC is not None and SPEC.loader is not None
VERIFY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY)


def test_archive_member_paths_reject_absolute_and_traversal_paths() -> None:
    assert VERIFY.safe_member("bundle/runtime/python/bin/python3")
    assert not VERIFY.safe_member("/etc/passwd")
    assert not VERIFY.safe_member("../outside")
    assert not VERIFY.safe_member("bundle/../../outside")
    assert not VERIFY.safe_member("C:/Windows/system.ini")
    assert not VERIFY.safe_member("bundle\\..\\outside")


def test_archive_symlink_targets_must_remain_inside_bundle() -> None:
    assert VERIFY.safe_link_target("bundle/runtime/python/bin/python3", "python3.15")
    assert VERIFY.safe_link_target("bundle/runtime/python/lib/libpython.so", "../lib/libpython3.15.so")
    assert not VERIFY.safe_link_target("bundle/runtime/python/bin/python3", "../../../../etc/passwd")
    assert not VERIFY.safe_link_target("bundle/runtime/python/bin/python3", "/etc/passwd")
    assert not VERIFY.safe_link_target("bundle/runtime/python/bin/python.exe", "C:/Windows/system.ini")


def test_checksum_manifest_rejects_path_traversal_and_duplicates() -> None:
    digest = hashlib.sha256(b"fixture").hexdigest()
    entries = VERIFY.validate_checksum_manifest(
        f"{digest}  worker/file.txt\n",
        {"bundle/worker/file.txt"},
        "bundle",
    )
    assert entries == [(digest, "bundle/worker/file.txt")]

    try:
        VERIFY.validate_checksum_manifest(
            f"{digest}  ../outside\n",
            {"bundle/../outside"},
            "bundle",
        )
    except SystemExit:
        pass
    else:
        raise AssertionError("checksum manifest path traversal was accepted")

    try:
        VERIFY.validate_checksum_manifest(
            f"{digest}  worker/file.txt\n{digest}  worker/file.txt\n",
            {"bundle/worker/file.txt"},
            "bundle",
        )
    except SystemExit:
        pass
    else:
        raise AssertionError("duplicate checksum entry was accepted")


def test_checksum_manifest_must_cover_every_regular_archive_file() -> None:
    digest = hashlib.sha256(b"fixture").hexdigest()
    entries = [(digest, "bundle/worker/file.py")]
    VERIFY.validate_checksum_coverage(entries, {"bundle/worker/file.py"})

    try:
        VERIFY.validate_checksum_coverage(
            entries, {"bundle/worker/file.py", "bundle/runtime/python/libpython.so"}
        )
    except SystemExit as exc:
        assert "libpython.so" in str(exc)
    else:
        raise AssertionError("an archive file missing from SHA256SUMS was accepted")
