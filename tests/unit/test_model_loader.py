from __future__ import annotations

import json
from pathlib import Path

import pytest

from nemo_faster_whisper_worker.errors import MODEL_ERROR, WorkerError
from nemo_faster_whisper_worker.model_loader import validate_model_directory


def _make_model_directory(path: Path) -> Path:
    path.mkdir()
    (path / "config.json").write_text(json.dumps({"model_type": "whisper"}), encoding="utf-8")
    (path / "model.bin").write_bytes(b"model")
    return path


def test_valid_model_directory_is_accepted(tmp_path: Path) -> None:
    model = _make_model_directory(tmp_path / "small")
    validate_model_directory(model)


def test_model_config_symlink_is_rejected(tmp_path: Path) -> None:
    model = tmp_path / "small"
    model.mkdir()
    external = tmp_path / "external-config.json"
    external.write_text('{"model_type":"whisper"}', encoding="utf-8")
    (model / "config.json").symlink_to(external)
    (model / "model.bin").write_bytes(b"model")

    with pytest.raises(WorkerError) as raised:
        validate_model_directory(model)

    assert raised.value.code == "invalid_model_config"
    assert raised.value.exit_code == MODEL_ERROR


def test_model_config_size_is_bounded(tmp_path: Path) -> None:
    model = tmp_path / "small"
    model.mkdir()
    (model / "config.json").write_bytes(b" " * (1024 * 1024 + 1))
    (model / "model.bin").write_bytes(b"model")

    with pytest.raises(WorkerError) as raised:
        validate_model_directory(model)

    assert raised.value.code == "invalid_model_config"
    assert raised.value.exit_code == MODEL_ERROR


def test_model_config_must_contain_an_object(tmp_path: Path) -> None:
    model = tmp_path / "small"
    model.mkdir()
    (model / "config.json").write_text("[]", encoding="utf-8")
    (model / "model.bin").write_bytes(b"model")

    with pytest.raises(WorkerError, match="must contain a JSON object"):
        validate_model_directory(model)
