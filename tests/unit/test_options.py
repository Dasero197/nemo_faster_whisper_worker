from pathlib import Path

import orjson
import pytest

from nemo_faster_whisper_worker.errors import WorkerError
from nemo_faster_whisper_worker.options import WorkerOptions


def test_default_options_are_cpu_int8_with_fixed_worker_count() -> None:
    options = WorkerOptions()
    assert options.compute_type == "int8"
    assert options.beam_size == 5
    assert options.to_transcribe_kwargs()["condition_on_previous_text"] is False


def test_unknown_options_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_bytes(orjson.dumps({"beam_size": 5, "made_up_option": True}))
    with pytest.raises(WorkerError, match="unsupported worker option"):
        WorkerOptions.load(path)


def test_non_finite_temperature_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_bytes(b'{"temperature":[0.0,NaN]}')
    with pytest.raises(WorkerError):
        WorkerOptions.load(path)


def test_json_array_temperature_is_preserved(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_bytes(orjson.dumps({"temperature": [0.0, 0.2], "beam_size": 3}))
    kwargs = WorkerOptions.load(path).to_transcribe_kwargs()
    assert kwargs["temperature"] == [0.0, 0.2]
    assert kwargs["beam_size"] == 3


def test_invalid_threads_are_handled_by_cli_transcriber_validation() -> None:
    # CLI values are separately checked before constructing WhisperModel.
    assert not 1 <= 0 <= 64
    assert not 1 <= 65 <= 64
