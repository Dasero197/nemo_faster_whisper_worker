import pytest

from nemo_faster_whisper_worker.arguments import build_parser


def test_parser_does_not_allow_abbreviations_or_unknown_switches() -> None:
    parser = build_parser()
    with pytest.raises(ValueError):
        parser.parse_args(["--out", "x"])
    with pytest.raises(ValueError):
        parser.parse_args(["--unknown-option"])


def test_request_id_option_is_explicit() -> None:
    args = build_parser().parse_args(["--request-id", "abc"])
    assert args.request_id == "abc"


def test_log_level_can_be_selected_by_argument_or_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    assert build_parser().parse_args([]).log_level == "INFO"
    assert build_parser().parse_args(["--log-level", "debug"]).log_level == "DEBUG"

    monkeypatch.setenv("NEMO_FASTER_WHISPER_LOG_LEVEL", "warning")
    assert build_parser().parse_args([]).log_level == "WARNING"
