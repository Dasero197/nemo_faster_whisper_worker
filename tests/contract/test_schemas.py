import json
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[2]


def test_worker_schemas_are_valid_json_schemas() -> None:
    paths = [
        ROOT / "schemas" / "worker-manifest.schema.json",
        ROOT / "schemas" / "worker-options.schema.json",
        ROOT / "schemas" / "protocols" / "v1" / "request.schema.json",
        ROOT / "schemas" / "protocols" / "v1" / "result.schema.json",
        ROOT / "schemas" / "protocols" / "v1" / "event.schema.json",
    ]
    for path in paths:
        schema = json.loads(path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)


def test_event_fixture_matches_the_versioned_schema() -> None:
    schema = json.loads(
        (ROOT / "schemas" / "protocols" / "v1" / "event.schema.json").read_text(
            encoding="utf-8"
        )
    )
    validator = jsonschema.Draft202012Validator(schema)
    fixture = ROOT / "tests" / "contract" / "events.jsonl"
    for line in fixture.read_text(encoding="utf-8").splitlines():
        validator.validate(json.loads(line))


def test_protocol_v1_request_and_result_fixtures_match_schemas() -> None:
    request_schema = json.loads(
        (ROOT / "schemas" / "protocols" / "v1" / "request.schema.json").read_text(encoding="utf-8")
    )
    request = {
        "protocol_version": 1,
        "request_id": "contract-request",
        "audio_path": "/tmp/audio.wav",
        "model_path": "/tmp/model",
        "output_prefix": "/tmp/transcription",
        "threads": 4,
        "language": "auto",
        "initial_prompt": None,
        "options": {"beam_size": 5, "temperature": [0.0, 0.2]},
        "emit_progress": True,
    }
    jsonschema.validate(request, request_schema)
    invalid_request = dict(request)
    invalid_request["options"] = {"unsupported_option": True}
    assert not jsonschema.Draft202012Validator(request_schema).is_valid(invalid_request)

    result_schema = json.loads(
        (ROOT / "schemas" / "protocols" / "v1" / "result.schema.json").read_text(encoding="utf-8")
    )
    result = {
        "protocol_version": 1,
        "result": {"language": "fr"},
        "transcription": [
            {
                "timestamps": {"from": "00:00:00.000", "to": "00:00:01.000"},
                "offsets": {"from": 0, "to": 1000},
                "text": "Bonjour Nemo.",
            }
        ],
    }
    jsonschema.validate(result, result_schema)
    invalid_result = json.loads(json.dumps(result))
    del invalid_result["transcription"][0]["offsets"]["to"]
    assert not jsonschema.Draft202012Validator(result_schema).is_valid(invalid_result)
