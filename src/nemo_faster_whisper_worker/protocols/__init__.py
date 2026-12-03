"""Versioned wire protocols shared with Nemo."""

from __future__ import annotations

from types import ModuleType

from .errors import UnsupportedProtocolError

SUPPORTED_PROTOCOL_VERSIONS = (1,)


def get_protocol(version: int) -> ModuleType:
    """Return the immutable adapter for a published Nemo protocol version."""
    if version == 1:
        from .v1 import ingest

        return ingest
    raise UnsupportedProtocolError(version, SUPPORTED_PROTOCOL_VERSIONS)
