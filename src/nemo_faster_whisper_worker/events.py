"""Version-selected JSON Lines event serialization."""

from __future__ import annotations

import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import BinaryIO, Literal, Protocol, cast

import orjson

from .protocols import get_protocol
from .protocols.v1.models import WorkerEventV1

MAX_EVENT_LINE_BYTES = 64 * 1024
WorkerEventName = Literal[
    "started",
    "model_loading",
    "model_loaded",
    "transcription_started",
    "segment_processed",
    "warning",
    "diagnostic",
    "result_writing",
    "completed",
    "failed",
]


class EventProtocolAdapter(Protocol):
    def ingest_event(self, raw: object) -> WorkerEventV1: ...


@dataclass(slots=True)
class EventEmitter:
    enabled: bool
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    protocol_version: int = 1
    stream: BinaryIO = field(default_factory=lambda: sys.stdout.buffer)
    _sequence: int = 0
    _started_at: float = field(default_factory=time.monotonic)
    _protocol: EventProtocolAdapter = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._protocol = cast(EventProtocolAdapter, get_protocol(self.protocol_version))

    def emit(
        self,
        event: WorkerEventName,
        payload: dict[str, object] | None = None,
    ) -> None:
        if not self.enabled:
            return
        envelope = {
            "protocol_version": self.protocol_version,
            "request_id": self.request_id,
            "sequence": self._sequence + 1,
            "event": event,
            "timestamp_monotonic_ms": max(
                0, int((time.monotonic() - self._started_at) * 1000)
            ),
            "payload": payload or {},
        }
        validated = self._protocol.ingest_event(envelope)
        encoded = orjson.dumps(validated.model_dump(mode="json"))
        if len(encoded) + 1 > MAX_EVENT_LINE_BYTES:
            raise ValueError("worker event exceeds the 64 KiB protocol line limit")
        line = encoded + b"\n"
        written = self.stream.write(line)
        if written is not None and written != len(line):
            raise OSError("short write while emitting worker event")
        self.stream.flush()
        self._sequence += 1
