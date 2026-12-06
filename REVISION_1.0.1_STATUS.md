# Nemo Faster Whisper Worker — revision 1.0.1 status

## Scope

This is a source-level reliability revision of the supplied worker bundle. It addresses the two runtime failures reported on 2026-12-05, tightens request/model/log file handling, and adds regression tests. It is not a published or release-qualified binary bundle.

## Runtime failures addressed

### PyAV `metadata_errors`

`faster-whisper` 1.2.1 still calls `av.open(..., metadata_errors="ignore")`. PyAV 19 removed that argument. Runtime requirements and preflight checks now constrain PyAV to `>=18.1.1,<19`, and refuse incompatible versions before model loading.

### CTranslate2 `generate()` argument types

The reported CTranslate2 binding requires `num_hypotheses` to be an integer and `suppress_tokens` to be `list[int]`.

The worker now:

- normalizes legacy `best_of: null` requests to the API default `5`;
- makes `best_of` a required, bounded integer in the canonical validated model;
- converts faster-whisper's suppressed-token tuple to a validated `list[int]` at the narrow faster-whisper/CTranslate2 compatibility boundary;
- rejects unsupported runtime versions or a changed upstream helper contract before model execution.

## Reliability and safety changes

- Strongly typed protocol/options/job interfaces; no `Any` in production source modules.
- Bounded JSON reads for request/options/model configuration files.
- Rejects symlinks/reparse points and detects file replacement while opening request/model/log files.
- Validates model `config.json` using a bounded, non-following file read.
- Rejects short writes on the JSONL event channel and does not advance event sequence numbers on failed writes.
- Keeps transcript text out of JSONL events and technical logs.
- Keeps exception reports concise; logs stack frames and exception type without dumping large native exception reprs/buffers.
- Uses private POSIX log directory/file permissions (0700/0600), link checks, regular-file checks, daily rotation and bounded retention.
- Writes the final Whisper-compatible JSON to a same-directory temporary file, fsyncs it, and atomically publishes it without overwriting an existing result.

## Dependency intent

`pyproject.toml` now requests these qualified minimums/ranges:

- `faster-whisper >=1.2.1,<2`
- `ctranslate2 >=4.9.2,<5`
- `av >=18.1.1,<19`
- `orjson >=3.13.0,<4`
- `pydantic >=2.14.4,<3`
- development tools include current compatible ranges for Hatchling, pytest, Ruff and JSON Schema.

These ranges must be resolved and locked exactly for each release. The exact installed versions are then captured in the bundle manifest and checked at runtime.

## Verification performed in this environment

Successful:

```text
python -m compileall -q src tests scripts packaging
python -m pytest -q
67 passed
```

The tests include simulated regressions for:

- PyAV 19 rejection before decoding;
- old CTranslate2 rejection;
- `best_of` being an integer at the native generation boundary;
- tuple-to-list normalization for suppressed tokens;
- idempotent compatibility patching;
- bounded/symlink-protected model configuration reads;
- event short-write handling;
- private POSIX log permissions and symlink rejection.

## Release blockers / limitations

1. `uv.lock` could not be regenerated in this environment because DNS access to `pypi.org` failed. It still contains the old 1.0.0 resolution (including PyAV 16.1.0 and CTranslate2 4.9.1) and does **not** match the revised `pyproject.toml`. Do not run `uv sync --locked`, build, or publish from this snapshot until the lock is regenerated online.
2. Do not hand-edit `uv.lock`. In a network-enabled checkout, run:

   ```bash
   uv lock --upgrade
   uv sync --locked --group dev
   ./scripts/check.sh
   ```

   Review and commit the generated lockfile.
3. This environment did not have faster-whisper, CTranslate2, PyAV, Ruff or Cargo installed. The 67 tests ran with the preinstalled Pydantic 2.13.5, orjson 3.11.9 and pytest 9.0.2, which are older than the revised minimums for Pydantic/orjson and the requested pytest development range. The tests are unit/contract tests with stubs at the native boundary; they are not a real transcription test against the bundled native libraries. Re-run the full suite after refreshing the lockfile so it uses the newly qualified versions.
4. A real smoke transcription with a local model is still required on each official target: Linux x86-64, Windows x86-64, macOS Intel x86-64 and macOS Apple Silicon ARM64.
5. Check the Nemo macOS minimum before qualification: the published PyAV 18.1.1 Apple Silicon wheel is tagged for macOS 14.0+, so an older Nemo deployment target may require building PyAV for the appropriate deployment target or selecting another qualified build strategy.

## Version

Source package and launcher metadata are marked `1.0.1`. This is a candidate source revision only; release readiness depends on the lock refresh and real per-platform bundle/transcription tests above.
