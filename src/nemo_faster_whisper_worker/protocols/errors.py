"""Errors raised during protocol negotiation."""

from __future__ import annotations


class UnsupportedProtocolError(ValueError):
    def __init__(self, requested: int, supported: tuple[int, ...]) -> None:
        self.requested = requested
        self.supported = supported
        values = ", ".join(str(value) for value in supported) or "none"
        super().__init__(
            f"unsupported Nemo protocol {requested}; this worker supports: {values}"
        )
