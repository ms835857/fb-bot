# Contributing to Dispatch Desktop

Dispatch Desktop is a local-first publishing and workflow application. Changes must keep human approval for publishing, preserve durable scheduler state, and use official platform APIs for supported destinations. Personal-profile and group publishing stays assisted and user-operated.

## Adding a publisher adapter

1. Implement the interface below in a focused module.

```python
from datetime import datetime
from typing import Protocol

class Asset(Protocol):
    path: str
    caption: str

class PublishResult(Protocol):
    state: str
    remote_id: str | None
    reason: str | None

class Publisher(Protocol):
    name: str

    def preflight(self, asset: Asset) -> list[str]: ...
    def publish(self, asset: Asset, when: datetime) -> PublishResult: ...
    def reconcile(self, key: str) -> PublishResult | None: ...
```

2. Register the fully qualified class name in `config/providers.yaml`. The registry is loaded at application startup. Keep credentials in the existing private credentials store and never put tokens in configuration.
3. Require an approved asset before any publication call. Validate destination, media, permissions, and current platform quota during preflight.
4. Persist the remote request identity before actions that could be retried. On an ambiguous response, mark the job for review and reconcile with the platform before another publish request.
5. Store absent metrics as unknown and retain a reason. Do not replace missing values with zero.
6. Add tests for approval gates, API errors, timeouts, duplicate jobs, restart recovery, ambiguous responses, and the adapter's normal success path. Use mocked platform calls for tests.

## Adding a video prompt emitter

Implement `emit(plan)` and `lint(pack)`, register its model metadata in the video model configuration, and test required fields, platform duration limits, unsupported options, and caption safe areas.

## Review record

Create an `EGM_REVIEW.md` beside a substantial adapter or workflow change.

### Spec

- Inputs and outputs
- Invariants
- Failure modes
- Out of scope

### Goldfish review passes

Review the spec and code diff independently for:

1. Correctness and counterexamples against each invariant.
2. Timeouts, rate limits, crashes, partial writes, retries, and duplicate execution.
3. Secret handling, personal data, path traversal, and unsafe file handling.
4. Approval enforcement and platform policy boundaries.
5. The weakest uncovered branch and a focused regression test.

Record findings with severity, evidence, and a concrete correction. Resolve high severity findings before merging. Record unverified live platform behavior explicitly.

## Local checks

Run `make test` for the Python suite and `npm run build` from `desktop-tauri` for the desktop frontend. Use the CI workflow as the release baseline. Never put API tokens, cookies, or private account data into fixtures or logs.
