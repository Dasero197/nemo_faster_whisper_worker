from __future__ import annotations

import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from nemo_faster_whisper_worker.logging_config import (
    LOG_FILE_NAME,
    LOG_RETENTION_DAYS,
    PrivateTimedRotatingFileHandler,
    configure_logging,
    resolve_log_directory,
)


def test_log_directory_uses_worker_override(monkeypatch, tmp_path: Path) -> None:
    configured = tmp_path / "worker-logs"
    monkeypatch.setenv("NEMO_FASTER_WHISPER_LOG_DIR", str(configured))
    monkeypatch.setenv("NEMO_LOG_DIR", str(tmp_path / "nemo-logs"))

    assert resolve_log_directory() == configured


def test_worker_logs_rotate_to_private_files_without_console_output(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    log_directory = tmp_path / "worker-logs"
    monkeypatch.setenv("NEMO_FASTER_WHISPER_LOG_DIR", str(log_directory))

    configured_directory = configure_logging("DEBUG")
    logger = logging.getLogger("worker-rotation-test")
    logger.debug("before-rotation")

    handler = logging.getLogger().handlers[-1]
    assert isinstance(handler, TimedRotatingFileHandler)
    assert isinstance(handler, PrivateTimedRotatingFileHandler)
    assert handler.when == "MIDNIGHT"
    assert handler.backupCount == LOG_RETENTION_DAYS

    handler.doRollover()
    logger.info("after-rotation")
    handler.flush()

    archived_logs = list(configured_directory.glob(f"{LOG_FILE_NAME}.*"))
    assert len(archived_logs) == 1
    assert "before-rotation" in archived_logs[0].read_text(encoding="utf-8")
    assert "after-rotation" in (configured_directory / LOG_FILE_NAME).read_text(encoding="utf-8")
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_log_directory_symlink_is_rejected(monkeypatch, tmp_path: Path) -> None:
    real_directory = tmp_path / "real-logs"
    real_directory.mkdir()
    link_directory = tmp_path / "linked-logs"
    link_directory.symlink_to(real_directory, target_is_directory=True)
    monkeypatch.setenv("NEMO_FASTER_WHISPER_LOG_DIR", str(link_directory))

    import pytest

    with pytest.raises(ValueError, match="real directory"):
        configure_logging("INFO")


def test_log_file_symlink_is_rejected(monkeypatch, tmp_path: Path) -> None:
    log_directory = tmp_path / "worker-logs"
    log_directory.mkdir()
    target = tmp_path / "sensitive.txt"
    target.write_text("do not overwrite", encoding="utf-8")
    (log_directory / LOG_FILE_NAME).symlink_to(target)
    monkeypatch.setenv("NEMO_FASTER_WHISPER_LOG_DIR", str(log_directory))

    import pytest

    with pytest.raises(OSError):
        configure_logging("INFO")
    assert target.read_text(encoding="utf-8") == "do not overwrite"


def test_log_directory_and_file_permissions_are_private_on_posix(
    monkeypatch, tmp_path: Path
) -> None:
    import os
    import stat

    if os.name == "nt":
        return
    log_directory = tmp_path / "worker-logs"
    monkeypatch.setenv("NEMO_FASTER_WHISPER_LOG_DIR", str(log_directory))
    configure_logging("INFO")

    directory_mode = stat.S_IMODE(log_directory.stat().st_mode)
    file_mode = stat.S_IMODE((log_directory / LOG_FILE_NAME).stat().st_mode)
    assert directory_mode == 0o700
    assert file_mode == 0o600
