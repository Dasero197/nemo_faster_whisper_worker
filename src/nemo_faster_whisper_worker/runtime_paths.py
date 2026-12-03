"""Resolve private runtime paths relative to the installed bundle."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def bundle_root() -> Path:
    """Return the relocatable bundle root, never the process working directory."""
    executable = Path(sys.executable).resolve()
    # In an extracted bundle, CPython is at runtime/python/bin/python (Unix) or
    # runtime/python/python.exe (Windows). During source development this module
    # is under src/<package> and the repository root is three parents above.
    for candidate in (executable.parent, *executable.parents):
        if (candidate / "manifest.json").is_file():
            return candidate
    return Path(__file__).resolve().parents[3]


def configure_private_runtime() -> None:
    """Add bundled site-packages and native library directories without global mutation."""
    root = bundle_root()
    site_packages = root / "runtime" / "site-packages"
    if site_packages.is_dir() and str(site_packages) not in sys.path:
        sys.path.insert(0, str(site_packages))

    if os.name == "nt":
        for directory in (root / "native", root / "runtime" / "python" / "DLLs"):
            if directory.is_dir() and hasattr(os, "add_dll_directory"):
                os.add_dll_directory(str(directory))
