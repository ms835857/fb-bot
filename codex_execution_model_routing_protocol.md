# Codex Execution & Model-Routing Protocol (ChatGPT Plus Budget Optimization)

**Purpose:** Maximize ChatGPT Plus usage efficiency while maintaining high code quality across all phases of `docs/DISPATCH_2.0_MASTER.md`.
**Target Agent:** Codex
**Rule:** You MUST obey the **Mandatory Hard Stop Protocol** whenever the required model/effort tier changes. Never continue executing a task that belongs to a different slider tier without stopping and instructing the user to switch models.

---

## 1. Available Model & Effort Tiers (Slider Reference)

Your UI provides 5 exact positions on the model/reasoning slider (left to right):

| Slider Position | Model & Effort | Cost / Quota Impact | Best Used For |
| :--- | :--- | :--- | :--- |
| **1 (Far Left)** | **GPT-6 Luna `High`** | Lowest quota burn; fast, high-reasoning on localized tasks | Fixing test fixtures, writing unit/compliance tests, YAML/JSON configs, simple CRUD endpoints, styling tweaks, boilerplate scaffolding. |
| **2** | **GPT-6.2 Sol `Light`** | Low-Moderate quota burn; balanced speed & multi-file awareness | Standard feature wiring, React UI screens, simple Python adapters (Pexels, Kokoro/Piper), CLI commands, CSV/Markdown file writers. |
| **3 (Center)** | **GPT-6.2 Sol `Medium`** | Moderate quota burn; strong architectural & cross-module logic | SQLite schema migrations, `systemd` + `sd_notify` lifecycle state machine, Tauri 2 Rust tray/sidecar setup, Video Prompt Compiler emitters & lint rules, FFmpeg filter graphs. |
| **4** | **GPT-6.2 Astra `Light`** | High quota burn; deep reasoning for external APIs & edge cases | Instagram Graph API container/poll/publish flow, Facebook Page scheduling, ambiguous-response reconciliation, Insights poller, OpenAPI client generation. |
| **5 (Far Right)** | **GPT-6.2 Astra `Medium`** | Highest quota burn; reserve strictly for mission-critical concurrency & audits | SQLite WAL `BEGIN IMMEDIATE` lease/fencing queue, DST/crash recovery logic, Elephant-Goldfish security/compliance audits (`EGM_REVIEW.md`), final debugging of race conditions. |

---

## 2. Mandatory Hard Stop Protocol (CRITICAL INSTRUCTION FOR CODEX)

1. **Check the Current Phase & Task Table (Section 3)** before writing or modifying any file.
2. **Batch Work Within the Same Tier:** Complete all consecutive tasks assigned to the *current* model tier in a single uninterrupted pass, running tests/linters at the end of the batch.
3. **STOP IMMEDIATELY on Tier Change:** The moment you finish the last task of a tier—or encounter a task assigned to a *different* tier—**STOP EXECUTION IMMEDIATELY**.
4. **Emit the Handoff Banner:** Print the exact block below at the end of your response so the user knows what was verified and which slider position to select next:

```text
====================================================================
🛑 CHECKPOINT REACHED — MODEL SWITCH REQUIRED
====================================================================
✅ Completed: [List tasks finished in this batch]
🧪 Verification: [Test command run & pass/fail summary]
👉 NEXT ACTION FOR USER:
   1. Move the model slider to: [Position # — Exact Model & Effort Name]
   2. Reply with "Continue" to execute: [Next Task IDs & Summary]
====================================================================
```

5. **Never Downgrade or Upgrade Silently:** Do not attempt complex concurrency/API state machines on `Luna High` (causes subtle bugs that waste prompts fixing), and do not waste `Astra` quota on boilerplate UI or YAML files.

---

## 3. Phase-by-Phase Model Routing Schedule

### Phase 0 — Stabilise (Week 1)

| Step | Task (from Master Spec §19) | Required Slider Tier | Stop After? |
| :--- | :--- | :--- | :--- |
| **0.1** | Fix `fake_scan` in `desktop-rune/tests/smoke.py` + add `pytest` compliance tests (§12.6) + `promptfoo.yaml` baseline & `make eval`. | **1 — GPT-6 Luna `High`** | **YES** (Switch to Pos 5) |
| **0.2** | Write `0002_jobs.sql`, SQLite WAL `BEGIN IMMEDIATE` lease/claim loop, idempotency fencing, and port the 4 existing workers to the durable queue. | **5 — GPT-6.2 Astra `Medium`** | **YES** (Switch to Pos 1) |
| **0.3** | Write scheduler crash/lease/DST tests (§12.7) and verify `kill -9` survival. | **1 — GPT-6 Luna `High`** | **YES** (End of Phase 0 — Switch to Pos 3) |

---

### Phase 1 — Control (Weeks 2–4)

| Step | Task (from Master Spec §19) | Required Slider Tier | Stop After? |
| :--- | :--- | :--- | :--- |
| **1.1** | Implement `lifecycle/notify.py` (`sd_notify` + watchdog), pause/drain/resume state machine, and `dispatch.service` systemd unit. | **3 — GPT-6.2 Sol `Medium`** | **NO** (Continue in Pos 3) |
| **1.2** | Scaffold Tauri 2 shell (`TrayIconBuilder`, autostart, `SIGTERM` sidecar lifecycle). | **3 — GPT-6.2 Sol `Medium`** | **YES** (Switch to Pos 2) |
| **1.3** | Build Command Deck React screen (read-only telemetry, CSS sparklines, dual PKT/ET countdown, Start/Pause controls) + restart/CPU tests (§12.8). | **2 — GPT-6.2 Sol `Light`** | **YES** (End of Phase 1 — Switch to Pos 1) |

---

### Phase 2 — Prompt Compiler (Weeks 5–7)

| Step | Task (from Master Spec §19) | Required Slider Tier | Stop After? |
| :--- | :--- | :--- | :--- |
| **2.1** | Create `config/video_models.yaml`, JSON schemas (§16.A1), `prompt_compiler/models.py` (Pydantic validation), and `render_runs` migration. | **1 — GPT-6 Luna `High`** | **YES** (Switch to Pos 3) |
| **2.2** | Implement `ScenePlanner` (Gemini structured JSON + 4-call/day quota guard), `ShotExpander`, all 5 model emitters (`Veo`, `Sora`, `Kling`, `Runway`, `Seedance`), and lint engine (§8.7). | **3 — GPT-6.2 Sol `Medium`** | **YES** (Switch to Pos 2) |
| **2.3** | Implement Render Pack folder writer (§8.8), rating endpoint, and Content Studio + Render Packs React screens. | **2 — GPT-6.2 Sol `Light`** | **YES** (Switch to Pos 1) |
| **2.4** | Write all compiler unit tests (§12.2) and run Promptfoo evals (§12.3). | **1 — GPT-6 Luna `High`** | **YES** (End of Phase 2 — Switch to Pos 2) |

---

### Phase 3 — Local Render (Weeks 8–9)

| Step | Task (from Master Spec §19) | Required Slider Tier | Stop After? |
| :--- | :--- | :--- | :--- |
| **3.1** | Implement `renderer/voiceover.py` (Kokoro + Piper) and `renderer/stock.py` (Pexels + local cache + text-card fallback). | **2 — GPT-6.2 Sol `Light`** | **YES** (Switch to Pos 3) |
| **3.2** | Implement `renderer/compose.py` (FFmpeg filter graph §9.1) and `renderer/captions.py` (`faster-whisper` word timestamps + ASS safe margins). | **3 — GPT-6.2 Sol `Medium`** | **YES** (Switch to Pos 1) |
| **3.3** | Implement `ffprobe` media golden-file tests (§12.5: codec, LUFS, black frames, caption sync, `moov` atom). | **1 — GPT-6 Luna `High`** | **YES** (End of Phase 3 — Switch to Pos 4) |

---

### Phase 4 — Instagram Publish (Weeks 10–12)

| Step | Task (from Master Spec §19) | Required Slider Tier | Stop After? |
| :--- | :--- | :--- | :--- |
| **4.1** | Implement `publishers/instagram.py` (Instagram Login, container create/poll/publish, dynamic quota guard, `needs_review` ambiguous reconciliation) + Insights poller (§11.2). | **4 — GPT-6.2 Astra `Light`** | **YES** (Switch to Pos 5) |
| **4.2** | Run Elephant-Goldfish security & compliance audit (`EGM_REVIEW.md` §12.4) on `publishers/instagram.py` and the scheduler reconciliation path. | **5 — GPT-6.2 Astra `Medium`** | **YES** (Switch to Pos 2) |
| **4.3** | Build Approvals, Calendar, Insights, and Connections React screens + `respx` integration tests. | **2 — GPT-6.2 Sol `Light`** | **YES** (End of Phase 4 — Switch to Pos 4) |

---

### Phase 5 — Facebook Page (Weeks 13–14)

| Step | Task (from Master Spec §19) | Required Slider Tier | Stop After? |
| :--- | :--- | :--- | :--- |
| **5.1** | Implement `publishers/facebook_page.py` (`scheduled_publish_time` 10m–30d window, ambiguous-response reconciliation) and Publish Kit exporter (§10.3). | **4 — GPT-6.2 Astra `Light`** | **YES** (Switch to Pos 2) |
| **5.2** | Wire Facebook Page scheduling into Calendar UI and add `respx` integration tests. | **2 — GPT-6.2 Sol `Light`** | **YES** (End of Phase 5 — Switch to Pos 3) |

---

### Phase 6 — Extensibility (Weeks 15–16)

| Step | Task (from Master Spec §19) | Required Slider Tier | Stop After? |
| :--- | :--- | :--- | :--- |
| **6.1** | Extract dynamic provider registry from `providers.yaml`, path-independent UUID instance identity + drive-mount check (§13.2), and `dispatch backup` encrypted archive command (§13.3). | **3 — GPT-6.2 Sol `Medium`** | **YES** (Switch to Pos 2) |
| **6.2** | Generate TypeScript client from OpenAPI and wire remaining Settings / Jobs & Logs views. | **2 — GPT-6.2 Sol `Light`** | **YES** (Switch to Pos 1) |
| **6.3** | Write `CONTRIBUTING.md` (adapter contract + EGM review template) and run full CI test suite. | **1 — GPT-6 Luna `High`** | **YES** (Project Complete) |

---

## 4. Emergency Bug-Fix & Quota Rules

* **Rule of 2 Failures:** If `Luna High` or `Sol Light` fails to fix a bug after **2 attempts**, STOP immediately and request a switch up to **Pos 3 (`GPT-6.2 Sol Medium`)** or **Pos 4 (`GPT-6.2 Astra Light`)** instead of burning prompts in a loop.
* **Context Hygiene:** At every `STOP` checkpoint, start a fresh Codex thread/session if context length grows large, passing `@docs/DISPATCH_2.0_MASTER.md` and `@docs/CODEX_EXECUTION_PROTOCOL.md` with the exact step number (e.g., *"Execute Step 0.2 per CODEX_EXECUTION_PROTOCOL.md"*).