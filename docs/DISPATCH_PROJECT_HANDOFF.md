# Dispatch Desktop project and research handoff

Snapshot date: November 29, 2026, Pakistan time. Repository name: `fb-profile-setup-bot`. Product name: **Dispatch Desktop**. This document describes the implementation, observed runtime state, and research questions. Treat the source tree as the reference for behavior and the dated observations below as evidence from particular runs.

## 1. What the owner is building

Dispatch is a local Linux desktop workspace for two separate businesses and accounts.

| Workspace | Business goal | Audience and workflow |
|---|---|---|
| Facebook | Build trust and generate inbound leads for a US freight dispatch service | Use an existing personal profile, retain selected friends, leave unwanted groups, identify active trucking groups, and publish useful approved posts. The audience is US truck drivers and owner-operators. Dispatch helps with load searches, lane planning, negotiations, broker packets, and detention or layover recovery. Brokers and shippers supply the loads. |
| Instagram | Generate inbound projects for Digital Handyman | Target US founders for SaaS and automation projects, and US job seekers for CV, LinkedIn, and portfolio websites. Create original Reels, review each caption and video, approve publication, and associate inquiries with their source posts. |

Business requirements include running on the owner's laptop without a hosted server, preserving work through shutdown, displaying posting times in PKT alongside the selected US time zone, keeping connections available across restarts, and making approved external actions reviewable. The owner wants occasional AI suggestions and can also write content manually. A future supervised browser pilot was discussed and put aside. Group discovery, ranking, and joining remain a product goal. The operator currently reviews groups manually.

## 2. Architecture and boundaries

```mermaid
flowchart LR
  User[Owner] --> Native[Native Rune desktop]
  User --> Web[Optional HTML and JS dashboard]
  Native --> API[Python HTTP service on loopback]
  Web --> API
  Launcher[Linux launcher and sign-in entry] --> Native
  Launcher --> API
  API --> DB[(SQLite queues and settings)]
  API --> Files[Local media, Keep lists, private credentials]
  API --> Jobs[Worker threads]
  Jobs --> Browser[Playwright persistent Chromium]
  Browser --> FB[Facebook personal profile and groups]
  API --> AI[Gemini or OpenCode Console]
  API --> Meta[Meta Graph API]
  Meta --> IG[Instagram professional account]
  Meta --> Page[Connected Facebook Page]
  CLI[Python profile setup and cleanup CLI] --> Browser
```

**Desktop app.** Rust edition 2024. The project pins the `anomalyco/rune` Git dependency to commit `dacf5d89ba56939c5ff2565c7e6a2983f7f7e276`, with matching patches for related windowing, rendering, and accessibility crates. Other direct dependencies include `ureq`, `serde_json`, `tempfile`, and `chrono`. Rune provides the UI and native file picker. The native app has separate Facebook and Instagram workspaces with subnavigation. It makes local JSON requests, refreshes state, and uploads MP4s to the Python service. The old HTML, CSS, and JavaScript client remains available through `--web`. It shares the backend but newer workflows are implemented primarily in Rune. Feature parity needs its own audit.

**Backend.** Python 3.10+ per README, observed 3.12.3. The runtime dependencies are Playwright, PyYAML, and Rich. `src/dashboard/__main__.py` uses the standard library’s `ThreadingHTTPServer`, SQLite, and HTTP clients. Default address is `127.0.0.1:8765`. The service binds to loopback, checks the request Host and supplied Origin, requires JSON for ordinary writes, and handles video uploads separately. A database lease prevents two backends from using the same database. State changes are implemented in Python and reflected in both clients.

**Background jobs.** The backend checks Facebook draft generation every 30 seconds and Instagram publishing, Facebook Friends cleanup, and Facebook Groups cleanup every 15 seconds. The workers have separate responsibilities and invoke site or API actions through the backend. The Friends and Groups workers and scans share a browser lock. The cleanup scheduler checks the signed-in account and Keep list before each removal. Facebook Page scheduling is submitted to Meta itself. Meta can publish a submitted Page post while the laptop is off.

**Launch and storage identity.** `src.desktop` manages the launcher, optional sign-in startup, native desktop binary, and detached local backend. It prefers an existing release binary and otherwise uses the debug binary. The backend derives instance and credential namespace identity from the resolved database path. On this laptop the project moved from `/media/glitching/Disk D/fb-profile-setup-bot` to `/media/glitching/Disk D1/fb-profile-setup-bot` following a drive remount. GNOME’s app entry still pointed at the old executable. The desktop and sign-in entries were reinstalled, saved connections were carried forward, and Dispatch was launched. A stable mount or durable instance identity remains worth researching. Avoid assuming either path is portable.

### Important source paths

| Path | Responsibility |
|---|---|
| `src/desktop.py` | Linux menu entry, icon and autostart registration, database identity, backend and window launching |
| `src/dashboard/__main__.py` | HTTP routing, SQLite access, Facebook drafts and groups, AI providers, schedule workers |
| `src/dashboard/cleanup_review.py` | Facebook scan, scroll and card parsing, URL canonicalization, account checks, Keep and scan persistence |
| `src/dashboard/friend_schedule.py` | Friends and Groups timers, queue claims, candidate verification, removal and outcome handling |
| `src/dashboard/instagram.py` | Instagram ideas, edits, media, audio, publishing, reconciliation, Insights, leads |
| `src/dashboard/facebook_pages.py` | Facebook Page connection, permission checks, publish now, schedule, refresh |
| `src/dashboard/reel_templates.py` | Built-in SaaS demo, CV/LinkedIn review, and portfolio walkthrough production plans |
| `src/dashboard/credentials.py`, `post_schedule.py` | Private local credential files and PKT conversion |
| `src/browser.py` | Persistent Playwright Chromium context |
| `src/main.py`, `src/steps/` | Separate CLI for auth, profile setup, privacy audit, and standalone post, Friends, and Groups cleanup |
| `desktop-rune/src/main.rs`, `api.rs`, `ui.rs` | Native routing, request and response handling, common UI |
| `desktop-rune/src/facebook.rs`, `instagram.rs` | Native workspace views and actions |
| `src/dashboard/index.html`, `app.js`, `instagram.js`, `style.css` | Optional browser UI |
| `config.yaml`, `config/profile.json`, `assets/` | CLI workflow settings, profile setup, and bundled assets |
| `README.md`, `docs/implementation-research.md` | Setup and earlier research decisions |
| `tests/`, `desktop-rune/tests/smoke.py` | Backend tests and native flow harness |

### State and API contracts

- The primary database is `dashboard_data/dispatch.sqlite3`. Drafts and generation configuration are stored in `drafts`, `groups`, `settings`, and `accepted_ideas`. Cleanup uses `cleanup_cards`, `cleanup_scan`, `cleanup_scan_account`, `friend_schedule`, `group_schedule`, and corresponding `*_cleanup_queue` and `*_cleanup_account` tables.
- Instagram stores `ig_posts`, `ig_settings`, `ig_audio_cache`, `ig_insights`, and `ig_leads`. The Reel workflow records container and published media IDs. The lead record links to a published post ID when known. Insights snapshots store media ID, retrieval time and returned values.
- Browser session data lives in `browser_data/`. Web-app window profile data is separate. The Keep files are `keep_friends.txt` and `keep_groups.txt`. They hold dashboard selections and existing protections. Media is in `dashboard_data/instagram-media/`. Logs and screenshots may contain private information.
- Credentials are separate owner-only files under `$XDG_STATE_HOME/dispatch-desktop/<instance>` or the Linux default `~/.local/state/dispatch-desktop/<instance>`. The values are stored locally without encryption. The file names identify AI, Instagram, and Facebook Page connections. Preserve their privacy during debugging and transfers. Share source and sanitized aggregate evidence with the research agent. Exclude credentials, session folders, raw databases, logs, private lists, and profile assets unless deliberately redacted and necessary.
- Key GET routes are `/api/state`, `/api/desktop`, `/api/cleanup/friends`, `/api/cleanup/groups`, `/api/cleanup/timer`, `/api/cleanup/timer/groups`, `/api/instagram`, and `/api/instagram/video/{id}`.
- Key POST routes include `/api/drafts`, `/api/drafts/{id}`, `/api/groups`, `/api/ideas`, `/api/generate`, `/api/settings`, `/api/opencode/key` (both AI providers), `/api/facebook/page`, `/api/cleanup/scan`, `/api/cleanup/keep`, and the two cleanup timer routes. Instagram POST routes live under `/api/instagram/` and include `connect`, `ideas`, `draft`, `manual`, `template`, `audio`, `upload/{id}`, `post/{id}`, `settings`, `wake`, `lead`, and `insights`.

## 3. Workflow behavior and evidence

### Facebook cleanup

- The standalone CLI covers profile setup and cleanup, including Activity Log post archiving or hiding. The owner completed the initial post-cleaning phase. Dashboard Friends and Groups cleanup use separate durable queues and share Keep files with the CLI. The desktop processes up to **10 Friends entries** or **15 Groups entries** in a batch and ordinarily starts another interval after 24 hours when items remain. **Run cleanup now** overrides the timer. The CLI has its own limits, including a Friends hard cap of 15.
- The Friends scanner follows Facebook’s own Friends list, scrolls the list panel, reads candidate cards, and deduplicates canonical profile URLs. It compares the displayed total with the verified scan count. It can persist an exhausted list with a mismatch and shows both numbers. The legacy scanner had a 25-step loop and stopped after three reads without growth. It could finish while the site was still appending rows.
- Before attempting removal, Dispatch verifies the profile and action. A profile menu may expose **Unfriend**. Dispatch can fall back to the exact URL and name in the signed-in Friends list and match **Unfriend [first name]** there. A candidate with unverifiable controls before any removal is set aside; the queue can keep moving. A fresh scan can bring back an exact profile that Facebook lists again. Restrictions or ambiguous results after a submitted action pause the worker.
- **Live observations:** the old scanner saved 255 cards. The updated scanner saved **277** and preserved the Keep selections. The signed-in Friends header displayed **398**. The owner also reported **498** in another view or at another time. That total was not reproduced. The available listing did not establish the identities of the 121 entries between 277 and 398. Avoid assuming they are deactivated, hidden, or all accessible elsewhere without further evidence.
- **Cleanup incidents:** older runs expected an **Add Friend** control for every successful removal. Some post-action profiles omitted it. Verification fell back to an exact name search in the signed-in Friends list, and was expanded to recognize profile names outside headings. Later runs failed before removal while waiting for an exact **Unfriend** label. The personalized Friends-list option was opened and verified live without selecting it. Nine backend tests passed, including simulated confirmation and continued batch processing.
- **Latest observation during preparation of this handoff:** the live Friends scheduler is paused again with **“Facebook did not confirm the removal after rechecking. Review the Friends list before resuming.”** The log contains a fresh post-confirmation failure after the most recent deployment. Thus the newer menu fix improved access to the action, but successful completion of a live batch is still unproven. SQLite currently records **9 removed**, **3 already removed**, and **267 pending**. Those are queue records, not evidence that the latest batch removed anyone or that Facebook’s header changed. Groups cleanup is paused. The next debugging step is to reconstruct the exact target and post-confirmation evidence in a read-only session before retrying the action.
- **Group discovery:** the app stores reviewed posting groups with audience or rules and separately scans joined groups for cleanup. There is no implemented pipeline for finding, measuring, ranking, or joining active trucking groups. Keep group rules and human review central to research proposals.

### Facebook drafting and publishing

- In **Facebook → Posts**, users can write or generate drafts, choose a destination, edit and approve copy, and plan a PKT time. Accepted AI ideas are tracked to reduce repeats. The owner publishes personal-profile or group copy in Facebook and records pending group approval or publication. Scheduling a personal/group draft in Dispatch records a local planned time.
- The Facebook Page connector uses the official Page Feed path. It verifies a Facebook user token through `/me/permissions` and `/me/accounts`, checks access to the named Page and its content role, and saves the corresponding Page token separately. Relevant scopes are `pages_manage_posts`, `pages_read_engagement`, and `pages_show_list`. Approved drafts can publish as the connected Page or be scheduled with Meta and checked later. A submission with an unknown result enters review to avoid blind retries. Page publishing was checked with simulated responses. A successful real Page publication remains unverified.
- The research boundary for personal profiles and ordinary Facebook groups is distinct from Pages. Check current Meta platform documentation for the exact destination and API product before promising automatic publication. The implemented Page capability publishes in the Page’s identity.

### Instagram content and publishing

- **Ideas** supports AI suggestions with audience, hashtag, and audio guidance. The three reusable templates create editable shot plans and captions. They do not render video. Use a local MP4, the manual composer, or an AI-assisted draft. Video upload is capped at 64 MiB by Dispatch. Approval records the exact content and delivery choice. The app can preview, export a video, and hand off manual audio publishing to Instagram.
- For audio, the current backend calls the authenticated `ig_audio` path, supports music and original-sound filters, retries transient errors, and can show a recent cached catalog with a status note. A selected track is verified before use. Actual availability varies with account and catalog response. AI uses catalog metadata and the owner’s observations. Hashtag suggestions are relevance based; no verified live regional Instagram hashtag ranking is integrated. Research should distinguish audio discoverability, rights for the account, and successful publication of an approved track.
- Publishing uses Meta Graph API `v27.0` as currently pinned in code. The connection checks the expected account and publication quota. The API workflow creates a Reel container, sends the local file through Meta’s resumable upload path, polls status, and records a media ID after publication. A previously published Reel reached the `published` state with a Meta media ID. The current database has **1 published Reel and 2 drafts**. This does not establish that selected music or daily restart scheduling has been verified on the live account.
- The Instagram scheduler holds approvals and records its daily slot, time zone and last action in SQLite. **Wake up** arms the worker in memory after startup. It can send at most one approved API Reel for a scheduled day. The default is 1 p.m. Eastern. The published and approved views show relevant PKT and US times. A real laptop power-cycle test for the queue and Wake up remains open.
- **Leads → Reel performance** combines per-Reel metrics returned by Meta with the counts of inquiries and wins manually linked to the Reel. Missing metrics stay missing rather than appearing as measured zero. A saved Instagram token was tested against the published Reel and Meta returned Graph error **10**. Live Insights remain blocked on permission for the existing login mode, including `instagram_manage_insights` and any required linked Page access. The database currently has **zero saved Insights snapshots and zero lead entries**. Post links show tracked attribution, with limits when the source is unknown.

### AI provider integration

Gemini and OpenCode Console share the same provider selection and verified credential workflow. Gemini currently uses the hardcoded `gemini-3.5-flash-lite` endpoint in `gemini_completion`. OpenCode defaults to `qwen3.8-max` with an `OPENCODE_MODEL` override. Fallback environment variable names are `GEMINI_API_KEY` and `OPENCODE_API_KEY`. The owner moved toward the AI Studio free tier after OpenCode cost concerns. Past errors included Gemini HTTP 403 and 404 before a working model configuration. Research model discovery, provider error mapping, quota behavior, and typed resilient responses using current official provider documentation.

## 4. Running and validating the project

Run from the actual mounted project root. The first install needs the appropriate Linux build and graphics libraries, network access for dependencies, and a compatible Rust toolchain. README specifies Rust 1.100 or later for the pinned Rune setup.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/playwright install chromium
cargo build --locked --release --manifest-path desktop-rune/Cargo.toml
.venv/bin/python -m src.desktop --install --autostart
```

```bash
.venv/bin/python -m src.desktop
.venv/bin/python -m src.desktop --background
.venv/bin/python -m src.desktop --web
.venv/bin/python -m src.main --help
```

For isolated development, use `--db` and `--port` with a separate database. Isolate the browser profile, Keep files, and credential namespace as well when testing browser actions. A temporary DB alone does not guarantee browser isolation. Prefer an empty test database and intercepted or locally simulated provider responses.

```bash
.venv/bin/python -m unittest discover -s tests -v
cargo build --locked --manifest-path desktop-rune/Cargo.toml
.venv/bin/python desktop-rune/tests/smoke.py
```

- The last backend regression suite ran 9 tests successfully. It covers timer caps, timer resets, lock coordination, set-aside and rescan, checkpoint stops, post-confirmation checks, the named Friends-row menu fallback, and audio retry/cache behavior.
- The native build was previously successful. **Known harness mismatch from source inspection:** `fake_scan` in `desktop-rune/tests/smoke.py` returns two values, while the production scanner now returns cards, account, and reported count. Update the fixture before interpreting the full native smoke test. The handoff does not claim a fresh native smoke pass.
- Operational logs are `dashboard_data/dispatch-desktop.log`, `dispatch-rune.log`, and optionally `dispatch-window.log`. CLI logs and CSVs are under `logs/`. Use the complete failure stage and HTTP status when diagnosing. In production inspect queue state and aggregate counters without exporting private account data.

## 5. Research brief for the next agent

Produce a prioritized, evidence-backed roadmap. For each proposal give the relevant code path, observed evidence, external source, dependency or permission, expected user benefit, migration impact, verification plan, and what would disprove the proposal. Use recent official Meta, Google, Playwright, Linux desktop, and Rune documentation where applicable. Mark external behavior that requires a fresh live check. Separate a verified bug from an inference or a feature request. The research should cover all tracks below.

1. **Friends discovery and verification.** Explain the mismatch between the Facebook header, Friends listing, and profile tab without assuming they are equivalent. Inspect rendered row accounting, unloaded pages, duplicate canonical URLs and alternate profile URL forms, pagination indicators, search completeness, and deactivated or inaccessible account behavior where evidence exists. Research authorized list sources, including whether an account export can support reconciliation. Distinguish successful live removal, already absent, still listed, deferred, and unknown. Propose per-stage logs, durable records for an attempted mutation, explicit reconciliation, and a safe way to resume without repeatedly applying an ambiguous operation. Test selector changes with live read-only probes and local fixtures. Actual unfriending is an irreversible test action and should be explicitly scoped.
2. **Groups and Facebook publishing.** Design a review queue for US trucking groups based on recent driver activity, relevant load discussions, group rules, and how recently evidence was observed. Verify allowable data sources and current API limits for profiles, Pages and groups. Research the Page token setup and verification flow, recovery after ambiguous submission, scheduling, and status refresh. Preserve the operator’s review before joining or publishing.
3. **Instagram content and audio.** Assess original Reel formats and affordable ways to produce vertical videos locally. Cover caption editing, accessibility, music availability and supported audio controls, research sources for US trends, and feasible evidence for hashtag relevance. Include both manual content and assisted creation. Compare outcome quality against real approved content and lead results.
4. **Instagram scheduling and analytics.** Verify the exact permission path for Insights with the existing Graph login mode and account. Cover supported metrics, freshness, missing values, rate limits, manual publications, account vs media granularity, and privacy-preserving lead linkage. Define how to verify Wake up after a real shutdown, daylight saving transitions, missed slots, interrupted uploads, and duplicate protection.
5. **Reliability, maintainability, and packaging.** Review a stable data directory and drive-independent launcher, path-independent identity with safe migration, Linux packaging, credential lifecycle, backups, schema migrations, a typed frontend and API contract, native/web feature scope, and testing across batches and restarts. Identify minimal architectural changes before suggesting replacements.
6. **Browser testing, deferred.** Keep it as a research option. Compare current Playwright, Playwright CLI and its visual session monitoring, Vercel agent-browser, and Lightpanda only if a concrete need arises. Compare visible supervision, takeover, local memory footprint, app integration, and compatibility. Keep browser work scoped to authorized interactions and platform restriction handling.

Official starting points: [Meta Insights overview](https://developers.facebook.com/docs/insights/overview/), [Meta Insights endpoints](https://developers.facebook.com/docs/insights/references/), [Page feed publishing](https://developers.facebook.com/docs/graph-api/reference/page/feed/), [Meta Page access-token workflow](https://www.postman.com/meta/facebook/documentation/r56bjfd/facebook-api), [Meta Content Library access model](https://developers.facebook.com/documentation/meta-content-library), [Rune](https://github.com/anomalyco/rune), [Playwright for Python](https://playwright.dev/python/docs/intro), [Google Gemini API documentation](https://ai.google.dev/gemini-api/docs).
