"""Operator-guided Facebook group handoff and advisory pacing."""
from difflib import SequenceMatcher
from random import SystemRandom
from time import time

from . import approvals


def prepare(app, data):
    draft_id = data.get("draft_id")
    if type(draft_id) is not int:
        raise ValueError("Choose an approved group draft.")
    with app.connect() as db:
        draft = db.execute("""SELECT d.*,g.url AS group_url,g.name AS group_name,g.rules AS group_rules
            FROM drafts d JOIN groups g ON d.destination=g.url WHERE d.id=? AND d.status='approved'
            AND d.page_id IS NULL AND d.destination=g.url""", (draft_id,)).fetchone()
        if not draft:
            raise ValueError("Approve this draft for its saved group first.")
        # The hash must describe the content currently shown to the operator.
        if (draft["approval_state"] != "APPROVED" or not draft["approved_at"] or
                approvals.payload_hash(draft) != draft["approved_payload_hash"]):
            raise ValueError("APPROVAL_HASH_MISMATCH")
        if db.execute("SELECT dry_run_mode FROM settings").fetchone()[0]:
            from .journal import dry_run
            dry_run(db, "facebook_group", draft_id, {"result":"ready", "browser_opened":False})
            return {"dry_run":True, "body":draft["body"], "group":draft["group_name"],
                    "rules":draft["group_rules"], "warnings":[], "browser_state":"NOT_RUNNING"}
        recent = db.execute("""SELECT p.body,p.confirmed_at,g.name FROM guided_group_posts p
            JOIN groups g ON g.id=p.group_id ORDER BY p.confirmed_at DESC LIMIT 5""").fetchall()
    warnings = []
    if recent:
        elapsed = max(0, (time() - recent[0]["confirmed_at"]) / 60)
        # Advisory window, freshly chosen for each preparation. It does not block the operator.
        if elapsed < SystemRandom().uniform(6, 12):
            warnings.append(f"Pacing nudge: You posted to {recent[0]['name']} {elapsed:.0f} minutes ago. Consider waiting a few minutes.")
        if any(SequenceMatcher(None, draft["body"].lower(), item["body"].lower()).ratio() > .65 for item in recent):
            warnings.append("This copy closely resembles a recent group post. Check the wording before posting.")
    state = app.browser_manager.open("facebook", draft["group_url"])
    return {"body": draft["body"], "group": draft["group_name"], "rules": draft["group_rules"],
            "media_path": None, "warnings": warnings, "browser_state": state["state"]}


def record_confirmation(db, draft_id, outcome):
    draft = db.execute("""SELECT g.id AS group_id,d.body,d.destination,g.url FROM drafts d
        LEFT JOIN groups g ON g.url=d.destination WHERE d.id=?""", (draft_id,)).fetchone()
    if draft and draft["group_id"] and draft["destination"] == draft["url"]:
        # A pending post can later become published; keep one confirmed event per draft.
        existing = db.execute("SELECT id FROM guided_group_posts WHERE draft_id=?", (draft_id,)).fetchone()
        if existing:
            db.execute("UPDATE guided_group_posts SET outcome=? WHERE id=?", (outcome, existing["id"]))
        else:
            db.execute("INSERT INTO guided_group_posts(draft_id,group_id,body,outcome,confirmed_at) VALUES(?,?,?,?,?)",
                       (draft_id, draft["group_id"], draft["body"], outcome, time()))
