from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "nemo_worker_packaging_build",
    ROOT / "packaging" / "build.py",
)
assert SPEC is not None and SPEC.loader is not None
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)


def test_legacy_apache_classifier_uses_vendored_spdx_text(tmp_path: Path) -> None:
    site_packages = tmp_path / "site-packages"
    dist_info = site_packages / "tokenizers-0.23.3.dist-info"
    dist_info.mkdir(parents=True)
    (dist_info / "METADATA").write_text(
        "Metadata-Version: 2.1\n"
        "Name: tokenizers\n"
        "Version: 0.23.3\n"
        "Classifier: License :: OSI Approved :: Apache Software License\n",
        encoding="utf-8",
    )

    license_root = tmp_path / "bundle-licenses" / "third-party"
    BUILD.copy_distribution_licenses(site_packages, license_root)

    records = json.loads((license_root / "THIRD_PARTY_LICENSES.json").read_text())
    assert records[0]["distribution"] == "tokenizers"
    assert records[0]["version"] == "0.23.3"
    assert records[0]["license"] == "Apache-2.0"
    assert records[0]["license_files"] == ["spdx/Apache-2.0.txt"]
    license_text = license_root / "spdx" / "Apache-2.0.txt"
    assert license_text.is_file()
    assert "Apache License" in license_text.read_text(encoding="utf-8")


def test_license_files_directory_is_copied_from_wheel_metadata(tmp_path: Path) -> None:
    site_packages = tmp_path / "site-packages"
    dist_info = site_packages / "example-1.0.dist-info"
    license_dir = dist_info / "license_files"
    license_dir.mkdir(parents=True)
    (dist_info / "METADATA").write_text(
        "Metadata-Version: 2.1\n"
        "Name: example\n"
        "Version: 1.0\n"
        "License: MIT\n",
        encoding="utf-8",
    )
    (license_dir / "LICENSE.txt").write_text("example license\n", encoding="utf-8")

    license_root = tmp_path / "bundle-licenses" / "third-party"
    BUILD.copy_distribution_licenses(site_packages, license_root)

    records = json.loads((license_root / "THIRD_PARTY_LICENSES.json").read_text())
    assert records[0]["license"] == "MIT"
    assert records[0]["license_files"] == ["example-1.0.dist-info/license_files/LICENSE.txt"]
    assert (license_root / "example-1.0.dist-info" / "license_files" / "LICENSE.txt").is_file()


def test_unknown_license_without_notice_still_blocks_packaging(tmp_path: Path) -> None:
    site_packages = tmp_path / "site-packages"
    dist_info = site_packages / "unknown_package-1.0.dist-info"
    dist_info.mkdir(parents=True)
    (dist_info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: unknown-package\nVersion: 1.0\n",
        encoding="utf-8",
    )

    with pytest.raises(SystemExit, match="license metadata is missing"):
        BUILD.copy_distribution_licenses(site_packages, tmp_path / "bundle-licenses")
