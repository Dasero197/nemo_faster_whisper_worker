from __future__ import annotations

from pathlib import Path

from nemo_faster_whisper_worker import cli
from nemo_faster_whisper_worker.diagnostics import diagnostics_exit_code
from nemo_faster_whisper_worker.errors import TRANSCRIPTION_ERROR, WorkerError


def test_worker_logs_original_exception_traceback(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"audio")
    model = tmp_path / "model"
    model.mkdir()
    (model / "config.json").write_text("{}", encoding="utf-8")
    (model / "model.bin").write_bytes(b"model")
    monkeypatch.setattr(cli, "configure_private_runtime", lambda: None)

    def fail_transcription(*_args, **_kwargs):
        try:
            raise TypeError("open() got an unexpected keyword argument 'metadata_errors'")
        except TypeError as cause:
            raise WorkerError(
                "transcription_failed",
                "faster-whisper failed during audio decoding",
                TRANSCRIPTION_ERROR,
            ) from cause

    monkeypatch.setattr(cli, "transcribe", fail_transcription)
    log_directory = tmp_path / "logs"
    monkeypatch.setenv("NEMO_FASTER_WHISPER_LOG_DIR", str(log_directory))

    exit_code = cli.main(
        [
            "--protocol-version",
            "1",
            "--output-json",
            "--no-gpu",
            "--no-prints",
            "--output-file",
            str(tmp_path / "result"),
            "--threads",
            "2",
            "--language",
            "fr",
            "--model",
            str(model),
            "--file",
            str(audio),
        ]
    )

    assert exit_code == TRANSCRIPTION_ERROR
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error[transcription_failed]" in captured.err
    assert "Traceback" not in captured.err
    log_text = (log_directory / "worker.log").read_text(encoding="utf-8")
    assert "Worker operation failed [transcription_failed]" in log_text
    assert "Exception stack frames:" in log_text
    assert "TypeError: open() got an unexpected keyword argument 'metadata_errors'" not in log_text


def test_diagnostics_exit_codes_follow_runtime_and_compatibility_categories() -> None:
    runtime_unavailable = {
        "ok": False,
        "imports": {"faster_whisper": {"ok": False, "error_type": "ModuleNotFoundError"}},
    }
    incompatible_native_runtime = {
        "ok": False,
        "imports": {"ctranslate2": {"ok": False, "error_type": "OSError"}},
    }
    incompatible_import = {
        "ok": False,
        "imports": {"faster_whisper": {"ok": False, "error_type": "ImportError"}},
    }

    assert diagnostics_exit_code(runtime_unavailable) == 12
    assert diagnostics_exit_code(incompatible_native_runtime) == 15
    assert diagnostics_exit_code(incompatible_import) == 15
