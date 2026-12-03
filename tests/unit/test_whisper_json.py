import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from nemo_faster_whisper_worker.errors import WorkerError
from nemo_faster_whisper_worker.whisper_json import output_path_from_prefix, write_whisper_json


def test_output_prefix_appends_json_without_replacing_dotted_suffix(tmp_path: Path) -> None:
    prefix = tmp_path / "transcript.final"
    assert output_path_from_prefix(prefix) == tmp_path / "transcript.final.json"


def test_stream_writer_produces_nemo_whisper_subset_and_atomic_result(tmp_path: Path) -> None:
    prefix = tmp_path / "lesson.transcript"
    segments = [
        SimpleNamespace(start=0.0, end=1.5001, text=" Bonjour Nemo. "),
        SimpleNamespace(start=1.5, end=2.0, text="Deuxième segment."),
    ]
    observed: list[tuple[int, float]] = []
    output, count = write_whisper_json(prefix, "fr", segments, lambda n, end: observed.append((n, end)))
    result = json.loads(output.read_text(encoding="utf-8"))
    assert output.name == "lesson.transcript.json"
    assert count == 2
    assert result["result"]["language"] == "fr"
    assert result["transcription"][0]["offsets"] == {"from": 0, "to": 1501}
    assert result["transcription"][0]["timestamps"]["to"] == "00:00:01.501"
    assert observed == [(1, 1.5001), (2, 2.0)]
    assert not list(tmp_path.glob(".nemo-whisper-*.tmp"))


def test_writer_never_overwrites_an_existing_result(tmp_path: Path) -> None:
    prefix = tmp_path / "transcript"
    output = Path(f"{prefix}.json")
    output.write_text("keep", encoding="utf-8")
    with pytest.raises(WorkerError, match="refusing to overwrite"):
        write_whisper_json(prefix, "fr", [], lambda *_: None)
    assert output.read_text(encoding="utf-8") == "keep"


def test_invalid_segment_timestamp_removes_temporary_file(tmp_path: Path) -> None:
    prefix = tmp_path / "transcript"
    segments = [SimpleNamespace(start=float("nan"), end=1.0, text="bad")]
    with pytest.raises(WorkerError):
        write_whisper_json(prefix, "fr", segments, lambda *_: None)
    assert not Path(f"{prefix}.json").exists()
    assert not list(tmp_path.glob(".nemo-whisper-*.tmp"))
