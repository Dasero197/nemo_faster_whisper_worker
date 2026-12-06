from __future__ import annotations

from types import ModuleType

import pytest

from nemo_faster_whisper_worker import compatibility
from nemo_faster_whisper_worker.errors import COMPATIBILITY_ERROR, WorkerError


def test_runtime_ranges_accept_current_qualified_dependency_versions() -> None:
    versions = {
        "faster-whisper": "1.2.1",
        "ctranslate2": "4.9.2",
        "av": "18.1.1",
        "orjson": "3.13.0",
        "pydantic": "2.14.4",
    }
    assert compatibility.validate_runtime_versions(versions) == versions


def test_pyav_19_is_rejected_before_audio_decoding() -> None:
    versions = {
        "faster-whisper": "1.2.1",
        "ctranslate2": "4.9.2",
        "av": "19.0.0",
        "orjson": "3.13.0",
        "pydantic": "2.14.4",
    }
    with pytest.raises(WorkerError) as raised:
        compatibility.validate_runtime_versions(versions)
    assert raised.value.exit_code == COMPATIBILITY_ERROR
    assert "av 19.0.0 is outside the qualified range" in raised.value.message


def test_old_ctranslate2_is_rejected_before_model_loading() -> None:
    versions = {
        "faster-whisper": "1.2.1",
        "ctranslate2": "4.9.1",
        "av": "18.1.1",
        "orjson": "3.13.0",
        "pydantic": "2.14.4",
    }
    with pytest.raises(WorkerError, match="ctranslate2 4.9.1"):
        compatibility.validate_runtime_versions(versions)


def test_suppressed_token_tuple_is_normalized_to_native_list(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_module = ModuleType("faster_whisper.transcribe")
    fake_module.get_suppressed_tokens = lambda *_args, **_kwargs: (1, 2, 3)  # type: ignore[attr-defined]
    monkeypatch.setattr(compatibility.importlib, "import_module", lambda _name: fake_module)

    compatibility.install_faster_whisper_compatibility()
    normalized = fake_module.get_suppressed_tokens()  # type: ignore[attr-defined]

    assert normalized == [1, 2, 3]
    assert type(normalized) is list


def test_suppressed_token_compatibility_patch_is_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_module = ModuleType("faster_whisper.transcribe")
    fake_module.get_suppressed_tokens = lambda *_args, **_kwargs: (9, 10)  # type: ignore[attr-defined]
    monkeypatch.setattr(compatibility.importlib, "import_module", lambda _name: fake_module)

    compatibility.install_faster_whisper_compatibility()
    first_function = fake_module.get_suppressed_tokens  # type: ignore[attr-defined]
    compatibility.install_faster_whisper_compatibility()

    assert fake_module.get_suppressed_tokens is first_function  # type: ignore[attr-defined]


def test_suppressed_token_compatibility_rejects_unexpected_native_types(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_module = ModuleType("faster_whisper.transcribe")
    fake_module.get_suppressed_tokens = lambda *_args, **_kwargs: (1, True)  # type: ignore[attr-defined]
    monkeypatch.setattr(compatibility.importlib, "import_module", lambda _name: fake_module)

    compatibility.install_faster_whisper_compatibility()
    with pytest.raises(TypeError, match="must be integers"):
        fake_module.get_suppressed_tokens()  # type: ignore[attr-defined]


def test_native_generate_boundary_receives_an_integer_and_list(monkeypatch: pytest.MonkeyPatch) -> None:
    from nemo_faster_whisper_worker.options import WorkerOptions

    fake_module = ModuleType("faster_whisper.transcribe")
    fake_module.get_suppressed_tokens = lambda *_args, **_kwargs: (11, 12, 13)  # type: ignore[attr-defined]
    monkeypatch.setattr(compatibility.importlib, "import_module", lambda _name: fake_module)
    compatibility.install_faster_whisper_compatibility()

    options = WorkerOptions()
    kwargs = options.to_transcribe_kwargs()
    native_result: dict[str, object] = {}

    def native_generate(*, num_hypotheses: int, suppress_tokens: list[int]) -> None:
        assert type(num_hypotheses) is int
        assert type(suppress_tokens) is list
        native_result["num_hypotheses"] = num_hypotheses
        native_result["suppress_tokens"] = suppress_tokens

    native_generate(
        num_hypotheses=kwargs["best_of"],  # type: ignore[arg-type]
        suppress_tokens=fake_module.get_suppressed_tokens(),  # type: ignore[attr-defined, arg-type]
    )
    assert native_result == {"num_hypotheses": 5, "suppress_tokens": [11, 12, 13]}
