"""Version-selected JSON Lines event serialization."""

from __future__ import annotations

import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import BinaryIO

import orjson

from .protocols import get_protocol

MAX_EVENT_LINE_BYTES = 64 * 1024


@dataclass(slots=True)
class EventEmitter:
    enabled: bool
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    protocol_version: int = 1
    stream: BinaryIO = field(default_factory=lambda: sys.stdout.buffer)
    _sequence: int = 0
    _started_at: float = field(default_factory=time.monotonic)
    _protocol: object = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._protocol = get_protocol(self.protocol_version)

    def emit(self, event: str, payload: dict[str, object] | None = None) -> None:
        if not self.enabled:
            return
        self._sequence += 1
        envelope = {
            "protocol_version": self.protocol_version,
            "request_id": self.request_id,
            "sequence": self._sequence,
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
        self.stream.write(encoded + b"\n")
        self.stream.flush()
