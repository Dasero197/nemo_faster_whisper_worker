from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "nemo_worker_layout_verification",
    ROOT / "packaging" / "verify_layout.py",
)
assert SPEC is not None and SPEC.loader is not None
VERIFY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY)


def test_layout_archive_paths_reject_traversal_and_windows_absolute_paths() -> None:
    assert VERIFY.safe_member("bundle/worker/module.py")
    assert not VERIFY.safe_member("../outside")
    assert not VERIFY.safe_member("bundle/../../outside")
    assert not VERIFY.safe_member("/etc/passwd")
    assert not VERIFY.safe_member("C:/Windows/system.ini")
    assert not VERIFY.safe_member("bundle//module.py")
    assert not VERIFY.safe_member("bundle/./module.py")


def test_layout_manifest_cannot_claim_to_be_a_distributable_bundle() -> None:
    manifest = {
        "layout_schema_version": 1,
        "archive_kind": "nemo-faster-whisper-worker-layout-only",
        "distributable": False,
        "build_mode": "source-layout-only",
        "component": "nemo-faster-whisper-worker",
        "worker_version": "1.0.1",
        "supported_protocol_versions": [1],
        "target": {"os": "linux", "architecture": "x86_64"},
        "expected_release_layout": {
            "launcher_path": "bin/nemo-faster-whisper-worker",
            "private_python_path": "runtime/python",
            "private_site_packages_path": "runtime/site-packages",
        },
        "entry_point": {"python_callable": "nemo_faster_whisper_worker.cli:main"},
        "limitations": ["not a release bundle"],
        "included": {
            "worker_python_sources": True,
            "schemas": True,
            "licenses": True,
            "native_launcher": False,
            "private_cpython": False,
            "third_party_runtime_packages": False,
            "release_manifest": False,
        },
    }
    assert VERIFY.validate_manifest(manifest) is manifest

    manifest["distributable"] = True
    try:
        VERIFY.validate_manifest(manifest)
    except SystemExit as error:
        assert "distributable" in str(error)
    else:
        raise AssertionError("layout-only archive was incorrectly accepted as distributable")


def test_layout_manifest_requires_every_private_runtime_component_to_be_absent() -> None:
    manifest = {
        "layout_schema_version": 1,
        "archive_kind": "nemo-faster-whisper-worker-layout-only",
        "distributable": False,
        "build_mode": "source-layout-only",
        "component": "nemo-faster-whisper-worker",
        "worker_version": "1.0.1",
        "supported_protocol_versions": [1],
        "target": {"os": "linux", "architecture": "x86_64"},
        "expected_release_layout": {
            "launcher_path": "bin/nemo-faster-whisper-worker",
            "private_python_path": "runtime/python",
            "private_site_packages_path": "runtime/site-packages",
        },
        "entry_point": {"python_callable": "nemo_faster_whisper_worker.cli:main"},
        "limitations": ["not a release bundle"],
        "included": {
            "worker_python_sources": True,
            "schemas": True,
            "licenses": True,
            "native_launcher": False,
            "private_cpython": True,
            "third_party_runtime_packages": False,
            "release_manifest": False,
        },
    }
    try:
        VERIFY.validate_manifest(manifest)
    except SystemExit as error:
        assert "included flags" in str(error)
    else:
        raise AssertionError("layout-only archive was allowed to include private CPython")
