# Dispatch web dashboard implementation change report

**Scope:** Work performed after the request to implement `codex_implementation_specification.md`, covering Phases 1–6.\
**Repository:** `fb-profile-setup-bot` / `ms835857/fb-bot`.\
**Reference baseline:** The specification names `main` at `fbf2f10`. This report describes the present working tree relative to that baseline.\
**Status:** Changes exist locally and are uncommitted. Live Meta publishing was not exercised during this work.

## Executive status

The web dashboard gained an operator browser companion, persisted approval gates, Instagram publication attempt tracking, a shared Content Lab, guided Facebook group posting, and a post journal with dry-run controls. The latest full test run had **55 passes and one failure**. The failed cleanup scheduling test expects its next-run timestamp to be within three seconds of the assertion. Its result was 3.35 seconds outside the tolerance and it failed again when isolated. The new journal and dry-run focused tests passed. Full-suite verification remains open.

## Phase 1 — Browser Companion

**Changed:** `src/dashboard/browser_manager.py`, `src/dashboard/__main__.py`, `src/dashboard/index.html`, `src/dashboard/app.js`, `README.md`; added `tests/test_browser_manager.py`.

- Added separate persistent Chromium profiles under the dashboard data directory at `profiles/facebook_operator` and `profiles/instagram_operator`.
- Added a visible browser launcher and session badges to the dashboard header. Facebook and Instagram windows use separate headed Playwright contexts. Session state checks use the relevant session cookie and report `NOT_RUNNING`, `LOGIN_REQUIRED`, or `ACTIVE` without returning cookie values to the UI.
- Added `GET /api/browser/status` and `POST /api/browser/open`. Destination validation permits only the platform home page or a validated Facebook group URL.
- The server closes its browser workers during shutdown.

**Tested:** Browser manager tests cover destination validation, profile isolation/reuse, and cookie-based session state. A temporary local browser check exercised the dashboard switch in Chromium, and later a temporary browser check exercised Content Lab navigation. Those checks did not sign into a real account.

## Phase 2 — Automation Master and approvals

**Changed:** `src/dashboard/approvals.py`, migration `0004_approvals.sql`, dashboard backend and UI, `src/dashboard/facebook_pages.py`, `src/dashboard/instagram.py`, `src/dashboard/jobs.py`, `tests/test_compliance.py`, and `tests/test_publish_recovery.py`.

- Added a persisted `automation_master` setting that defaults off. The top bar shows whether approved API work is eligible and how many publishing jobs are held.
- Added timestamped owner approval and SHA-256 payload snapshots to Facebook drafts and Instagram posts. The hash includes content and destination fields. SQLite triggers invalidate approvals when those fields change.
- Facebook Page and Instagram API publication recheck the approval snapshot before sending. Scheduled Instagram jobs are held in `paused_by_operator` while the master switch is off. A mismatch sends the item back for review.
- Existing approved drafts were reset to review/draft by the migration and require new approval.

**Tested:** Rejection without approval, approval invalidation, the held queue across restart, and ambiguous Page publication handling. A local Chromium check verified the switch's on/off display and persistence through reload. No Meta publication request was sent as part of that browser check.

## Phase 3 — Instagram attempt ledger and recovery

**Changed:** migration `0005_attempts.sql`, `src/dashboard/instagram.py`, `src/dashboard/jobs.py`, `src/dashboard/instagram.js`, and `tests/test_publish_recovery.py`.

- Added `publication_attempts` with a durable attempt ID, linked job, payload hash, preflight time, container ID, publication request time, status, evidence, media ID, and actual publication time.
- Moved the daily slot reservation after local MP4 and remote quota preflight. A preflight failure records `PREFLIGHT_FAILED` without consuming the slot.
- Persists the container before upload and persists `publish_requested_at` before calling `media_publish`. An ambiguous result stays in review and does not trigger an automatic second publish request.
- Reconciliation queries the recorded container ID. When Meta confirms publication without enough evidence to identify the media, the UI can ask for the exact Reel link. After identifying the media, it reads Meta's timestamp and schedules 1-hour, 24-hour, and 7-day Insights from that timestamp. The linked job is closed with the post resolution.

**Tested:** A simulated timeout after one `media_publish` call, container-based reconciliation, no caption/time attribution, linked-job completion, and Insights offsets from a fixed Meta timestamp. These are offline simulated responses. Real account permissions and Meta's production responses remain unverified.

## Phase 4 — Shared Content Lab

**Changed:** migration `0006_content_lab.sql`, `src/dashboard/content_lab.py`, `src/dashboard/prompt_compiler/models.py`, dashboard backend and UI, Instagram UI, `README.md`, and `tests/test_content_lab.py`.

- Added a shared idea library with niche, title, hook, angle, rating, status, and creation time. One idea can create an Instagram Reel draft and multiple Facebook group drafts.
- Reel generation uses the existing Gemini scene planner and saves a structured vertical blueprint with scenes, on-screen text, voiceover, caption, hashtags, first comment, and audio notes. The generated MP4 is uploaded separately and bound to the draft before approval.
- Facebook group generation requires a saved group. Its rules, audience, and tone are passed to Gemini; the result contains group copy and a separate image/video prompt.
- Added cached audio advice with title, artist, duration when supplied, and an allowed preview URL. The UI reminds the operator to verify availability in Instagram before approval.

**Tested:** A group must be selected before AI generation, group context reaches the prompt, drafts persist, one idea can spawn drafts for both platforms, and rating/archiving work. A local Chromium check verified idea creation, switching to the Instagram view, persistence after reload, and absence of browser script errors. AI responses were mocked; live Gemini generation was not verified here.

## Phase 5 — Guided group posting

**Changed:** migration `0007_guided_posts.sql`, `src/dashboard/guided_posts.py`, dashboard backend and UI, styles, `README.md`, and `tests/test_guided_posts.py`.

- Approved Facebook group drafts show **Launch Guided Post**. The prepare endpoint verifies the approved text and group URL, opens the group in the headed Facebook operator browser, and displays the text and group rules in a dashboard dialog. The operator copies the text and confirms Published or Pending Admin Approval after posting.
- Confirmed group outcomes are stored with draft, group, copy, and confirmation time. A recent confirmation triggers a soft timing suggestion within a randomized 6–12 minute window. Copy similarity above 0.65 against the last five confirmations triggers another suggestion.
- Group lookup uses the approved destination URL. That matters because existing approved drafts need not store a group ID in `suggestion`.

**Tested:** Unapproved drafts cannot launch, approved destination opens, pending-to-published confirmation is recorded once, and timing/similarity warnings appear. Browser opening was mocked in this test. A live group submission was not performed.

## Phase 6 — Journal and dry-run controls

**Changed:** migration `0008_journal.sql`, `src/dashboard/journal.py`, dashboard backend and UI, Page/Instagram/group publishing paths, `README.md`, and `tests/test_journal_dryrun.py`.

- Added an append-only `post_journal` with platform, mode, destination, URL, publication time when known, caption hash, media hash when a local file exists, attempt ID, and a unique source key. Database triggers reject updates and deletes. The Post Journal view supports search and JSON export.
- Added a persisted dry-run toggle and `dry_run_audit` table. Local approval, schedule, and media checks can produce a report without a publish request or guided browser launch. Instagram quota is reported as unchecked in dry-run because quota inspection requires Meta HTTP. Simulated scheduled jobs are marked with `DRY_RUN` and returned to the queue when dry-run mode is disabled.
- Publication paths add journal entries for confirmed Instagram Reels, Facebook Page posts, and operator-confirmed Facebook group posts. A missing actual timestamp remains unknown in the journal.

**Tested:** Group dry-run did not open a browser, Instagram dry-run did not call Meta or consume the daily slot, and the journal rejected deletion. The focused Phase 6 tests passed, 2/2. Live API publication, a real journal entry from Meta, and the complete end-to-end browser handoff remain unverified.

## Verification record

| Check | Outcome | What it proves |
| --- | --- | --- |
| Phase 2/3 full suite | 51 passed | Existing tests plus approval and recovery tests passed at that point. |
| Phase 4 Content Lab focused tests | 2 passed | Shared ideas and platform draft persistence with mocked AI. |
| Phase 4 local Chromium check | Passed | Idea creation, route change, reload persistence, and no page script errors in the tested flow. |
| Phase 5 full suite | 54 passed | Guided posting test and then-current regression suite passed. |
| Phase 6 focused journal/dry-run tests | 2 passed | Dry-run side effects and journal immutability for tested paths. |
| Latest Phase 6 full suite | **55 passed, 1 failed** | One cleanup timer test failed on a 3-second timing tolerance. It failed again in isolation. The remaining tests passed. |
| Syntax and diff checks | Passed during implementation | JavaScript syntax, Python compilation, and `git diff --check` passed after edits. |

The latest full-suite failure is in `tests/test_cleanup_schedule.py::ImmediateCleanupTest::test_immediate_batches_keep_limits_and_reset_timers`. It measured a next-run time 3.35 seconds away from `time.time() + INTERVAL`, exceeding the test's 3-second tolerance. The test involves a deliberately concurrent cleanup worker. This report does not claim the timer behavior is correct or incorrect until that timing assumption and implementation are reviewed.

## Current files and storage

- UI entry points: `src/dashboard/index.html`, `app.js`, `instagram.js`, and `style.css`.
- Backend entry point and routes: `src/dashboard/__main__.py`.
- Publishing: `instagram.py`, `facebook_pages.py`, and `jobs.py`.
- New services: `browser_manager.py`, `approvals.py`, `content_lab.py`, `guided_posts.py`, and `journal.py`.
- New idempotent migrations: `src/dashboard/migrations/0004_approvals.sql` through `0008_journal.sql`, applied through a migration journal at dashboard startup.
- Tests: `tests/test_browser_manager.py`, `test_publish_recovery.py`, `test_content_lab.py`, `test_guided_posts.py`, and `test_journal_dryrun.py`, plus updated `test_compliance.py`.
- Existing local state remains SQLite under `dashboard_data/dispatch.sqlite3` by default. Migration changes are applied when the dashboard starts with a database that has not received them.

## Open verification and implementation limits

1. Resolve the cleanup timer test failure and rerun the suite. It is outside the new publishing paths but blocks a clean full-suite result.
2. Exercise live Gemini generation, Meta audio retrieval, Instagram Reel publishing/recovery, and Facebook Page publication with a suitable test account and approved draft. Offline mocks establish local state behavior only.
3. Exercise the guided group handoff in a signed-in headed Facebook session, then verify manual confirmation and journal output. No live group post was sent during this implementation.
4. Instagram dry-run does not validate live Meta quota. Its report explicitly labels quota as unchecked. The dry-run report is stored in `dry_run_audit` and shown in the journal view, rather than in `telemetry.py`.
5. The Post Journal only contains events recorded after the migration. Existing historical publications were not backfilled, since reliable remote evidence is unavailable in the local records.
6. The checkout currently lacks `config.yaml`, which caused the Facebook cleanup panel to fail in an earlier temporary browser check. This did not block the later Content Lab browser check, which supplied a temporary config stub. The project configuration must be restored or the cleanup panel adjusted before claiming that panel works in this checkout.

## Working tree note

At the time of this report, the changes above were uncommitted. The working tree also contained untracked cleanup CSVs and profile intro images. Those files were not created as part of Phases 1–6 and are not included in the changed-file inventory. The implementation specification itself was untracked.
