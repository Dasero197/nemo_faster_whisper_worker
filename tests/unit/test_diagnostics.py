from __future__ import annotations

from types import ModuleType

from nemo_faster_whisper_worker import diagnostics as diagnostics_module


def test_diagnostics_imports_are_keyed_by_python_module_name(monkeypatch) -> None:
    monkeypatch.setattr(
        diagnostics_module,
        "PACKAGE_NAMES",
        ("faster-whisper", "ctranslate2"),
    )
    monkeypatch.setattr(
        diagnostics_module.importlib,
        "import_module",
        lambda name: ModuleType(name),
    )
    monkeypatch.setattr(
        diagnostics_module,
        "_version",
        lambda distribution: {
            "faster-whisper": "1.2.1",
            "ctranslate2": "4.9.2",
        }[distribution],
    )
    monkeypatch.setattr(
        diagnostics_module,
        "validate_runtime_versions",
        lambda: {"faster-whisper": "1.2.1", "ctranslate2": "4.9.2"},
    )

    result = diagnostics_module.diagnostics()

    imports = result["imports"]
    assert isinstance(imports, dict)
    assert result["ok"] is True
    assert "faster_whisper" in imports
    assert "faster-whisper" not in imports
    assert imports["faster_whisper"] == {"ok": True, "version": "1.2.1"}
    assert imports["ctranslate2"] == {"ok": True, "version": "4.9.2"}
