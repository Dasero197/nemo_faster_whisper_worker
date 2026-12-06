"""Private, time-rotated file logging for the worker process."""

from __future__ import annotations

import logging
import os
import stat
import sys
import time
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

LOG_FILE_NAME = "worker.log"
LOG_RETENTION_DAYS = 14


class PrivateTimedRotatingFileHandler(TimedRotatingFileHandler):
    """Open only a regular log file, without following a final-component symlink."""

    def _open(self):
        flags = (
            os.O_APPEND
            | os.O_CREAT
            | os.O_WRONLY
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
        )
        if os.name == "nt":
            flags |= getattr(os, "O_BINARY", 0)
        log_path = Path(self.baseFilename)
        try:
            before = log_path.lstat()
        except FileNotFoundError:
            before = None
        if before is not None and (stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode)):
            raise OSError("worker log target must be a regular non-link file")
        reparse_point = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        if before is not None and reparse_point and getattr(before, "st_file_attributes", 0) & reparse_point:
            raise OSError("worker log target must not be a reparse point")

        descriptor = os.open(self.baseFilename, flags, 0o600)
        try:
            metadata = os.fstat(descriptor)
            after = log_path.lstat()
            if (
                not stat.S_ISREG(metadata.st_mode)
                or metadata.st_nlink != 1
                or stat.S_ISLNK(after.st_mode)
                or (reparse_point and getattr(after, "st_file_attributes", 0) & reparse_point)
                or not stat.S_ISREG(after.st_mode)
                or not os.path.samestat(after, metadata)
                or (before is not None and not os.path.samestat(before, metadata))
            ):
                raise OSError("worker log target must be a stable single-link regular file")
            if os.name != "nt":
                os.fchmod(descriptor, 0o600)
            stream = os.fdopen(
                descriptor,
                self.mode,
                encoding=self.encoding,
                errors=self.errors,
            )
            descriptor = -1
            return stream
        finally:
            if descriptor >= 0:
                os.close(descriptor)


def resolve_log_directory() -> Path:
    worker_directory = os.environ.get("NEMO_FASTER_WHISPER_LOG_DIR")
    if worker_directory:
        return Path(worker_directory).expanduser()

    nemo_log_directory = os.environ.get("NEMO_LOG_DIR")
    if nemo_log_directory:
        return Path(nemo_log_directory).expanduser() / "faster-whisper-worker"

    if os.name == "nt":
        local_app_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        return local_app_data / "Nemo" / "Logs" / "faster-whisper-worker"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "Nemo" / "faster-whisper-worker"

    state_home = os.environ.get("XDG_STATE_HOME")
    state_directory = Path(state_home).expanduser() if state_home else Path.home() / ".local" / "state"
    if not state_directory.is_absolute():
        raise ValueError("XDG_STATE_HOME must be an absolute path")
    return state_directory / "nemo" / "faster-whisper-worker"


def configure_logging(log_level: str) -> Path:
    root_logger = logging.getLogger()
    for existing_handler in root_logger.handlers[:]:
        root_logger.removeHandler(existing_handler)
        existing_handler.close()

    log_directory = resolve_log_directory()
    if not log_directory.is_absolute():
        raise ValueError("worker log directory must be an absolute path")
    log_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = log_directory.lstat()
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
        raise ValueError("worker log path must be a real directory, not a symlink")
    if os.name != "nt":
        getuid = getattr(os, "getuid", None)
        if getuid is not None and metadata.st_uid != getuid():
            raise ValueError("worker log directory must be owned by the current user")
        log_directory.chmod(0o700)
        permissions = log_directory.stat().st_mode & 0o777
        if permissions & 0o077:
            raise ValueError("worker log directory is not private")

    handler = PrivateTimedRotatingFileHandler(
        log_directory / LOG_FILE_NAME,
        when="midnight",
        interval=1,
        backupCount=LOG_RETENTION_DAYS,
        encoding="utf-8",
        utc=True,
    )
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
    )
    formatter.converter = time.gmtime
    handler.setFormatter(formatter)
    root_logger.setLevel(getattr(logging, log_level))
    root_logger.addHandler(handler)
    logging.getLogger(__name__).info(
        "Worker file logging initialized (daily rotation, retention=%d days)",
        LOG_RETENTION_DAYS,
    )
    return log_directory
