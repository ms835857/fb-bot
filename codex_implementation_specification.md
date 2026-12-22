# Dispatch Web Dashboard — Codex Implementation Specification & Model Routing

**Target Repository:** `ms835857/fb-bot` (Baseline: `main` at `fbf2f10`)\
**Target Architecture:** Local Python 3.12 Backend (`src/dashboard/`) + Vanilla JS/HTML/CSS Web UI (`index.html`, `app.js`, `instagram.js`, `style.css`) + SQLite (WAL) + Playwright (Headed Chromium)\
**Core Mandate:** Human-in-the-loop "roundabout" architecture. The dashboard automates ideation, drafting, media/prompt preparation, and state tracking. Final execution happens **only** via sanctioned Meta Graph APIs (after explicit operator approval) or via guided manual posting inside an isolated, headed Playwright browser session. **Do not build silent headless posting or automated group-posting loops.**

---

## Model Assignment Matrix (Codex Dropdown Guide)

Use the specific model tier assigned below when prompting Codex for each phase to balance architectural reasoning, database safety, and UI speed:

| Phase / Section | Recommended Model | Why This Model |
| :--- | :--- | :--- |
| **Phase 1:** Headed Browser Launcher & Session Isolation | **GPT-6.1 Sol** | Strong OS/process lifecycle handling, Playwright context management, and clean Python subprocess/thread safety without over-engineering. |
| **Phase 2:** Automation Master Switch & Hard Approval Gate | **GPT-6.2 Astra** | Critical safety backbone. Requires strict state-machine reasoning, SQLite transaction fencing, and zero-bug edge-case handling across `jobs.py`. |
| **Phase 3:** Durable Attempt Tracking & IG Recovery Fixes | **GPT-6.2 Astra** | Solves the 4 `EGM_REVIEW.md` audit bugs. Needs deep multi-file architectural reasoning across `instagram.py`, `jobs.py`, and SQLite migrations. |
| **Phase 4:** Dual Content Lab (IG Reel & FB Group Workspaces) | **GPT-6.1 Sol** | Ideal for wiring existing `prompt_compiler` / Gemini structured outputs into new UI tabs (`index.html`, `app.js`, `instagram.js`) and API routes. |
| **Phase 5:** Guided Facebook Group Posting & Pacing Layer | **GPT-6 Sol** | Straightforward integration of clipboard helpers, headed browser navigation, and randomized operator pacing nudges. |
| **Phase 6:** Post Journal, Dry-Run Pipeline & Test Suite | **GPT-6.1 Terra** | Best suited for comprehensive test generation (`pytest`, `respx`/mocked HTTP), audit log schemas, and end-to-end verification suites. |

*(Note: Use **GPT-6.2 Sol** if you want a single unified pass across multiple phases, or **GPT-5.6 Luna** for quick CSS/HTML layout tweaks.)*

---

## Global Architectural Rules for Codex

1. **Web-First Only:** Ignore `desktop-rune/` and `desktop-tauri/`. All UI changes go strictly into `src/dashboard/index.html`, `src/dashboard/style.css`, `src/dashboard/app.js`, and `src/dashboard/instagram.js`.
2. **Respect Existing Storage & Locks:** Use `src/instance.py` XDG paths and SQLite WAL mode. All schema changes must be added as idempotent SQL migrations.
3. **Zero Credential Exposure:** Never store Meta passwords. Browser sessions rely strictly on persistent Chromium `user_data_dir` profiles.
4. **Preserve Existing Tests:** All 40 existing Python tests (`make test`) must continue to pass alongside new regression tests.

---

## Phase 1: Built-in Headed Browser Launcher & Session Detection
**Assigned Model:** `GPT-6.1 Sol`

### Objective
Expose Playwright's persistent Chromium capability directly in the web dashboard as a visible, human-operated companion browser with strict platform isolation.

### Technical Requirements
1. **Isolated Persistent Contexts (`src/browser.py` & new `src/dashboard/browser_manager.py`):**
   - Maintain two separate persistent `user_data_dir` paths under the XDG data directory:
     - `profiles/facebook_operator`
     - `profiles/instagram_operator`
   - Always launch with `headless=False`. Never toggle between headless and headed on these profiles to prevent fingerprint invalidation.
   - Do **not** inject stealth plugins, rotating proxies, or automated login scripts.
2. **Session Health Detection:**
   - Implement non-intrusive session checks for each profile (inspecting persistent cookies such as `c_user` for Facebook and `ds_user_id` for Instagram, or verifying non-login redirect URLs when active).
   - Return status states: `NOT_RUNNING`, `LOGIN_REQUIRED`, `ACTIVE`.
3. **Backend Endpoints (`src/dashboard/__main__.py`):**
   - `GET /api/browser/status` -> Returns active status and session state for both Facebook and Instagram contexts.
   - `POST /api/browser/open` -> Payload `{"platform": "facebook" | "instagram", "url": optional_target_url}`. Launches or focuses the headed browser window at `https://www.facebook.com/groups` or `https://www.instagram.com/` (or the specific group URL).
4. **Frontend UI (`index.html`, `app.js`):**
   - Add a persistent top-bar **Browser Companion** widget with two buttons: **"Open Facebook"** and **"Open Instagram"**, showing live session badges (`Session Active` vs `Login Needed`).

---

## Phase 2: Automation Master Switch & Hard Approval Gate
**Assigned Model:** `GPT-6.2 Astra`

### Objective
Establish a global kill-switch (`automation_master`) and enforce cryptographic/timestamped human approval before any external API publication can execute.

### Technical Requirements
1. **Database Migrations:**
   - Add `automation_master` (boolean, default `0` / OFF on cold boot unless explicitly persisted as `1`) to `settings`.
   - Extend both `drafts` (Facebook) and `ig_posts` (Instagram) tables with:
     - `approval_state` (`DRAFT`, `PENDING_APPROVAL`, `APPROVED`, `REVOKED`)
     - `approved_at` (ISO-8601 UTC timestamp, nullable)
     - `approved_by` (string, e.g., `"owner"`, nullable)
     - `approved_payload_hash` (SHA-256 of caption + media path + audio ID + target destination)
2. **Approval Invalidation Rule:**
   - Any `POST` edit to a draft's caption, media file, audio selection, or target destination **must** reset `approval_state = 'DRAFT'`, clear `approved_at`, and clear `approved_payload_hash`.
3. **Job Runner Hard Gate (`src/dashboard/jobs.py`):**
   - Before claiming or executing any publish job (`ig_publish`, `fb_page_publish`), check `settings.automation_master`.
   - If `automation_master` is `False`, transition due publish jobs to `paused_by_operator` without calling Meta APIs.
   - Verify `approval_state == 'APPROVED'` and recompute the SHA-256 payload hash against `approved_payload_hash`. On mismatch, route to `REVIEW` with error `APPROVAL_HASH_MISMATCH`.
4. **Frontend UI (`index.html`, `style.css`, `app.js`):**
   - Prominent top-level **Automation Master** toggle switch:
     - **ON (Green):** `AUTOMATION ACTIVE — Approved API jobs eligible`
     - **OFF (Grey):** `MANUAL ONLY — All background publishing paused`
   - Display queue badges indicating jobs held in `paused_by_operator`.

---

## Phase 3: Durable Publication Attempt Model & IG Recovery Fixes
**Assigned Model:** `GPT-6.2 Astra`

### Objective
Eliminate all four recovery vulnerabilities identified in `EGM_REVIEW.md` by replacing heuristic caption/time matching with a state-tracked `publication_attempts` ledger.

### Bugs to Fix (`EGM_REVIEW.md`)
1. Wrong Reel matched by caption/time heuristic during recovery.
2. Manual reconciliation resolving a post while leaving its `jobs` row stuck in `REVIEW`.
3. Preflight failures consuming the daily Instagram publishing slot before upload begins.
4. Recovery overwriting actual publication time with review resolution time, skewing 1h/24h/7d Insights schedules.

### Technical Requirements
1. **New SQLite Table (`publication_attempts`):**
   ```sql
   CREATE TABLE IF NOT EXISTS publication_attempts (
       attempt_id TEXT PRIMARY KEY,
       job_id TEXT NOT NULL,
       platform TEXT NOT NULL, -- 'instagram' | 'facebook_page'
       post_record_id TEXT NOT NULL,
       approved_payload_hash TEXT NOT NULL,
       preflight_passed_at TEXT,
       container_id TEXT,
       publish_requested_at TEXT,
       published_media_id TEXT,
       actual_published_at TEXT,
       status TEXT NOT NULL, -- 'PREFLIGHT_FAILED' | 'CONTAINER_CREATED' | 'PUBLISH_UNCERTAIN' | 'PUBLISHED' | 'FAILED'
       evidence_json TEXT,
       created_at TEXT NOT NULL,
       updated_at TEXT NOT NULL
   );
   ```
2. **Execution Flow Refactor (`src/dashboard/instagram.py` & `jobs.py`):**
   - **Step A (Preflight):** Validate token, quota, and local MP4 existence *before* reserving/consuming the daily slot. If preflight fails, mark attempt `PREFLIGHT_FAILED` and release the daily slot.
   - **Step B (Container & Upload):** Create IG container, persist `container_id` immediately in `publication_attempts`, upload MP4, and poll container status until `FINISHED`.
   - **Step C (Publish & Verify):** Record `publish_requested_at` right before calling `media_publish`. On network timeout or ambiguous response, set status to `PUBLISH_UNCERTAIN` and route job to `REVIEW`—**never auto-retry `media_publish`**.
   - **Step D (Deterministic Reconciliation):** Query the specific `container_id` status endpoint (`status_code`, `id`) rather than guessing from recent profile media captions.
   - **Step E (Unified Resolution):** When an operator resolves a `REVIEW` item manually (or via container verification), atomically update `publication_attempts`, `ig_posts` (using `actual_published_at`), close the linked `jobs` row as `COMPLETED`, and schedule 1h/24h/7d Insights jobs anchored strictly to `actual_published_at`.

---

## Phase 4: Dual Content Lab (Instagram Reels vs. Facebook Groups)
**Assigned Model:** `GPT-6.1 Sol`

### Objective
Separate ideation from platform-specific drafting so one core idea can spawn distinct, platform-native drafts without cross-posting identical copy.

### Technical Requirements
1. **Content Lab Data Model:**
   - Create an `ideas` table (`idea_id`, `niche`, `title`, `hook`, `angle`, `rating`, `status`, `created_at`) decoupled from `drafts` and `ig_posts`.
   - Allow an idea to spawn:
     - An **Instagram Reel Draft** (`ig_posts`)
     - One or more **Facebook Group Drafts** (`drafts`)
2. **Instagram Reel Workspace (`instagram.js` & `prompt_compiler`):**
   - Wire existing `src/dashboard/prompt_compiler/` + Gemini AI Studio free-tier text generation to output structured Reel blueprints:
     - `hook_0_3s`
     - `scenes` (array of visual prompts ready to copy into Gemini/Veo web UI, 9:16 aspect ratio)
     - `on_screen_text`
     - `voiceover_script`
     - `caption`, `hashtags`, and `first_comment`
   - **Advisory Audio Selector:** Display cached Meta Audio API search results (track title, artist, duration, preview link) with an explicit UI notice: *"Confirm track availability in the Instagram mobile app before final approval."*
   - **Media Binding:** Accept local MP4 upload (generated externally via Gemini/Veo or local renderer) and bind it to the draft prior to approval.
3. **Facebook Group Workspace (`app.js`):**
   - Require selecting a target group from the saved `groups` directory first; inject that group's saved `rules`, `audience`, and `tone` into the Gemini prompt.
   - Generate text-first conversational group copy + a standalone **"Copy Image/Video Prompt"** block (e.g., trucking dispatch graphics/text cards) for external generation in Gemini.

---

## Phase 5: Guided Facebook Group Posting & Human Pacing Layer
**Assigned Model:** `GPT-6 Sol`

### Objective
Provide a compliant, semi-automated "roundabout" workflow for Facebook Groups (since `publish_to_groups` API is deprecated) with built-in anti-spam pacing nudges.

### Technical Requirements
1. **Guided Post Execution Flow:**
   - Once a Facebook Group draft is `APPROVED`, enable a **"Launch Guided Post"** button on the draft card.
   - Clicking **"Launch Guided Post"** calls `POST /api/facebook/guided-post/prepare`:
     1. Copies the approved group text to the system clipboard (or exposes a one-click browser clipboard copy + local file path display for any attached image/video).
     2. Opens the target `group_url` inside the headed `facebook_operator` Playwright browser.
     3. Displays a non-blocking modal/drawer in the dashboard: *"Paste text and attach media in the open browser window, click Post in Facebook, then confirm below."*
2. **Lightweight Post Confirmation:**
   - Provide **"Mark as Published"** (with optional paste field for the resulting Facebook post URL) and **"Pending Group Admin Approval"** buttons.
3. **Human Pacing Layer:**
   - Track timestamps of recent guided group posts in SQLite.
   - If the operator initiates a guided group post within a randomized window (e.g., `< 6 to 12 minutes`) of the previous group post, display a soft compliance warning:
     > *"Pacing Nudge: You posted to [Previous Group] X minutes ago. Consider waiting a few more minutes and ensuring this copy differs significantly before posting."*
   - Add a similarity check (e.g., Jaccard / SequenceMatcher ratio > `0.65`) against the last 5 group posts and warn if copy is too similar.

---

## Phase 6: Post Journal, Dry-Run Mode & Verification Suite
**Assigned Model:** `GPT-6.1 Terra`

### Objective
Add an immutable audit trail (`post_journal`), a zero-side-effect `dry_run` mode, and offline integration tests covering all new state transitions.

### Technical Requirements
1. **Immutable Post Journal (`post_journal` table):**
   - Record every completed publication (API or guided manual):
     - `journal_id`, `platform` (`instagram_reel` | `facebook_group` | `facebook_page`), `execution_mode` (`API_SANCTIONED` | `GUIDED_MANUAL`), `destination_id`, `post_url`, `published_at`, `caption_sha256`, `media_sha256`, `attempt_id`.
   - Expose a searchable/exportable **Post Journal** tab in the web UI.
2. **Pipeline Dry-Run Mode:**
   - Add a `dry_run_mode` toggle in Settings.
   - When enabled, approved jobs run through preflight, hash verification, and slot checks, then stop right before external HTTP calls or browser launches—writing a structured dry-run audit report to `telemetry.py` / UI logs.
3. **Automated Test Suite (`tests/`):**
   - Add `pytest` tests covering:
     - `automation_master = False` blocking `jobs.py` execution into `paused_by_operator`.
     - Editing an approved draft invalidating `approved_payload_hash`.
     - Instagram preflight failure preserving the daily slot.
     - `PUBLISH_UNCERTAIN` recovery resolving via `container_id` without duplicate `media_publish` calls and anchoring Insights to `actual_published_at`.
     - Pacing nudge and duplicate-copy similarity warnings for Facebook Groups.