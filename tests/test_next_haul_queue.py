import io
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from src.dashboard import next_haul_photo as photo
from src.dashboard import next_haul_pilot as text
from src.dashboard import next_haul_queue as queue
from src.dashboard import next_haul_reel as reel
from src.dashboard.next_haul import Workspace
from src.dashboard.next_haul_meta import CREDENTIAL

PAGE = "1553502031173398"
VERSION = "v27.0"
LINK = "https://www.facebook.com/next-haul/posts/123"
TIME = "2035-12-19T15:00"
AT = text.TextPilot._parse_schedule(TIME)
PHOTO = b"\x89PNG\r\n\x1a\n" + b"queue fixture"
VIDEO = b"\0\0\0\x18ftypisom" + b"queue fixture"


@pytest.fixture
def facebook(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    app = Workspace(tmp_path / "next-haul")
    app.credentials.save(CREDENTIAL, {"page_id": PAGE, "version": VERSION, "verified_at": "fixture"})
    monkeypatch.setattr(queue.time, "time", lambda: AT - 3600)
    monkeypatch.setattr(queue, "pilot_page_token", Mock(return_value="synthetic_page_token"))
    return app


def create(app, asset=None):
    app.create_draft({"title": "Queue post", "caption": "Approved caption", "asset_id": asset})
    draft = app.snapshot()["drafts"][0]
    app.draft_action(draft["id"], {"action": "approve", "revision": draft["revision"]})
    return app.snapshot()["drafts"][0]


def stage(app, draft, schedule=None, **overrides):
    data = {"draft_id": draft["id"], "revision": draft["revision"], "page_id": PAGE, "version": VERSION,
            "scheduled_local": schedule, "confirmed": True, "rights_confirmed": True}
    app.queue.stage({**data, **overrides})
    return app.snapshot()["publication_queue"]["jobs"][0]


def act(app, job, action="submit"):
    app.queue.run({"id": job["id"], "action": action, "confirmed": True})


def test_legacy_history_is_preserved_on_repeat_open_and_blocks_queue_replay(facebook):
    asset_ids = []
    for blob, mime in [(PHOTO, "image/png"), (VIDEO, "video/mp4")]:
        facebook.upload(io.BytesIO(blob), len(blob), mime, "file")
        asset_ids.append(facebook.snapshot()["assets"][0]["id"])
    for asset in [None, None, *asset_ids]:
        create(facebook, asset)
    with facebook.connect() as db:
        common = ("Approved caption", PAGE, VERSION, "verified")
        db.execute("INSERT INTO text_pilot VALUES (1,1,2,?,?,?,?,?,?)", (*common, PAGE + "_101", LINK))
        db.execute("INSERT INTO scheduled_text_pilot VALUES (1,2,2,?,?,?,?,?,?,?)",
                   (*common, PAGE + "_102", LINK, AT))
        db.execute("""
            INSERT INTO photo_pilot(id,draft_id,revision,caption,asset_id,sha256,page_id,version,status,
                                    photo_id,post_id,permalink,scheduled_at)
            SELECT 1,3,2,'Approved caption',id,sha256,?,?,'verified','103',?,?,?
              FROM assets WHERE id=?
        """, (PAGE, VERSION, PAGE + "_103", LINK, AT, asset_ids[0]))
        db.execute("""
            INSERT INTO reel_pilot
            SELECT 1,4,2,'Approved caption',id,sha256,'fixture',?,?,'verified','104',? FROM assets WHERE id=?
        """, (PAGE, VERSION, LINK, asset_ids[1]))
        db.execute("DROP VIEW next_haul_pilot_history")
        db.execute("DROP TABLE facebook_queue")

    reopened = Workspace(facebook.root)
    view = reopened.snapshot()["publication_queue"]
    assert view == Workspace(facebook.root).snapshot()["publication_queue"]
    assert view["jobs"] == []
    assert [(row["draft_id"], row["remote_id"], row["scheduled_at"]) for row in view["history"]] == [
        (4, "104", None), (3, PAGE + "_103", AT), (2, PAGE + "_102", AT), (1, PAGE + "_101", None)
    ]
    assert all(row["permalink"] == LINK for row in view["history"])
    for draft in reopened.snapshot()["drafts"]:
        with pytest.raises(ValueError, match="already has"):
            stage(reopened, draft)
        with pytest.raises(ValueError, match="publishing history"):
            reopened.draft_action(draft["id"], {"revision": 2, "action": "reopen"})


def test_two_schedules_have_independent_ids_and_only_reconcile_after_restart(facebook, monkeypatch):
    send = Mock(side_effect=[{"id": PAGE + "_101"}, {"id": PAGE + "_102"}])
    read = Mock(side_effect=lambda _v, remote, _token, **_fields:
                {"id": remote, "message": "Approved caption", "is_published": queue.time.time() >= AT,
                 "scheduled_publish_time": AT, "permalink_url": LINK})
    monkeypatch.setattr(queue, "send_text_post", send)
    monkeypatch.setattr(text, "graph_get", read)
    jobs = [stage(facebook, create(facebook), TIME) for _ in range(2)]
    with pytest.raises(ValueError, match="pause and dry"):
        act(facebook, jobs[0])
    send.assert_not_called()
    facebook.controls({"paused": False, "dry_run": False})
    for job in jobs:
        act(facebook, job)
    assert [job["status"] for job in facebook.snapshot()["publication_queue"]["jobs"]] == ["scheduled"] * 2
    assert [call.kwargs for call in send.call_args_list] == [{"scheduled_at": AT}] * 2
    monkeypatch.setattr(queue.time, "time", lambda: AT + 30)
    reopened = Workspace(facebook.root)
    reopened.controls({"paused": True, "dry_run": True})
    reopened.queue.reconcile()
    statuses = reopened.snapshot()["publication_queue"]["jobs"]
    assert [(job["status"], job["remote_id"]) for job in statuses] == [
        ("verified", PAGE + "_102"), ("verified", PAGE + "_101")
    ]
    assert send.call_count == 2


def test_withdraw_requires_a_fresh_revision_and_destination_approval(facebook):
    draft = create(facebook)
    with pytest.raises(ValueError, match="destination"):
        stage(facebook, draft, page_id="1")
    with pytest.raises(ValueError, match="exact caption"):
        stage(facebook, draft, confirmed=False)
    job = stage(facebook, draft)
    with pytest.raises(ValueError, match="Remove the queue approval"):
        facebook.draft_action(draft["id"], {"action": "reopen", "revision": draft["revision"]})
    act(facebook, job, "withdraw")
    facebook.draft_action(draft["id"], {"action": "reopen", "revision": draft["revision"]})
    with pytest.raises(ValueError, match="current draft"):
        stage(facebook, draft)
    with pytest.raises(ValueError, match="unavailable"):
        act(facebook, job)


def test_ambiguous_send_is_reserved_once_across_threads_and_restart(facebook, monkeypatch):
    send = Mock(side_effect=ValueError("timeout"))
    monkeypatch.setattr(queue, "send_text_post", send)
    facebook.controls({"paused": False, "dry_run": False})
    job = stage(facebook, create(facebook))

    def attempt():
        try:
            act(facebook, job)
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        errors = list(pool.map(lambda _: attempt(), range(2)))
    assert any("timeout" in message for message in errors)
    assert any("already submitted" in message for message in errors)
    reopened = Workspace(facebook.root)
    saved = reopened.snapshot()["publication_queue"]["jobs"][0]
    assert saved["status"] == "sending"
    assert saved["issue"] == "unknown_submission"
    assert "timeout" not in repr(saved)
    with pytest.raises(ValueError, match="already submitted"):
        act(reopened, job)
    with pytest.raises(ValueError, match="never been submitted"):
        act(reopened, job, "withdraw")
    send.assert_called_once()


def test_photo_schedule_checks_the_approved_asset_and_records_both_meta_ids(facebook, monkeypatch):
    facebook.upload(io.BytesIO(PHOTO), len(PHOTO), "image/png", "photo.png")
    asset = facebook.snapshot()["assets"][0]["id"]
    draft = create(facebook, asset)
    with pytest.raises(ValueError, match="permission"):
        stage(facebook, draft, TIME, rights_confirmed=False)
    job = stage(facebook, draft, TIME)
    send = Mock(return_value={"id": "103", "post_id": PAGE + "_123"})
    monkeypatch.setattr(queue, "send_photo_post", send)
    monkeypatch.setattr(photo, "graph_get", Mock(return_value={
        "id": PAGE + "_123", "message": draft["caption"], "is_published": False, "scheduled_publish_time": AT,
    }))
    facebook.controls({"paused": False, "dry_run": False})
    (facebook.media / asset).write_bytes(PHOTO + b"changed")
    with pytest.raises(ValueError, match="image changed"):
        act(facebook, job)
    send.assert_not_called()
    (facebook.media / asset).write_bytes(PHOTO)
    act(facebook, job)
    send.assert_called_once_with(VERSION, PAGE, "synthetic_page_token", draft["caption"], "image/png", PHOTO,
                                 scheduled_at=AT)
    saved = facebook.snapshot()["publication_queue"]["jobs"][0]
    assert (saved["status"], saved["photo_id"], saved["post_id"]) == ("scheduled", "103", PAGE + "_123")


def test_reel_queue_uses_its_own_upload_record(facebook, monkeypatch):
    facebook.upload(io.BytesIO(VIDEO), len(VIDEO), "video/mp4", "reel.mp4")
    draft = create(facebook, facebook.snapshot()["assets"][0]["id"])
    monkeypatch.setattr(queue, "reel_spec", Mock(return_value="validated video"))
    with pytest.raises(ValueError, match="immediate"):
        stage(facebook, draft, TIME)
    job = stage(facebook, draft)
    phase = Mock(side_effect=[{"video_id": "104"}, {"success": True}])
    monkeypatch.setattr(reel, "reel_phase", phase)
    upload = Mock(return_value={"success": True})
    monkeypatch.setattr(reel, "upload_reel", upload)
    monkeypatch.setattr(reel, "graph_get", Mock(side_effect=[
        {"id": "104", "status": {"video_status": "processing"}},
        {"id": "104", "status": {"processing_phase": {"status": "complete"},
                                 "publishing_phase": {"publish_status": "published"}}},
        {"data": [{"id": "104", "description": draft["caption"]}]},
    ]))
    facebook.controls({"paused": False, "dry_run": False})
    act(facebook, job)
    assert facebook.snapshot()["publication_queue"]["jobs"][0]["status"] == "processing"
    act(Workspace(facebook.root), job, "check")
    snapshot = facebook.snapshot()
    assert snapshot["reel_pilot"] is None
    assert snapshot["publication_queue"]["jobs"][0]["permalink"] == "https://www.facebook.com/reel/104"
    assert phase.call_count == 2
    upload.assert_called_once()


def test_legacy_ready_row_cannot_send_a_draft_claimed_by_queue(facebook, monkeypatch):
    draft = create(facebook)
    facebook.pilot.prepare(draft["id"], draft["caption"], PAGE)
    job = stage(facebook, draft)
    send = Mock()
    monkeypatch.setattr(text, "pilot_page_token", Mock(return_value="synthetic_page_token"))
    monkeypatch.setattr(text, "send_text_post", send)
    facebook.controls({"paused": False, "dry_run": False})
    with pytest.raises(ValueError, match="already has a publication"):
        facebook.pilot.run({})
    assert job["status"] == "ready"
    send.assert_not_called()


def test_batch_approval_and_daily_plan_are_atomic(facebook):
    drafts = []
    for title in ("Monday", "Tuesday", "Wednesday"):
        facebook.create_draft({"title": title, "caption": title})
        drafts.append(facebook.snapshot()["drafts"][0])
    items = [{"draft_id": draft["id"], "revision": draft["revision"]} for draft in drafts]
    stale = [items[0], {**items[1], "revision": 999}]
    with pytest.raises(ValueError, match="changed"):
        facebook.approve_drafts({"items": stale, "confirmed": True})
    assert all(not draft["approved_hash"] for draft in facebook.snapshot()["drafts"])
    facebook.approve_drafts({"items": items, "confirmed": True})
    assert all(draft["approved_hash"] for draft in facebook.snapshot()["drafts"])

    def plan(ids_and_days):
        return {"confirmed":True, "page_id":PAGE, "version":VERSION,
                "items":[{"draft_id": identifier,"revision":2,"scheduled_local":when}
                         for identifier, when in ids_and_days]}
    with pytest.raises(ValueError, match="one post"):
        facebook.queue.stage_batch(plan([(1, TIME), (2, "2035-12-19T16:00")]))
    assert facebook.snapshot()["publication_queue"]["jobs"] == []
    facebook.queue.stage_batch(plan([(1, TIME), (2, "2035-12-20T15:00")]))
    with pytest.raises(ValueError, match="already has"):
        facebook.queue.stage_batch(plan([(3, "2035-12-20T16:00")]))
    jobs = facebook.snapshot()["publication_queue"]["jobs"]
    assert [(job["draft_id"],job["scheduled_at"],job["status"]) for job in jobs] == [
        (2, AT + 86400, "ready"), (1, AT, "ready")
    ]


def test_required_photo_credit_is_separate_from_caption_and_sent(facebook, monkeypatch):
    facebook.upload(io.BytesIO(PHOTO), len(PHOTO), "image/png", "photo.png")
    asset = facebook.snapshot()["assets"][0]["id"]
    credit = "Photographer, CC BY 2.0. https://creativecommons.org/licenses/by/2.0/"
    with facebook.connect() as db:
        db.execute("UPDATE assets SET public_credit=? WHERE id=?", (credit, asset))
    draft = create(facebook, asset)
    job = stage(facebook, draft, TIME)
    expected = draft["caption"] + "\n\n" + credit
    assert job["caption"] == expected
    assert facebook.snapshot()["drafts"][0]["caption"] == draft["caption"]
    send = Mock(return_value={"id":"103","post_id":PAGE+"_123"})
    monkeypatch.setattr(queue, "send_photo_post", send)
    monkeypatch.setattr(photo, "graph_get", Mock(return_value={
        "id":PAGE+"_123", "message":expected, "is_published":False, "scheduled_publish_time":AT,
    }))
    facebook.controls({"paused":False,"dry_run":False})
    act(facebook, job)
    send.assert_called_once_with(VERSION, PAGE, "synthetic_page_token", expected, "image/png", PHOTO, scheduled_at=AT)
