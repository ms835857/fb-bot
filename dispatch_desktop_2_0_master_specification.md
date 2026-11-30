# Dispatch Desktop 2.0 — Master Specification

**Product:** Dispatch Desktop  
**Repository:** `fb-profile-setup-bot`  
**Document version:** 2.0  
**Snapshot:** 29 November 2026  
**Status:** Single source of truth for all 2.0 work  

---

## 0. How to use this document

This file is the complete specification for Dispatch Desktop 2.0. It merges the project research, the architectural decisions, and the implementation plan into one document.

- **Section 2 (Compliance)** is non-negotiable. Every later section depends on it.
- **Section 8 (Video Prompt Compiler)** is the new core feature.
- **Section 12 (Testing)** defines the acceptance gate for every phase.
- **Section 19 (Codex task list)** is the ordered backlog.
- **Section 20 (Sources)** lists every external reference.

When this document conflicts with existing code, this document wins for new work. Existing behaviour is preserved until a migration is explicitly scheduled.

Nothing in this document asks for automated posting to a personal Facebook profile or to Facebook groups. That is deliberate: those actions are not permitted by Meta's terms and would put the owner's account at risk. Autonomous behaviour is confined to official Instagram and Facebook Page APIs. Everything else is assisted-manual.

---

## 1. Project context

### 1.1 What Dispatch is

Dispatch Desktop is a local-only Linux desktop workspace supporting two separate businesses on one laptop:

| Workspace | Business goal | Audience |
| :--- | :--- | :--- |
| **Facebook** | Inbound leads for a US freight dispatch service | US truck drivers and owner-operators |
| **Instagram** | Inbound projects for Digital Handyman (SaaS/automation + CV/LinkedIn/portfolio sites) | US founders and US job seekers |

### 1.2 What exists today

| Layer | Current implementation | Assessment |
| :--- | :--- | :--- |
| Desktop shell | Rune (pinned Git commit), Rust edition 2024 | Pre-release framework; custom patches create upgrade drag |
| Web client | HTML/CSS/JS served by Python | Shares backend but drifts from Rune |
| Backend | Python `ThreadingHTTPServer` on `127.0.0.1:8765`, SQLite | Solid core; workers are bespoke timers with no generic queue |
| Browser | Playwright persistent Chromium | Used for Friends/Groups cleanup; high ToS/ban risk for mutations |
| Publishing | Meta Graph `v27.0` (IG); Page feed (FB) | IG Insights blocked by Graph error 10; Page publish unverified live |
| Media | No in-app video generation | Manual editing is the bottleneck |
| Control | Launcher + autostart | No master pause; no CPU budget; no tray control |

### 1.3 Known open issues

1. **Friends scanner gap:** 277 cards saved vs. 398 header vs. an unreproduced 498. The identities of ~121 entries are unknown. The latest live batch is paused: *"Facebook did not confirm the removal after rechecking."* SQLite: 9 removed, 3 already removed, 267 pending.
2. **Groups cleanup:** Paused; no discovery/ranking/joining pipeline exists.
3. **Facebook Page publish:** Simulated only; no verified live publication.
4. **Instagram Insights:** Blocked by Graph error 10 — token lacks `instagram_business_manage_insights` (or uses a Facebook Login token without the right Page link). 0 snapshots, 0 leads.
5. **Wake up after real power-cycle:** Untested.
6. **AI provider:** `gemini-3.5-flash-lite` hardcoded; past 403/404 errors; no quota/error mapping.
7. **Instance identity:** Derived from DB path; the drive remount (`Disk D` → `Disk D1`) broke the launcher.
8. **Native smoke test:** `fake_scan` returns 2 values while the scanner now returns 3 — fixture mismatch.

### 1.4 Owner's 2.0 goals

1. Professional, futuristic, lightweight UI.
2. Autonomous daily content generation for both accounts.
3. In-app support for producing at least one video and one post daily using the free Gemini tier.
4. Background operation with a real master Start/Stop control.
5. Error-free operation and easy future feature expansion.
6. Clear dashboard for scheduled posts, tasks, and generation status.

---

## 2. Compliance boundary (read before writing any code)

### 2.1 What Meta permits

- **Instagram professional accounts** and **Facebook Pages** have official publishing APIs: create media container → poll status → publish → read Insights.
- **Instagram API with Instagram Login** supports Insights directly (`instagram_business_manage_insights`) without requiring a linked Facebook Page. This is the fix for the current Graph error 10.
- **Facebook Page** supports native scheduling via `scheduled_publish_time`, **between 10 minutes and 30 days** ahead.

### 2.2 What Meta prohibits

Meta's Terms of Service forbid automated collection/actions on Meta Products without permission. Using Playwright against a personal profile for mutations is contractually risky even for the owner's own account. Headless Playwright and Selenium are widely fingerprinted. The practical outcome is account checkpoints, restricted reach, and potential bans — not a bug fixable with selector patches.

### 2.3 The autonomy ladder

| Level | Name | Meaning | Allowed |
| :--- | :--- | :--- | :--- |
| L0 | Manual | Owner writes, renders, posts | Always |
| L1 | Auto-generate | Bot produces script, prompt pack, voiceover, captions, cover | Always |
| L2 | Auto-schedule (API) | Bot queues approved asset and publishes via IG Graph API / FB Page API | Yes, official APIs only |
| L3 | Auto-publish with approval gate | Bot prepares/schedules; human taps Approve before job runs | Yes |
| L4 | Fully autonomous personal-profile / group posting | Browser automation of personal FB mutations | **No** — ToS violation, ban risk |

**Dispatch targets L3.** Every publish path passes through an approval record. The bot may prepare 100% of the asset, but a human approves the external action.

### 2.4 Hard rules for the codebase

1. No HTTP route may mutate a personal Facebook profile.
2. No worker may call a publish adapter without an `approved=true` asset.
3. No retry on an ambiguous publish response. Move the job to `needs_review` and reconcile by reading the destination's recent posts.
4. No credential, token, or session cookie may be written to logs.
5. Every outbound API call must have a timeout and bounded retry policy.
6. The Video Prompt Compiler never calls a video-generation API. It only writes text files.
7. These rules are enforced by tests in Section 12.6. A build that violates them must fail CI.

### 2.5 Why this is the answer to the Codex constraint

Codex refuses tasks that describe circumventing platform protections. This specification does not ask for that. It asks for an official-API publisher, a local prompt generator, a local renderer, and a scheduler with an approval gate. That is a normal, defensible product. Hand this document to Codex as-is; there is nothing to hide.

### 2.6 AI-content labelling

Instagram's 2026 policy requires an "AI-generated profile" label only for accounts featuring an AI-generated person. Using AI tools in the creative process (script, voiceover, editing) does not require the label. If a synthetic presenter is ever generated, add the label; proactive labelling carries no reach penalty.

---

## 3. Executive decisions

| # | Decision | Rationale |
| :--- | :--- | :--- |
| 1 | **Do not build a Veo API integration.** Build a Video Prompt Compiler that emits model-ready prompts for manual generation. | No free Veo API tier; free Gemini key rejects video requests. Manual generation is free, compliant, gives model choice. |
| 2 | **Autonomy is API-only.** IG professional account + FB Page can be scheduled and published automatically. Personal profile and groups remain assisted-manual. | Meta ToS. |
| 3 | **Replace Rune with Tauri 2 + React 19 + Tailwind v4 + shadcn/ui.** | Rune is pre-release; Tauri 2 is stable with first-party tray, autostart, and sidecar support. |
| 4 | **Master control = systemd `--user` unit + `sd_notify` watchdog + CPU/memory ceilings + tray toggle.** | Real Start/Pause/Drain/Stop; frees CPU on demand. |
| 5 | **One durable job queue for everything.** Replace ad-hoc timers with a SQLite `jobs` table using leases and idempotency keys. | Exactly-once across crashes, restarts, and DST. |
| 6 | **One Video Prompt Compiler, many model profiles.** Model-specific rules in YAML, not code. | New video models added without touching the compiler. |
| 7 | **Budget Gemini at 4 calls/day.** One brief+script+shot-list call, one prompt-emission call, two retries/repairs. | Free tier is ~20 RPD on Gemini 3.8 Flash (5 RPM). |

---

## 4. Target architecture

```mermaid
flowchart TB
  subgraph UI["Tauri 2 shell (Rust host)"]
    Tray["Tray: Start / Pause / Drain / Stop"]
    React["React 19 + Tailwind v4 + shadcn/ui"]
    React -->|"typed JSON over localhost"| API
  end

  subgraph Backend["Python sidecar (PyInstaller)"]
    API["HTTP API + OpenAPI"]
    Sched["Scheduler + durable job queue (SQLite WAL)"]
    Content["Content engine"]
    Compiler["Video Prompt Compiler (NEW)"]
    Renderer["Local renderer (FFmpeg/MoviePy)"]
    Pub["Publisher adapters: IG Graph, FB Page"]
    Insights["Insights poller + attribution"]
  end

  DB[(dispatch.sqlite3 WAL + migrations)]
  Packs[/"render-packs/ (prompts, shot lists, continuity)"/]
  Media[/"media/ (MP4, WAV, covers)"/]
  Systemd["systemd --user unit\nType=notify, WatchdogSec, CPUQuota"]

  Systemd --> Backend
  Sched --> Content --> Compiler --> Packs
  Content --> Renderer --> Media
  Content --> Pub
  Pub --> IG["Instagram professional account"]
  Pub --> FB["Facebook Page"]
  Insights --> IG
```

### 4.1 Core modules

| Module | Responsibility |
| :--- | :--- |
| `api/` | HTTP routing, Pydantic models, OpenAPI export |
| `scheduler/` | Job table, claim loop, leases, idempotency, retry/backoff, `needs_review` |
| `content/` | Brief, script, caption/hashtag generation, quality checks |
| `prompt_compiler/` | Scene plan → shot list → model prompts → Render Pack |
| `renderer/` | FFmpeg/MoviePy composition, voiceover, captions, media validation |
| `publishers/` | `InstagramPublisher`, `FacebookPagePublisher`, each with `preflight` / `publish` / `reconcile` |
| `insights/` | Metric polling, snapshot storage, lead attribution |
| `providers/` | AI, TTS, stock, visual adapters registered from `providers.yaml` |
| `lifecycle/` | `systemd` notify, pause/drain state machine, CPU budget |
| `ui/` | Tauri shell and React screens |

---

## 5. Track A — Professional, futuristic, lightweight UI

### 5.1 Framework choice

| Criterion | Rune | Tauri 2 |
| :--- | :--- | :--- |
| Maturity | Pre-release (~5k stars) | Stable 2.12.5 (~112k stars) |
| Ecosystem | Small | First-party tray, autostart, global-shortcut, shell plugins |
| UI model | GPU self-drawn | System WebView + any web frontend |
| Styling velocity | Rust UI code | Tailwind/shadcn — fastest iteration |
| Linux risk | Custom renderer patches | WebKitGTK quirks, well-documented |

**Decision:** Tauri 2 + React 19 + Vite + Tailwind CSS v4 + shadcn/ui. Keep the Python backend unchanged; Tauri talks to it over `http://127.0.0.1:8765`. Run the old Rune app behind `--legacy-ui` for two weeks, then retire it once all screens are covered.

### 5.2 Design language: "command deck"

Futuristic means calm, dense, legible — telemetry, not neon.

```css
:root {
  --bg: #07090d;
  --panel: rgba(16,20,28,.72);
  --panel-border: rgba(120,160,255,.14);
  --text: #e6edf7;
  --muted: #8b98ad;
  --accent-fb: #2f6bff;
  --accent-ig: #e1306c;
  --ok: #2ecc8f; --warn: #f5b84b; --err: #ff5d6c;
  --radius: 14px;
  --font-ui: "Inter", system-ui, sans-serif;
  --font-mono: "JetBrains Mono", monospace;
}
```

**Design rules:**
- One accent colour per workspace (FB blue, IG magenta).
- Motion only for state changes (150–200 ms); respect `prefers-reduced-motion`.
- No chart library on the Command Deck; CSS sparklines only.
- Lazy-load Content Studio and video player behind a route.
- Virtualize lists (TanStack Virtual) — 267+ queue rows.
- **Performance budget:** UI RSS < 180 MB, cold start < 2.5 s, route transition < 100 ms.

### 5.3 Screens

| Screen | Purpose | Must show |
| :--- | :--- | :--- |
| **Command Deck** | Master control | Bot state, CPU/RAM, next publish countdown (PKT + ET), Gemini quota remaining, Start/Pause |
| **Content Studio** | Plan, prompts, preview | Scene timeline, shot list, prompt tabs per model, voiceover waveform, caption preview, "Copy Render Pack" |
| **Render Packs** | Prompt library | All packs, model used, rating, "Open folder", "Duplicate and tweak" |
| **Calendar** | Scheduled + drafts | Week/month grid, dual timezone, drag-to-reschedule, conflict warnings |
| **Approvals** | Human gate | Asset + caption + hashtags + AI-label toggle, Approve / Request changes / Reject |
| **Jobs & Logs** | Observability | Stage, attempt, next run, last error; safe retry only |
| **Insights** | Funnel | Views → profile visits → DMs → leads → wins per Reel; missing shown as "—" |
| **Connections** | Credentials | IG token + scopes, FB Page token + scopes, Gemini key, TTS engine; "Test connection" |
| **Settings** | Budgets | Publish time, timezone, CPU ceiling, max renders/day, AI model ID, video model preference |

---

## 6. Track B — Master control and background operation

### 6.1 State machine

```text
STOPPED ──start──▶ STARTING ──ready──▶ RUNNING
   ▲                                    │
   │                               pause│resume
   │                                    ▼
   └──stop──── DRAINING ◀──pause──── PAUSED
                  │
                  └──all jobs checkpointed──▶ STOPPED
```

- **PAUSED:** Stop claiming jobs, release browser lock, keep API/tray alive at near-zero CPU.
- **DRAINING:** Stop claiming, let the current render/publish finish or checkpoint, then stop.
- **ERROR:** First-class state with a reason and a safe-retry action; never auto-loop on an ambiguous publish.

### 6.2 systemd user unit

File: `~/.config/systemd/user/dispatch.service`

```ini
[Unit]
Description=Dispatch Desktop backend
After=network-online.target
Wants=network-online.target

[Service]
Type=notify
NotifyAccess=main
ExecStart=%h/.local/share/dispatch/venv/bin/python -m dashboard
WorkingDirectory=%h/.local/share/dispatch
Restart=on-failure
RestartSec=5
WatchdogSec=30
Environment=PYTHONUNBUFFERED=1
CPUQuota=40%
MemoryMax=1200M
MemoryHigh=1000M
Nice=10
IOSchedulingClass=best-effort
IOSchedulingPriority=6
KillSignal=SIGTERM
TimeoutStopSec=20

[Install]
WantedBy=default.target
```

`CPUQuota=40%` means 40% of one core. To free the CPU, pause the workers (service stays alive at <5% CPU) rather than changing the quota at runtime; this is more portable.

### 6.3 Watchdog in Python

```python
import os
import socket
import threading
import time

def sd_notify(msg: str) -> None:
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.sendto(msg.encode(), addr)

def watchdog_loop(interval: float = 10.0) -> None:
    while True:
        sd_notify("WATCHDOG=1")
        time.sleep(interval)

sd_notify("READY=1")
sd_notify("STATUS=Scheduler running")
threading.Thread(target=watchdog_loop, daemon=True).start()
```

### 6.4 Tray menu

```text
Dispatch
├── ● Running            (status, disabled)
├── Pause                (Ctrl+Alt+P)
├── Resume
├── Drain & Stop
├── ─────────────
├── Open Command Deck
├── Open Today's Render Pack
├── ─────────────
└── Quit
```

Tauri v2 uses `TrayIconBuilder` (not v1 `SystemTray`). Start/stop the Python sidecar with `SIGTERM` → 3 s wait → cleanup.

### 6.5 Pause behaviour

When paused:
1. Stop all worker threads, release the browser lock, close Playwright.
2. Cancel queued render jobs that haven't started; mark deferred with a reason.
3. Keep HTTP API and tray alive.
4. On resume, recompute `next_run_at` and skip slots older than 2 hours (configurable).

---

## 7. Track C — Content engine

### 7.1 Two production paths

| Path | When to use | What the bot produces | Human action |
| :--- | :--- | :--- | :--- |
| **A. Local render** | Default daily Reel | Script → Kokoro/Piper voiceover → Pexels stock → FFmpeg compose → captions | Approve and publish (API for IG/Page; copy-paste for personal profile) |
| **B. AI video prompt** | Owner wants cinematic/generated clip from Veo/Sora/Kling/Runway/Seedance | Full Render Pack with model-ready prompts, shot list, continuity sheet, negative prompt, reference-frame instructions | Paste prompt into the model's web UI, download clip, drop into Dispatch, approve and publish |

Both paths share the same upstream scene plan. The Video Prompt Compiler is a first-class content adapter, not a side feature.

### 7.2 Gemini budget

| Call | Purpose | When |
| :--- | :--- | :--- |
| 1 | Brief + scene plan + shot list + caption + hashtags (structured JSON) | Once per day |
| 2 | Prompt emission for the chosen model | Once per day, only if the deterministic template needs enrichment |
| 3 | Repair | Only if schema validation fails |
| 4 | Reserve | Quota safety |

**Total:** 4 calls/day. This fits the ~20 RPD free tier of Gemini 3.8 Flash with room for retries.

### 7.3 Model configuration

Model IDs live in settings, not code. On startup, probe the configured model once and surface a clear error if unavailable.

| Provider | Use | Notes |
| :--- | :--- | :--- |
| **Gemini 3.8 Flash** | Brief, scene plan, captions, hashtags | Free tier ~20 RPD; structured JSON via `response_mime_type="application/json"` and `response_schema` |
| **Kokoro-82M** | Voiceover (default) | ~115 MB, CPU-friendly |
| **Piper** | Voiceover (low-RAM) | ~63 MB, sub-100 ms |
| **Gemini TTS** | Hero voiceover | Optional, quota permitting |
| **Pexels** | Stock visuals | 200 req/hour, 20k/month |

---

## 8. The Video Prompt Compiler (NEW — core feature)

### 8.1 Purpose

Given a brief such as *"US SaaS founders, angle: three automations to ship before hiring, 30 s Reel"*, the compiler emits everything a human needs to generate a high-quality video manually in any major model, without the owner having to learn prompt engineering.

It does not call a video API. It writes files.

### 8.2 Pipeline

```text
Brief
  → Scene Plan (JSON)                 [Gemini call 1, structured output]
  → Shot List (timed, per-beat)
  → Continuity Sheet (characters, props, locations, wardrobe)
  → Model Prompt Emission             [deterministic templates + Gemini call 2 only if needed]
  → Lint (per-model rules)
  → Render Pack (folder of copy-paste artifacts)
  → Owner generates clips manually
  → Owner drops clips back into Dispatch
  → Assembly (FFmpeg concat, voiceover, captions, music)
  → Approval → Publish
```

### 8.3 Scene Plan schema

```json
{
  "version": "1.0",
  "workspace": "instagram",
  "platform": "reels",
  "audience": "US SaaS founders",
  "angle": "Three automations every 5-person SaaS should ship before hiring",
  "goal": "saves and profile visits",
  "total_duration_sec": 38,
  "aspect_ratio": "9:16",
  "fps": 30,
  "tone": "direct, practical, no hype",
  "hook": "Your SaaS is leaking hours you already pay for.",
  "cta": "Save this before your next hire.",
  "scenes": [
    {
      "id": "s1",
      "start": 0.0,
      "end": 4.5,
      "beat": "hook",
      "voiceover": "Your SaaS is leaking hours you already pay for.",
      "shot_size": "medium close-up",
      "camera_motion": "slow push in",
      "subject_action": "founder looks up from laptop, tired but alert",
      "environment": "dim home office, one warm lamp, laptop glow",
      "lighting": "warm key from screen, cool fill from window",
      "visual_type": "ai_video",
      "on_screen_text": "Your SaaS is leaking hours.",
      "transition_out": "cut"
    }
  ],
  "caption": "Three automations to ship before your next hire. Save this.",
  "hashtags": ["#saas", "#automation", "#founders"],
  "cover_text": "3 automations before your next hire",
  "music_note": "low tension bed, no vocals under voiceover",
  "ai_label_required": false
}
```

**Validation rules:**
- `scenes` must not overlap; `end > start`.
- Sum of scene durations must be within $\pm 0.5\text{ s}$ of `total_duration_sec`.
- Every scene must have `voiceover`, `shot_size`, `camera_motion`, `subject_action`, `environment`.
- `total_duration_sec` must be 15–90 for Reels.
- If `ai_label_required` is `true`, the caption builder must prepend the AI label.

### 8.4 Shot schema

Each scene expands into one or more shots. A shot is the unit a video model generates.

```json
{
  "shot_id": "s1-a",
  "scene_id": "s1",
  "start": 0.0,
  "end": 4.5,
  "duration_sec": 4.5,
  "shot_size": "medium close-up",
  "angle": "eye level",
  "lens": "35mm",
  "depth_of_field": "shallow",
  "camera_motion": "slow dolly in",
  "subject": "founder",
  "subject_action": "looks up from laptop, exhales, rubs eyes",
  "environment": "dim home office at night",
  "lighting": "warm laptop key, cool window fill",
  "palette": "warm amber and deep blue",
  "audio": "laptop fan hum, distant traffic",
  "dialogue": null,
  "transition_in": "cut",
  "transition_out": "cut",
  "negative": ["text artifacts", "extra fingers", "warped face", "flicker"]
}
```

### 8.5 Model profiles (YAML, not code)

File: `config/video_models.yaml`

```yaml
veo-3.1:
  display_name: "Google Veo 3.1"
  prompt_format: "json"
  max_clip_sec: 8
  allowed_durations: [4, 6, 8]
  aspect_ratios: ["16:9", "9:16"]
  native_audio: true
  dialogue_max_sec: 8
  negative_prompt: false
  json_schema: "schemas/veo.json"
  notes: "Lead with subject and camera. Dialogue in double quotes with a lead-in verb. SFX/Audio labels supported."

sora-2:
  display_name: "OpenAI Sora 2"
  prompt_format: "storyboard_prose"
  max_clip_sec: 20
  allowed_durations: [4, 8, 12, 16, 20]
  sizes: ["720x1280", "1280x720", "1024x1792", "1792x1024", "1080x1920", "1920x1080"]
  native_audio: true
  negative_prompt: false
  notes: "Describe the shot as a storyboard panel: framing, depth of field, action in beats, lighting, palette. Ultra-detailed format/look/lens/grade is supported."

kling-2.5-turbo:
  display_name: "Kling 2.5 Turbo"
  prompt_format: "five_part"
  max_clip_sec: 5
  allowed_durations: [5]
  aspect_ratios: ["9:16", "16:9", "1:1"]
  native_audio: false
  negative_prompt: true
  notes: "Subject, action/motion, camera technique, environment, style/mood. Use negative prompts for artifacts."

runway-gen-4:
  display_name: "Runway Gen-4"
  prompt_format: "motion_first"
  max_clip_sec: 10
  allowed_durations: [5, 10]
  aspect_ratios: ["9:16", "16:9"]
  native_audio: false
  negative_prompt: false
  notes: "Describe motion, not the input image. Positive phrasing only. Use a strong reference image."

seedance-2:
  display_name: "Seedance 2.0"
  prompt_format: "timed_beat_sheet"
  max_clip_sec: 12
  allowed_durations: [5, 10, 12]
  aspect_ratios: ["9:16"]
  native_audio: true
  negative_prompt: true
  notes: "One subject, one location, one camera verb per beat. Compose for vertical; face in upper third; leave caption band."
```

**Rules:**
- The compiler loads this file at startup.
- Adding a model is a YAML entry plus a Jinja template, not a code change.
- If a model lacks a capability (e.g. native audio), the compiler warns and emits a voiceover-only plan.

### 8.6 Model-specific emission

#### 8.6.1 Veo 3.1 — JSON

```json
{
  "version": "veo-3.1",
  "output": { "duration_sec": 4, "fps": 24, "resolution": "1080p", "aspect_ratio": "9:16" },
  "global_style": {
    "look": "cinematic naturalism",
    "color": "warm amber highlights, deep blue shadows",
    "mood": "tired but determined",
    "reference": "documentary startup portrait"
  },
  "continuity": {
    "characters": [
      { "id": "founder", "description": "early 30s, short dark hair, grey hoodie, tired eyes" }
    ],
    "props": ["laptop", "ceramic mug"],
    "location": "dim home office, one warm lamp"
  },
  "shots": [
    {
      "id": "s1-a",
      "duration_sec": 4,
      "subject": "founder",
      "action": "looks up from laptop, exhales, rubs eyes",
      "camera": { "shot_size": "medium close-up", "angle": "eye level", "lens": "35mm", "movement": "slow dolly in" },
      "lighting": "warm laptop key, cool window fill",
      "audio": "laptop fan hum, distant traffic",
      "dialogue": null
    }
  ]
}
```

**Veo rules enforced:**
- Clip length must be 4, 6, or 8 seconds.
- Spoken dialogue must fit within 8 seconds; estimate $\approx 2.5\text{ words/second}$ and warn if over.
- Dialogue uses double quotes with a lead-in verb: `He says, "..."` or `He says: "..."`.
- Separate audio direction with `Audio:`, `Says:`, `SFX:` labels.
- JSON is used when continuity matters; prose for simple single-shot clips.

#### 8.6.2 Sora 2 — storyboard prose

```text
Format & Look: 4s; 180° shutter; digital capture with fine grain; subtle halation.
Lenses: 35mm spherical prime; shallow depth of field.
Grade: warm amber highlights, teal shadows, soft black lift.
Lighting: warm laptop key from camera left; cool window fill from right; one practical lamp in background.
Location: dim home office at night; desk, laptop, ceramic mug; no visible branding.
Subject: early-30s founder, grey hoodie, tired eyes, short dark hair.
Shot 1 (0.00–2.20) — "Wake": medium close-up, slow dolly in. Founder looks up from laptop, exhales, rubs eyes. Laptop glow on face; window blue rim.
Shot 2 (2.20–4.00) — "Resolve": tighter close-up, locked camera. Founder leans forward, hands on keyboard, eyes focused. Warm key strengthens slightly.
Sound: diegetic only — laptop fan, distant traffic, one soft exhale. No music.
```

**Sora rules enforced:**
- Treat each shot as a storyboard panel: framing, depth of field, action in beats, lighting, palette.
- Ultra-detailed format/look/lens/grade blocks are encouraged for continuity.
- Duration must be one of 4, 8, 12, 16, 20 seconds.
- Do not rely on prose to change resolution or duration; those are API parameters. The Render Pack lists them explicitly.

#### 8.6.3 Kling 2.5 Turbo — five-part

```text
Early-30s founder in a grey hoodie, tired eyes, short dark hair, sitting at a desk with a laptop and ceramic mug; he looks up from the screen, exhales, and rubs his eyes with deliberate slowness; slow dolly in from a static medium close-up at eye level, shallow depth of field; dim home office at night, one warm lamp, cool blue window light, no branding; cinematic documentary realism, warm amber and deep blue palette, quiet determined mood.

Negative: text artifacts, extra fingers, warped face, flicker, watermark, distorted hands, duplicate limbs.
```

**Kling rules enforced:**
- Five parts, in order: subject $\rightarrow$ action/motion $\rightarrow$ camera technique $\rightarrow$ environment $\rightarrow$ style/mood.
- One core action per 5-second clip.
- Negative prompt is required; keep it to artifacts and anatomy.
- Avoid complex multi-character choreography in a 5-second clip.

#### 8.6.4 Runway Gen-4 — motion-first

```text
A slow dolly in on the founder as he looks up from the laptop, exhales, and rubs his eyes. The laptop glow shifts across his face; the window light stays cool. Handheld micro-movement, shallow focus, cinematic live-action, warm amber and deep blue palette. 9:16 vertical.
```

**Runway rules enforced:**
- Describe motion, not the input image.
- Positive phrasing only. Replace "no camera movement" with "locked camera".
- Start from a strong reference image; the Render Pack includes a first-frame prompt.
- Duration is 5 or 10 seconds.
- Use general subject terms ("the subject") when a reference image is supplied.

#### 8.6.5 Seedance 2.0 — timed beat sheet (9:16)

```text
Vertical 9:16, 10 seconds, one subject, one location.

0–3s: Medium close-up, eye level. Founder at laptop, warm lamp key, blue window rim. He exhales and rubs his eyes.
3–7s: Slow push to close-up. He leans in, hands on keyboard, eyes focus. Warm key strengthens.
7–10s: Locked close-up. He nods once, slight smile, holds the look. Caption band left clear at the bottom.

One identity throughout. No wardrobe changes. One camera verb per beat. Face in the upper third.
```

**Seedance rules enforced:**
- Write a timed beat sheet; name the second when the shot changes.
- One subject, one location, one camera verb per beat.
- Compose for vertical: face in upper third, quiet band for captions, prefer vertical motion over lateral pans.
- Negative prompt for flicker, watermark, motion blur artifacts.

### 8.7 Lint rules

The compiler must reject or warn before writing a Render Pack:

| Rule | Applies to | Action |
| :--- | :--- | :--- |
| Clip duration not in `allowed_durations` | all | Split the shot or reject |
| $\text{Spoken words} > \text{duration} \times 2.5$ | Veo, Sora | Warn and suggest a shorter line |
| Dialogue missing a lead-in verb | Veo | Rewrite to `says, "..."` |
| Negative prompt present | Runway | Remove; rewrite as positive motion |
| More than one core action per 5 s | Kling, Seedance | Split the shot |
| Subject described twice with different details | all | Continuity sheet wins; warn |
| `aspect_ratio` not in profile | all | Reject |
| No negative list | Kling, Seedance | Add default artifact list |
| Caption band not reserved | 9:16 | Warn; add bottom safe area |

### 8.8 Render Pack

Every compilation writes a folder:

```text
render-packs/2026-11-30-saas-automations/
├── 00-director-brief.md          # one-page creative direction
├── 01-scene-plan.json            # validated scene plan
├── 02-shot-list.csv              # time, shot size, camera, action, audio
├── 03-prompts/
│   ├── veo-3.1.json
│   ├── sora-2.txt
│   ├── kling-2.5.txt
│   ├── runway-gen-4.txt
│   └── seedance-2.txt
├── 04-negative-prompt.txt
├── 05-continuity-sheet.md        # characters, wardrobe, props, locations
├── 06-reference-frames/          # optional first-frame prompts or images
│   └── s1-a.first-frame.txt
├── 07-voiceover.txt              # full narration, timecoded
├── 08-captions.srt               # if voiceover is generated locally
├── 09-assembly.md                # concat order, transitions, music, loudness
└── 10-checklist.md               # model settings, duration, aspect, seed, retries
```

The Content Studio shows tabs per model and a Copy button for each. The owner never assembles the prompt by hand.

### 8.9 Reference frames

For image-to-video models (Runway, Kling I2V, Seedance I2V), the compiler emits a first-frame prompt per shot:

```text
Cinematic still, 9:16 vertical. Early-30s founder in a grey hoodie at a desk in a dim home office at night. Warm laptop key light on face, cool blue window rim, one practical lamp in the background. Shallow depth of field, 35mm lens, natural skin texture, no branding, no text.
```

The owner can generate this image in the same tool or any free image generator, then use it as the reference.

### 8.10 Prompt quality feedback loop

Store every compilation and every generated clip:

```sql
CREATE TABLE render_runs (
  id              TEXT PRIMARY KEY,
  pack_id         TEXT NOT NULL,
  model           TEXT NOT NULL,
  prompt_hash     TEXT NOT NULL,
  settings_json   TEXT NOT NULL,   -- duration, aspect, seed, reference image
  output_path     TEXT,
  rating          INTEGER,         -- 1..5, owner-rated
  failure_tags    TEXT,            -- JSON array: face_drift, flicker, bad_motion, etc.
  notes           TEXT,
  created_at      TEXT NOT NULL
);
```

After two weeks, rank templates by mean rating and failure tags. Improve the lowest-performing template first. This is how the compiler gets better without fine-tuning a model.

---

## 9. Local fallback renderer

When the owner does not want to generate clips manually, the same scene plan feeds FFmpeg:

```text
Voiceover (Kokoro/Piper) + Pexels stock + Ken Burns + captions + music bed → 1080×1920 MP4
```

### 9.1 FFmpeg compose skeleton

```bash
ffmpeg -y \
  -i voiceover.wav \
  -loop 1 -t 4.5 -i scene1.png \
  -loop 1 -t 5.0 -i scene2.png \
  -filter_complex "\
    [1:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,zoompan=z='min(zoom+0.0008,1.15)':d=135:s=1080x1920:fps=30[v1];\
    [2:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,zoompan=z='min(zoom+0.0008,1.15)':d=150:s=1080x1920:fps=30[v2];\
    [v1][v2]concat=n=2:v=1:a=0[v];\
    [v]subtitles=captions.ass:force_style='FontName=Inter,FontSize=18,PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,BorderStyle=3'[vout]" \
  -map "[vout]" -map 0:a \
  -c:v libx264 -profile:v high -level 4.1 -pix_fmt yuv420p -r 30 -g 60 \
  -c:a aac -b:a 192k -ar 48000 \
  -t 38 -movflags +faststart out.mp4
```

### 9.2 Media gates

Hard gates from `ffprobe`:
- $1080 \times 1920$, 30 fps, H.264 High, `yuv420p`
- AAC 48 kHz, $-16\text{ LUFS}$ for spoken word
- 15–90 s (Instagram API Reels cap is 90 s)
- `moov` atom at front

If a stock clip is unavailable, fall back to a generated text card (Remotion or MoviePy) rather than failing the job.

### 9.3 Captions and accessibility

- Use `faster-whisper` with word timestamps; build an ASS file with 2–4 word chunks, high-contrast outline, and safe margins (top 220 px, bottom 420 px).
- Always produce a sidecar `.srt` and a plain-text transcript.
- Assert caption/voice alignment: no caption chunk starts before its word timestamp minus 80 ms.

---

## 10. Track D — Publishing and scheduling

### 10.1 Instagram (official API only)

Use Instagram API with Instagram Login and scopes:
- `instagram_business_basic`
- `instagram_business_content_publish`
- `instagram_business_manage_insights`

**Publish sequence:**
1. `POST /{ig-user-id}/media` with `media_type=REELS`, `video_url` or resumable upload, `caption`.
2. Poll `GET /{container-id}?fields=status_code` every 5–10 s, ceiling ~5 min.
3. `POST /{ig-user-id}/media_publish` with `creation_id`.
4. Store the media ID. On unknown response, do not retry; reconcile by listing recent media.

Before every publish, call the content publishing limit endpoint and treat the returned quota as authoritative. Do not hardcode 50 or 100; the documented numbers conflict.

### 10.2 Facebook Page (official API only)

- `POST /{page-id}/feed` with `scheduled_publish_time` between 10 minutes and 30 days ahead.
- On ambiguous response, move to `needs_review` and reconcile by reading the Page's scheduled posts. Never blind-retry.
- Track your own conservative budget (e.g. 1 Page post/day).

### 10.3 Personal profile and groups: assisted publish

Produce a Publish Kit:

```text
publish-kits/2026-11-30-fb/
├── video.mp4
├── caption.txt
├── hashtags.txt
├── cover.png
├── first-comment.txt
└── open-facebook.desktop
```

The UI provides "Copy caption + hashtags" and a deep link. The bot does the production; the owner does the final paste.

### 10.4 Job queue

```sql
CREATE TABLE jobs (
  id              TEXT PRIMARY KEY,
  kind            TEXT NOT NULL,
  payload_json    TEXT NOT NULL,
  state           TEXT NOT NULL,
  attempts        INTEGER NOT NULL DEFAULT 0,
  max_attempts    INTEGER NOT NULL DEFAULT 3,
  next_run_at     TEXT NOT NULL,
  lease_until     TEXT,
  idempotency_key TEXT UNIQUE,
  last_error      TEXT,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL
);
CREATE INDEX idx_jobs_claim ON jobs(state, next_run_at);
```

- WAL mode; claim inside `BEGIN IMMEDIATE` with a lease.
- $\text{idempotency\_key} = \text{sha256}(\text{content\_hash} + \text{destination} + \text{slot})$.
- Duplicate key is a no-op.
- **DST:** Store UTC, render in `America/New_York`. On spring-forward, shift to the next valid local time. On fall-back, fire once.
- **Missed slot:** Publish within 2 h if still relevant, else mark `missed`.
- **Interrupted upload:** Resume from stored offset.

### 10.5 Error taxonomy

| Class | Example | UI action |
| :--- | :--- | :--- |
| `transient` | 429, 5xx, network reset | Retry with exponential backoff + jitter |
| `auth` | 401, expired token | "Reconnect" card; pause that destination only |
| `permanent` | Invalid media format | Show exact fix; no retry |
| `ambiguous` | Timeout after publish | `needs_review`; reconcile; never blind retry |
| `quota` | Gemini 20 RPD exhausted | Defer to tomorrow; show reset time |

---

## 11. Track E — Insights and attribution

### 11.1 Permission path

Use Instagram Login and `instagram_business_manage_insights`. Required account type: professional (Business or Creator). For the owner's own account, development mode with the account as tester is sufficient; app review is only needed for third-party users.

**Fix checklist for Graph error 10:**
1. Confirm the token is an Instagram Login user token.
2. Confirm the scope includes `instagram_business_manage_insights`.
3. Confirm the IG account is professional and is the one that authorized the app.
4. Confirm the media ID belongs to that account.
5. If using Facebook Login, confirm the Page is linked and the scope is granted; prefer migrating to IG Login.

### 11.2 Metrics

Store every retrieval with `fetched_at`, `value`, and `reason_if_missing`. Never coerce missing to 0. Poll at $T+1\text{h}$, $T+24\text{h}$, $T+7\text{d}$.

Dashboard funnel:

```text
Reel views → profile visits → link clicks / DMs → qualified leads → won projects
```

Link each lead to a `media_id` when known; otherwise show `"source unknown"`.

---

## 12. Testing and verification

### 12.1 Test pyramid

| Layer | Tool | Proves |
| :--- | :--- | :--- |
| Unit | `pytest`, `pytest-asyncio` | Schema, time math, quota math, caption chunking, lint rules |
| Contract | Pydantic + JSON Schema snapshots | Every stage's input/output is stable |
| Integration | `respx` / `pytest-httpx` | Publish flow, polling, ambiguous responses |
| Media | `ffprobe` + golden files | Codec, resolution, duration, loudness, caption sync |
| Scheduler | `freezegun` + crash injection | DST, missed slots, lease expiry, exactly-once |
| Prompt quality | Promptfoo | JSON validity, shot count, duration budget, rubric adherence |
| UI | Playwright + `axe-core` | Core flows, accessibility, visual regression |
| Code review | Elephant-Goldfish pattern | Zero-context review of AI-generated code |
| Live smoke | Manual checklist | Real IG Reel, real FB Page post, real Insights read |

### 12.2 Prompt compiler tests

```python
def test_scene_plan_rejects_overlap():
    plan = make_plan(scenes=[scene(0, 5), scene(4, 9)])
    with pytest.raises(ValidationError):
        ScenePlan(**plan)

def test_veo_duration_must_be_allowed():
    shot = make_shot(duration_sec=10)
    findings = VeoEmitter().lint(shot)
    assert any(f.code == "DURATION_NOT_ALLOWED" for f in findings)

def test_veo_dialogue_fits_eight_seconds():
    shot = make_shot(duration_sec=4, dialogue="word " * 40)
    findings = VeoEmitter().lint(shot)
    assert any(f.code == "DIALOGUE_TOO_LONG" for f in findings)

def test_runway_rejects_negative_prompt():
    pack = make_pack(model="runway-gen-4", negative="no blur")
    findings = RunwayEmitter().lint(pack)
    assert any(f.code == "NEGATIVE_NOT_SUPPORTED" for f in findings)

def test_vertical_reserves_caption_band():
    pack = make_pack(aspect="9:16", caption_band=False)
    findings = VerticalLint().check(pack)
    assert any(f.code == "CAPTION_BAND_MISSING" for f in findings)
```

### 12.3 Promptfoo eval for the compiler

File: `promptfoo.yaml`

```yaml
prompts:
  - file://prompts/scene_plan.txt

providers:
  - id: google:gemini-3.8-flash
    config:
      temperature: 0.7
      responseMimeType: application/json
      responseSchema: file://schemas/scene_plan.json

tests:
  - vars:
      audience: "US SaaS founders"
      angle: "automation before hiring"
    assert:
      - type: is-json
      - type: javascript
        value: |
          const p = JSON.parse(output);
          return p.scenes.length >= 3 && p.scenes.length <= 7;
      - type: javascript
        value: |
          const p = JSON.parse(output);
          const total = p.scenes.reduce((s, x) => s + (x.end - x.start), 0);
          return Math.abs(total - p.total_duration_sec) <= 0.5;
      - type: llm-rubric
        value: "Hook is specific, numeric, and under 12 words. No generic openings."
      - type: not-contains
        value: "as an AI"
```

Run commands:

```bash
npx promptfoo@latest eval -c promptfoo.yaml
npx promptfoo@latest view
```

Add a red-team suite for prompt injection in source material and a cost/latency assertion so a model change does not blow the 20 RPD budget.

### 12.4 Elephant-Goldfish review pattern

For each AI-generated module or prompt template, write `EGM_REVIEW.md`:

```markdown
# EGM Review — <module>
## Spec (Elephant writes this, no code)
- Inputs / outputs:
- Invariants:
- Failure modes:
- Out of scope:

## Goldfish passes (each reviewer sees only spec + code diff)
1. Correctness — counterexamples against every invariant.
2. Failure modes — timeout, 429, crash mid-write, duplicate run.
3. Security & privacy — token leakage, PII, path traversal in media names.
4. Compliance — any personal-profile mutation or unapproved publish?
5. Test coverage — smallest failing test for the weakest branch.
```

**Rule:** A Goldfish reviewer sees only the spec and the code, never the author's reasoning. Two independent flags = real defect; one flag = add a test to decide.

Apply this to the publishers, the scheduler, and the prompt compiler lint rules.

### 12.5 Media golden-file tests

```python
def test_reel_meets_platform_specs(tmp_path, render_fixture):
    out = render_fixture("smoke_38s")
    probe = ffprobe_json(out)
    v, a = probe["streams"][0], probe["streams"][1]
    assert (v["width"], v["height"]) == (1080, 1920)
    assert v["codec_name"] == "h264"
    assert v["pix_fmt"] == "yuv420p"
    assert v["r_frame_rate"] == "30/1"
    assert a["codec_name"] == "aac"
    assert a["sample_rate"] == "48000"
    assert 15 <= float(probe["format"]["duration"]) <= 90
    assert loudness_lufs(out) == pytest.approx(-16, abs=1.0)
```

Also assert:
- No fully black frame for $> 0.5\text{ s}$.
- Every caption chunk overlaps a voiced segment.
- `moov` atom at front.

### 12.6 Compliance tests (must fail the build)

```python
def test_no_personal_profile_publish_route():
    for route in app.routes:
        assert "personal" not in route.path or route.method == "GET"

def test_publish_requires_approval():
    job = make_publish_job(approved=False)
    with pytest.raises(ApprovalRequired):
        publisher.publish(job)

def test_ambiguous_response_goes_to_review():
    with fake_graph(timeout_after_post=True):
        result = publisher.publish(asset, when=now)
    assert result.state == "needs_review"
    assert result.attempts == 1

def test_compiler_never_calls_video_api():
    with no_network():
        compile_pack(make_brief())
```

### 12.7 Scheduler tests

| Test | Method | Assertion |
| :--- | :--- | :--- |
| DST spring-forward | `freezegun` at 2027-03-14 01:30 ET | Fires once, logged shift |
| DST fall-back | 2027-11-07 01:30 ET | Fires once, not twice |
| Crash mid-publish | Kill after container create, before publish | `reconcile()` finds container; no duplicate |
| Lease expiry | Worker sleeps past lease | Second worker reclaims; first write fenced |
| Quota exhaustion | Fake Gemini returns 429 | Job deferred to next day; UI shows reset |
| Ambiguous Page publish | Fake Graph times out after POST | `needs_review`; zero retries |

### 12.8 Restart and resource tests

- `systemctl --user stop dispatch && systemctl --user start dispatch` while a render is running: job resumes or marks deferred, never duplicated.
- `kill -9` Python: `systemd` restarts within `RestartSec`; SQLite WAL recovers; no stale lock file.
- `CPUQuota=5%`: render takes longer but UI remains responsive; assert `ps` CPU < 10%.
- Memory ceiling: a 4K stock clip must be downscaled/streamed, not loaded fully into RAM; assert peak RSS < `MemoryMax`.

### 12.9 Live acceptance checklist (once per release)

1. Compile a Render Pack; paste the Veo prompt into the Veo UI; confirm a usable clip within 2 attempts.
2. Compile a Sora prompt; confirm the shot list matches the generated clip's beats.
3. Publish one Reel to a test Instagram professional account; confirm `media_id`.
4. Schedule one FB Page post 15 minutes ahead; confirm it publishes with the app closed.
5. Read Insights for the published Reel after 24 h; confirm reach and views are non-null.
6. Stop the laptop during a scheduled window; restart; confirm the missed-slot policy.
7. Export a Publish Kit for the personal profile; paste it manually; confirm no automation touched the profile.

### 12.10 Falsifiers

| Track | Falsifier |
| :--- | :--- |
| Tauri migration | Tauri cannot render the 267-row queue at 60 fps on the target laptop |
| Prompt compiler | Generated prompts need > 3 manual attempts per clip for 2 weeks |
| Local render | A 38 s $1080 \times 1920$ render takes > 8 min on the target CPU |
| Gemini budget | 4 calls/day cannot produce an acceptable plan + prompt pack in 2 weeks |
| IG Login | App review rejects `instagram_business_content_publish` for the owner's use case |
| Scheduler | Exactly-once cannot be achieved with SQLite leases under crash tests |

---

## 13. Track F — Extensibility and reliability

### 13.1 Adapter interfaces

```python
class Publisher(Protocol):
    name: str
    def preflight(self, asset: Asset) -> list[str]: ...
    def publish(self, asset: Asset, when: datetime) -> PublishResult: ...
    def reconcile(self, key: str) -> PublishResult | None: ...

class VideoPromptEmitter(Protocol):
    model_id: str
    def emit(self, plan: ScenePlan) -> RenderPack: ...
    def lint(self, pack: RenderPack) -> list[LintFinding]: ...
```

Register in `providers.yaml`. Adding LinkedIn or YouTube later is a new adapter, not a core change.

### 13.2 Path-independent identity

1. Generate a UUID at first run; store it in `meta` and in `~/.config/dispatch/instance_id`.
2. Move data to `~/.local/share/dispatch/` with a one-time migration that copies, verifies checksums, then writes `moved_from`.
3. The launcher resolves the instance from the UUID, not the path.
4. Detect a missing mount and show `"Data drive not mounted — reconnect or restore from backup"` instead of silently creating an empty instance.

### 13.3 Backups

Provide a `dispatch backup` command that produces a single encrypted archive:

```text
backup-2026-11-30.tar.zst
├── dispatch.sqlite3
├── dashboard_data/instagram-media/
├── render-packs/
├── publish-kits/
├── keep_friends.txt
├── keep_groups.txt
└── manifest.json
```

Credentials are excluded by default; include them only with `--include-secrets` and a passphrase.

---

## 14. Roadmap

| Phase | Weeks | Deliverable | Exit criterion |
| :--- | :--- | :--- | :--- |
| **0 — Stabilise** | 1 | Fix `fake_scan` fixture, add `jobs` table, baseline Promptfoo eval | CI green; native smoke passes |
| **1 — Control** | 2–4 | `systemd` unit, `sd_notify`, tray Start/Pause/Drain, Tauri shell read-only | Pause drops CPU to <5% |
| **2 — Prompt Compiler** | 5–7 | Scene plan $\rightarrow$ shot list $\rightarrow$ 5 model prompts $\rightarrow$ Render Pack + lint | 7 consecutive packs lint clean and rated $\ge 4/5$ |
| **3 — Local Render** | 8–9 | Kokoro $\rightarrow$ Pexels $\rightarrow$ FFmpeg $\rightarrow$ captions $\rightarrow$ approval UI | 7 consecutive Reels pass media gates |
| **4 — IG publish** | 10–12 | Instagram Login, container/poll/publish, quota guard, insights | One live Reel + one insights read |
| **5 — FB Page** | 13–14 | Page scheduling, ambiguous reconciliation, calendar | One scheduled Page post survives restart |
| **6 — Extensibility** | 15–16 | Provider registry, OpenAPI client, backups, path-independent identity | New provider added without core edits |

**Do first:** Phase 0 + the compliance tests. The compliance tests are the guardrail that keeps future features from quietly reintroducing personal-profile automation.

---

## 15. Risks and open questions

| Risk | Likelihood | Mitigation |
| :--- | :--- | :--- |
| Gemini free-tier 20 RPD too low | High | Single-shot schema calls; cache briefs; local templates for captions |
| Model name churn | High | Model ID in settings + startup capability probe |
| WebKitGTK rendering differences | Medium | Visual regression on the target laptop; avoid exotic CSS |
| Local render too slow | Medium | 720p draft $\rightarrow$ 1080p final; limit stock clip length; `-preset veryfast` |
| Music licensing | High | Licensed/royalty-free only, or IG audio catalog; never rip audio |
| Prompt compiler output feels generic | Medium | Feedback loop on `render_runs`; rank templates by rating; rewrite the weakest |
| Account restriction from browser automation | High | No personal-profile mutations; APIs for publish; assisted-manual for the rest |

**Open questions to resolve before Phase 4:**
1. Is the Instagram account already professional, and which login mode created the current token?
2. Does the Facebook Page have a content role for the app, or is the token a personal user token?
3. What is the laptop's CPU/GPU/RAM? This decides whether a local generative video adapter is worth building.
4. Should the daily output be one Reel cross-posted, or a Reel plus a separate feed post?

---

## 16. Appendix A — Schemas

### A.1 Scene plan (JSON Schema, abbreviated)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "ScenePlan",
  "type": "object",
  "required": ["version", "workspace", "platform", "audience", "angle", "total_duration_sec", "aspect_ratio", "scenes", "caption", "hashtags"],
  "properties": {
    "version": { "const": "1.0" },
    "workspace": { "enum": ["instagram", "facebook"] },
    "platform": { "enum": ["reels", "feed", "page"] },
    "audience": { "type": "string", "minLength": 3 },
    "angle": { "type": "string", "minLength": 10 },
    "goal": { "type": "string" },
    "total_duration_sec": { "type": "integer", "minimum": 15, "maximum": 90 },
    "aspect_ratio": { "enum": ["9:16", "16:9", "1:1", "4:5"] },
    "fps": { "enum": [24, 25, 30] },
    "tone": { "type": "string" },
    "hook": { "type": "string", "maxLength": 120 },
    "cta": { "type": "string" },
    "scenes": {
      "type": "array",
      "minItems": 3,
      "maxItems": 8,
      "items": { "$ref": "#/$defs/scene" }
    },
    "caption": { "type": "string", "maxLength": 2200 },
    "hashtags": { "type": "array", "items": { "type": "string", "pattern": "^#" }, "maxItems": 12 },
    "cover_text": { "type": "string", "maxLength": 60 },
    "music_note": { "type": "string" },
    "ai_label_required": { "type": "boolean", "default": false }
  },
  "$defs": {
    "scene": {
      "type": "object",
      "required": ["id", "start", "end", "voiceover", "shot_size", "camera_motion", "subject_action", "environment"],
      "properties": {
        "id": { "type": "string" },
        "start": { "type": "number", "minimum": 0 },
        "end": { "type": "number", "exclusiveMinimum": 0 },
        "beat": { "type": "string" },
        "voiceover": { "type": "string" },
        "shot_size": { "type": "string" },
        "camera_motion": { "type": "string" },
        "subject_action": { "type": "string" },
        "environment": { "type": "string" },
        "lighting": { "type": "string" },
        "visual_type": { "enum": ["ai_video", "stock", "text_card", "screen_recording"] },
        "on_screen_text": { "type": "string" },
        "transition_out": { "type": "string" }
      }
    }
  }
}
```

### A.2 Shot list (CSV columns)

```csv
shot_id,scene_id,start,end,duration_sec,shot_size,angle,lens,camera_motion,subject,action,environment,lighting,audio,dialogue,transition_in,transition_out
```

### A.3 Render Pack manifest

```json
{
  "pack_id": "2026-11-30-saas-automations",
  "created_at": "2026-11-30T06:00:00Z",
  "scene_plan_hash": "sha256:...",
  "models": ["veo-3.1", "sora-2", "kling-2.5-turbo", "runway-gen-4", "seedance-2"],
  "lint": { "errors": 0, "warnings": 2 },
  "files": {
    "director_brief": "00-director-brief.md",
    "scene_plan": "01-scene-plan.json",
    "shot_list": "02-shot-list.csv",
    "prompts": "03-prompts/",
    "negative": "04-negative-prompt.txt",
    "continuity": "05-continuity-sheet.md",
    "captions": "08-captions.srt",
    "assembly": "09-assembly.md"
  }
}
```

---

## 17. Appendix B — Example director's brief

```markdown
# Director's Brief — 2026-11-30 — SaaS automations

**Audience:** US SaaS founders, 5–20 employees.
**Goal:** saves and profile visits.
**Duration:** 38 s · 9:16 · 30 fps.
**Tone:** direct, practical, no hype.

## One-line idea
Three automations a five-person SaaS should ship before its next hire.

## Hook (0–3 s)
A founder looks up from a laptop at night and exhales. On-screen: "Your SaaS is leaking hours."

## Beats
1. 0–4 s — The leak: founder tired, laptop glow, quiet office.
2. 4–14 s — Automation 1: onboarding checklist. Screen recording or text card.
3. 14–24 s — Automation 2: invoice chase. Screen recording.
4. 24–32 s — Automation 3: support triage. Screen recording.
5. 32–38 s — Payoff: founder closes laptop, nods. CTA: "Save this before your next hire."

## Visual rules
- One subject, one location for the live-action beats.
- Screen recordings must be 9:16 crops, cursor visible, no real customer data.
- No stock footage of people typing generically; use real UI or text cards.
- Caption band: bottom 420 px kept clear.

## Audio
- Voiceover: Kokoro, calm, 150 wpm.
- Music: low tension bed, no vocals, duck to -22 LUFS under voice.
- SFX: laptop close, soft whoosh on text cards.

## Model notes
- Veo: use JSON for beats 1 and 5; 4 s and 6 s clips.
- Sora: use storyboard prose for beat 1; 4 s.
- Kling: one action per 5 s clip; negative prompt for hands and text.
- Runway: motion-first prompt for beat 5; reference frame of the founder.
- Seedance: 9:16 beat sheet for beat 1; one camera verb per beat.
```

---

## 18. Appendix C — Tauri tray sketch

```rust
// src-tauri/src/main.rs (sketch)
use tauri::menu::{Menu, MenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::Emitter;

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let start = MenuItem::with_id(app, "start", "Start", true, None::<&str>)?;
            let pause = MenuItem::with_id(app, "pause", "Pause", true, None::<&str>)?;
            let drain = MenuItem::with_id(app, "drain", "Drain & Stop", true, None::<&str>)?;
            let quit  = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&start, &pause, &drain, &quit])?;
            TrayIconBuilder::new()
                .menu(&menu)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "start" => { let _ = app.emit("dispatch://start", ()); }
                    "pause" => { let _ = app.emit("dispatch://pause", ()); }
                    "drain" => { let _ = app.emit("dispatch://drain", ()); }
                    "quit"  => { let _ = app.emit("dispatch://quit", ()); }
                    _ => {}
                })
                .build(app)?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
```

### systemd verify commands

```bash
systemctl --user daemon-reload
systemd-analyze verify ~/.config/systemd/user/dispatch.service
systemctl --user enable --now dispatch.service
systemctl --user status dispatch.service
journalctl --user -u dispatch.service -f
```

---

## 19. Codex task list (ordered)

### Phase 0 — Stabilise (week 1)
1. Fix `fake_scan` in `desktop-rune/tests/smoke.py` to return `(cards, account, reported_count)`.
2. Add `jobs` table and migration `0002_jobs.sql`; port the four existing workers to the queue.
3. Add `pytest` compliance tests from Section 12.6; wire to CI.
4. Add `promptfoo.yaml` baseline and a `make eval` target.
- **Acceptance:** All tests green; a job survives `kill -9` and resumes exactly once.

### Phase 1 — Control (weeks 2–4)
1. Add `lifecycle/notify.py` with `sd_notify` and watchdog.
2. Add `dispatch.service` and install script; verify with `systemd-analyze verify`.
3. Add pause/drain/resume endpoints and state machine.
4. Scaffold Tauri 2 app with tray, autostart, and sidecar management.
5. Implement Command Deck screen (read-only status first).
- **Acceptance:** Tray Pause drops backend CPU to <5%; Resume restores; Drain finishes the current render.

### Phase 2 — Prompt Compiler (weeks 5–7)
1. Add `prompt_compiler/models.py` with `ScenePlan`, `Scene`, `Shot`, `RenderPack`, `LintFinding`.
2. Add `config/video_models.yaml` and loader.
3. Implement `ScenePlanner` (Gemini structured call) and `ShotExpander`.
4. Implement emitters: `VeoEmitter`, `SoraEmitter`, `KlingEmitter`, `RunwayEmitter`, `SeedanceEmitter`.
5. Implement lint rules from Section 8.7.
6. Implement Render Pack writer with folder layout from Section 8.8.
7. Implement `render_runs` table and rating endpoint.
8. Build Content Studio screen with tabs and copy buttons.
- **Acceptance:** 7 consecutive daily packs lint clean and are rated $\ge 4/5$.

### Phase 3 — Local render (weeks 8–9)
1. Add `renderer/voiceover.py` (Kokoro + Piper adapters).
2. Add `renderer/stock.py` (Pexels + cache).
3. Add `renderer/compose.py` (FFmpeg filter graph from Section 9.1).
4. Add `renderer/captions.py` (`faster-whisper` + ASS).
5. Add media gate tests with `ffprobe`.
- **Acceptance:** 7 consecutive Reels pass media gates without manual edits.

### Phase 4 — Instagram publish (weeks 10–12)
1. Add `publishers/instagram.py` with `preflight`, `publish`, `reconcile`.
2. Add quota check before publish.
3. Add `needs_review` handling and reconciliation job.
4. Add Insights poller with missing-value semantics.
5. Build Approvals and Calendar screens.
- **Acceptance:** One live Reel published; one Insights read returns non-null reach and views.

### Phase 5 — Facebook Page (weeks 13–14)
1. Add `publishers/facebook_page.py` with native scheduling.
2. Add ambiguous-response reconciliation.
3. Add Page post to Calendar.
- **Acceptance:** One scheduled Page post publishes with the app closed.

### Phase 6 — Extensibility (weeks 15–16)
1. Extract provider registry from `providers.yaml`.
2. Generate TypeScript client from OpenAPI.
3. Implement path-independent instance identity and migration.
4. Add backup/restore command.
5. Write `CONTRIBUTING.md` with the adapter contract and EGM review template.
- **Acceptance:** A new publisher adapter can be added without editing core modules.

---

## 20. Sources

### Video generation and prompt craft
- Veo reference (Google), prompt structure, JSON prompts, dialogue syntax, SFX syntax: https://raw.githubusercontent.com/imMamdouhaboammar/designly/main/skills/video-director/references/veo.md
- OpenAI Cookbook, Sora 2: Prompting Guide: https://developers.openai.com/cookbook/examples/sora/sora2_prompting_guide.md
- VEED, Kling 2.5 Turbo Prompting Guide: https://www.veed.io/learn/kling-2-5-turbo-prompts
- Runway, Gen-4 Video Prompting Guide: https://help.runwayml.com/hc/en-us/articles/39789879462419-Gen-4-Video-Prompting-Guide
- How I structure 9:16 AI short prompts with a timed beat sheet: https://dev.to/openvideosai/how-i-structure-916-ai-short-prompts-with-a-timed-beat-sheet-3l4
- Veo JSON prompt schema example (Replicate): https://replicate.com/veo-3-apps/json-prompt
- Structured prompt design for video (JSON fields): https://cdn.jsdelivr.net/npm/architectonic-skills@0.3.6/dist/skills/video-generation/SKILL.md
- I2V storyboard skill (10-element vertical prompt skeleton): https://github.com/cyq87999-oss/Claw/blob/main/.codebuddy/skills/i2v-storyboard-prompt/SKILL.md

### Meta APIs
- Meta Graph API, Instagram content publishing and Insights (official): https://developers.facebook.com/docs/instagram-platform
- Meta Graph API, Page feed and scheduling (official): https://developers.facebook.com/docs/graph-api/reference/page/feed/

### Tauri and desktop
- Tauri 2 documentation (tray, sidecar, autostart): https://v2.tauri.app/
- `systemd` `sd_notify` and resource control: https://www.freedesktop.org/software/systemd/man/sd_notify.html

### Testing and quality
- Promptfoo documentation: https://www.promptfoo.dev/docs/
- Elephant-Goldfish spec-first coding pattern reference: https://github.com/google-ai-edge/gallery (pattern reference; adapt, do not depend)

### Media and local render
- Kokoro TTS: https://github.com/hexgrad/kokoro
- Piper TTS: https://github.com/rhasspy/piper
- Pexels API: https://www.pexels.com/api/documentation/
- `faster-whisper`: https://github.com/SYSTRAN/faster-whisper
- FFmpeg filters (`zoompan`, `subtitles`): https://ffmpeg.org/ffmpeg-filters.html

### Reference implementations (borrow patterns, do not fork)
- **MoneyPrinterTurbo architecture:** script $\rightarrow$ search terms $\rightarrow$ Pexels clips $\rightarrow$ TTS $\rightarrow$ subtitles $\rightarrow$ $1080 \times 1920$ export
- **ShortGPT:** prompt patterns
- **Postiz and Mixpost:** reference schedulers (self-hosted social scheduling architectures)