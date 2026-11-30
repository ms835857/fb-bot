# Facebook Profile Setup Bot

Human-in-the-loop Playwright workflow for turning an existing personal Facebook profile into a credible US freight dispatch professional profile.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
playwright install chromium
```

Python 3.10+ is required.

## Assets

Place your images in `./assets/` before running the `media` step:

- `profile_photo.jpg` — a clear, professional headshot (square crop recommended).
- `cover_banner.jpg` — a dispatch-themed banner at **820x312** px.

See `assets/README.md`. Missing files are skipped with a warning; they are never fatal.

## Configure

Edit `config.yaml`. The `profile.bio` value must stay within **101 characters** (`profile.bio_max_length`). The supplied default is 92 characters. The longer draft from the specification (153 chars) will be rejected at startup to avoid Facebook rejecting the field.

## Run

Always run `auth` first, then space the remaining steps 24–48 hours apart. Slow, separated edits on an aged account are much less likely to trigger a Facebook security checkpoint than changing the bio, photos, work history, and privacy settings in one session.

```bash
python -m src.main --step auth
python -m src.main --step bio
python -m src.main --step media
python -m src.main --step work
python -m src.main --step privacy
python -m src.main --step all
python -m src.main --dry-run
python -m src.main --help
```

`--dry-run` reuses the same persistent browser profile, opens your profile and Work/Education pages, logs every matching selector for the photo buttons, bio/intro editors, work fields, audience control, and Save button, and writes a screenshot per probe. It never clicks, uploads, or saves. Results go to `./screenshots/` (`dry_run_report.json` plus PNGs). Run `--step auth` first so the session is logged in.

Run commands from this project directory. The persistent Chromium session lives in `./browser_data`, which is git-ignored. No email, password, or 2FA code is stored in code or config.

## Human-in-the-loop behavior

- `--step auth` opens Facebook and waits for you to log in / clear any checkpoint / complete 2FA in the visible browser, then saves the session state.
- Every automated click uses accessible roles, labels, or text. If Facebook changes its DOM, the script warns you, lets you click manually in the open browser, and resumes when you press Enter.
- Photo uploads open the native file chooser via Playwright; you visually verify crop alignment before saving.
- `--step privacy` opens Privacy and Followers settings and prints a checklist for manual verification so non-friends in trucking groups can follow and message you.

## Positioning

Copy is deliberately accurate: brokers and shippers provide loads. An independent dispatcher helps owner-operators with rate negotiation, lane planning, broker packets, and detention/layover recovery — never "provides loads".

## Understated profile mode (`config/profile.json`)

For a casual personal profile instead of the freight-dispatch copy in `config.yaml`, edit `config/profile.json` and run one field at a time:

```bash
python -m src.main --setup-profile --step photo --dry-run
python -m src.main --setup-profile --step photo
python -m src.main --setup-profile --step cover
python -m src.main --setup-profile --step bio
python -m src.main --setup-profile --step intro
python -m src.main --setup-profile --step privacy
```

`profile_photo` / `cover_photo` should point to a natural portrait and a plain scenic or highway image with no logos, phone numbers, or promotional text. `bio` is enforced at 101 chars or fewer. `intro_details` sets one understated work entry, Current City and Hometown, and attempts to hide birthday/relationship/contact from public view. `privacy_check` controls future-post audience (`Friends` or `Public`) and restricts timeline posts/tags to `Only Me`. Each step pauses 10–20 seconds and saves a screenshot in `./screenshots/` for verification. Use `--dry-run` with any step to inspect selectors without changes.

## Cleanup workflow

Cleanup tasks are deliberately separate and capped. Never combine them in one run.

```bash
python -m src.main --clean-posts --dry-run --limit 25
python -m src.main --clean-groups --dry-run --limit 15
python -m src.main --clean-friends --dry-run --limit 15
python -m src.main --clean-posts --limit 25
python -m src.main --clean-groups --limit 15
python -m src.main --clean-friends --limit 15
```

- Posts: Activity Log -> Your Posts. Uses Archive when available, then Hide from profile when offered. Skips posts already marked hidden. A hide is verified when the same Activity Log item displays “Hidden from profile.” If Facebook does not confirm the result, the run stops for review. Hard cap 25/run, 8–18 s between actions.
- Groups: `/groups/joins/`. Skips every entry in `keep_groups.txt`. Hard cap 15/run, 12–25 s between actions.
- Friends: `/friends/list`. Skips every entry in `keep_friends.txt`. Hard cap 15/run, 15–30 s between actions.
- Every processed item is appended to `logs/cleanup_posts.csv`, `logs/cleanup_groups.csv`, or `logs/cleanup_friends.csv` so progress can be tracked across days.
- Any checkpoint, captcha, warning dialog, or blocked notice stops the run immediately and saves a screenshot in `logs/`.
- `--limit` defaults to 5 and is clamped to each task's hard cap. Live group/friend cleanup refuses to start with an empty whitelist.
- Run each `--dry-run` first to confirm current selectors; no clicks, uploads, or saves occur in dry runs.

## Logs

Structured console output plus `logs/fb_profile_setup.log`, cleanup CSVs, and blocker screenshots.

## Dispatch Desk dashboard

Run from the project directory:

```bash
source .venv/bin/activate
read -rsp 'OpenCode Console API key: ' OPENCODE_API_KEY; echo
export OPENCODE_API_KEY
python -m src.dashboard
```

Open [Dispatch Desk](http://127.0.0.1:8765). To try it with manually written drafts, omit the key. The default inference model is `qwen3.8-max`. Set `OPENCODE_MODEL` to use a different OpenCode Console model that supports Chat Completions.

1. Save the Facebook groups you have reviewed, including their audience and posting rules.
2. Update the writing brief to reflect your dispatch services. Generate a draft on demand or save a cadence in hours. The cadence starts paused, and scheduled drafts are generated while the server is running.
3. Edit and approve a draft for one destination. Copy the approved text, open Facebook using the provided link, and submit there.
4. Record whether the post is pending group approval or published. Add the Facebook post URL when available.

The dashboard stores drafts, groups, and settings in `dashboard_data/dispatch.sqlite3`. OpenCode receives the writing brief, saved group names and rules, and recent draft topics to generate suggestions. The approval queue can also be used with original drafts without an API connection.

### Review friends and groups for cleanup

Open [Cleanup](http://127.0.0.1:8765/#cleanup), choose **Friends** or **Groups**, and click **Scan**. The dashboard reads the saved Facebook browser session and lists the entries it can identify. Use the name filter and click **Keep** on each entry you want to protect. Click **Kept** to undo a dashboard selection. Pre-existing keep-file entries stay protected.

The keep buttons update the same lists the cleanup commands read. Scanning and marking entries do not unfriend anyone or leave groups. The review screen does not need an OpenCode API key.

### Friend timer and post ideas

In Dispatch Desktop open **Facebook → Community → Friends cleanup** or **Groups cleanup**. Scan and mark entries to Keep. **Run cleanup now** starts a confirmed batch immediately, with a limit of 10 friends or 15 groups. A successful batch restarts its timer at 24 hours when eligible entries remain. The worker checks the current Keep list before every removal. **Pause cleanup** stops future actions after the current item. The local backend and signed-in Facebook browser session are required. Unverified Facebook results pause the affected timer.

For ideas, create a key in [Google AI Studio](https://aistudio.google.com/apikey) or [OpenCode Console](https://opencode.ai/console), choose the provider under **Settings → AI provider**, and select **Test and connect key**. Dispatch saves the verified key and uses it for both Facebook and Instagram drafts. You can set `GEMINI_API_KEY` or `OPENCODE_API_KEY` before launching the server as a fallback when no key has been saved.

## Dispatch Desktop on Linux

Build the pinned Rune frontend with Rust 1.100 or later, then install the
launcher and enable scheduler startup when you sign in:

```bash
cargo build --locked --release --manifest-path desktop-rune/Cargo.toml
.venv/bin/python -m src.desktop --install --autostart
```

Open **Dispatch Desktop** from the application menu after installation. The
launcher opens the native Rune window and starts the local Python backend if
needed. The backend keeps running when you close the window. Change startup
behavior under **Settings → Automation**. If the project is on a
separate drive, make sure the drive is available at sign-in.

The desktop launcher reuses `dashboard_data/dispatch.sqlite3` and the existing Facebook browser session. Scheduled times, pause state, the cleanup queue, and completed items survive shutdown. If the machine misses one or more scheduled times, the next startup runs at most one overdue batch and starts the normal interval again. If power is lost while a batch is in progress, the scheduler pauses for review.

The Rune app lives in `desktop-rune` and the launcher in `src/desktop.py`.
It uses the same local backend as the browser interface. Run
`.venv/bin/python -m src.desktop --web` to open the browser interface.
On Linux, Rune uses the desktop file chooser for MP4 uploads. Reel previews
open in VLC where available, or in the system browser.

To test the Rune workflows against an isolated database with simulated provider
responses, build the debug binary and run the smoke test:

```bash
cargo build --locked --manifest-path desktop-rune/Cargo.toml
.venv/bin/python desktop-rune/tests/smoke.py
```

## Instagram workspace

Open **Instagram → Posts → New Reel** to write a caption and attach an MP4
without AI. For AI assistance, open **Ideas** and choose a service. Gemini can
match ideas to the authenticated Meta trending music catalog and suggest
relevant hashtags. Add hashtag observations from Instagram in the notes
field. Meta's public hashtag endpoint requires separate app access.

In a Reel draft, open **Choose Instagram audio** to browse trending audio or
search by title or artist. Approve the caption, video and track together.
The API attaches the selected track at publication. Preview plays the original
MP4, and **Listen to track** opens Meta's preview when provided. If a track
only appears in Instagram's editor, choose **Add music in Instagram** as the
publishing method. Then export the MP4, copy the caption, and add the track in
Instagram's editor. Record the publication in Dispatch after posting.

In the [Meta app dashboard](https://developers.facebook.com/apps/2321515375373367/),
open **Use cases → Manage messaging & content on Instagram → Customize →
API setup with Unified login → Generate access tokens**. Select **Generate token**
for `@dev_handyman` and complete Meta's login. The token needs `instagram_basic`
and `instagram_content_publish`. Paste it under **Instagram → Publishing**
in Dispatch Desktop and select **Verify and connect**.

Dispatch saves verified credentials in private files in your Linux user's state
directory (`$XDG_STATE_HOME/dispatch-desktop`, usually
`~/.local/state/dispatch-desktop`). The files use Linux owner-only permissions
and are unencrypted. Queue entries, settings, and leads are saved in SQLite.
After a restart, select **Wake up** in **Publishing** to resume the schedule.
Use **Change token** if Meta expires or revokes it. The schedule defaults to
1 p.m. Eastern and publishes at most one approved Reel per scheduled day.
**Instagram → Posts → Scheduled Reels** shows upcoming captions and publishing times in PKT and
the configured US time zone. **Facebook → Schedule** records planned PKT
times for profile and group drafts that you publish in Facebook. Follow the
post's review controls if an upload was interrupted. Use **Leads** to track
inquiries and link them to a source post.

### Reel templates and Insights

Under **Instagram → Ideas → Reel templates**, enter a title and choose a
format. Edit the shot plan and caption in **Reel drafts and history**, then
attach your MP4 and approve the finished Reel.

Under **Instagram → Leads → Reel performance**, select **Refresh Insights**
on a published Reel to save the available counts from Meta. The panel also
shows inquiries and wins you linked to that Reel. If Meta denies access,
add `instagram_manage_insights` and the required Page access to the Meta app
authorization, then reconnect the Instagram token under **Publishing**.

### Facebook Page publishing

Under **Facebook → Settings → Connections**, enter the Page ID and a Facebook
user token from the app with `pages_manage_posts`, `pages_read_engagement`, and
`pages_show_list`. Dispatch checks your content access and saves the Page
token for that destination. Choose the Page when approving a draft. Use
**Publish approved Page post now** to publish immediately, or save the PKT
time under **Schedule** and select **Schedule with Meta**. Meta handles
that schedule even while Dispatch is closed.

## Project backlog

1. Verify Live Instagram Reel Insights after granting the app permission.
2. Verify Page publishing after connecting a Facebook Page.
3. Evaluate an authorized source for regional Instagram hashtag trends.
   See [implementation research](docs/implementation-research.md).
4. Verify Instagram scheduling through a real laptop restart and Wake up.
5. Pilot browser testing with
   [Playwright CLI](https://github.com/microsoft/playwright-cli), which can
   display active sessions for supervision. Revisit other browser projects if
   the pilot reveals a concrete need.
