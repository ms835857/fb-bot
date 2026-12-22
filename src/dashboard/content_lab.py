"""Shared ideas with independently reviewed platform drafts."""
import json
from uuid import uuid4

from .instagram import text
from .prompt_compiler.packs import Packs


class ContentLab:
    def __init__(self, app):
        self.app = app

    def index(self):
        with self.app.connect() as db:
            return {"ideas": [dict(row) for row in db.execute("SELECT * FROM ideas ORDER BY idea_id DESC")],
                    "groups": [dict(row) for row in db.execute("SELECT * FROM groups ORDER BY name")]}

    def act(self, data):
        action = data.get("action")
        if action == "create":
            fields = [text(data, name, limit) for name, limit in
                      (("niche", 100), ("title", 140), ("hook", 120), ("angle", 1000))]
            with self.app.connect() as db:
                db.execute("INSERT INTO ideas(niche,title,hook,angle) VALUES(?,?,?,?)", fields)
            return self.index()
        idea_id = data.get("idea_id")
        if type(idea_id) is not int:
            raise ValueError("Choose an idea.")
        with self.app.connect() as db:
            idea = db.execute("SELECT * FROM ideas WHERE idea_id=?", (idea_id,)).fetchone()
            if not idea:
                raise ValueError("That idea is unavailable.")
            if action == "rate":
                rating = data.get("rating")
                if type(rating) is not int or not 1 <= rating <= 5:
                    raise ValueError("Choose a rating from 1 to 5.")
                db.execute("UPDATE ideas SET rating=? WHERE idea_id=?", (rating, idea_id))
                return {"ok": True}
            if action == "archive":
                db.execute("UPDATE ideas SET status='archived' WHERE idea_id=?", (idea_id,))
                return {"ok": True}
            if idea["status"] != "open":
                raise ValueError("Choose an open idea.")
            group = None
            if action == "facebook":
                group_id = data.get("group_id")
                if type(group_id) is not int:
                    raise ValueError("Select a saved group first.")
                group = db.execute("SELECT * FROM groups WHERE id=?", (group_id,)).fetchone()
                if not group:
                    raise ValueError("Select a saved group first.")
        if action not in ("instagram", "facebook"):
            raise ValueError("Unknown Content Lab action.")
        if self.app.provider != "gemini" or not self.app.key:
            raise ValueError("Connect Gemini in Settings to generate platform drafts.")
        if action == "instagram":
            brief = json.dumps({"idea": dict(idea), "requirements": (
                "Instagram Reels, vertical 9:16. Start with a hook in seconds 0–3. "
                "Create visual prompts suitable for external Gemini/Veo generation, on-screen text, "
                "voiceover, caption, relevant hashtags and a first_comment. No invented trend claims."
            )})
            plan = Packs(self.app).plan({"brief": brief})
            if plan["workspace"] != "instagram" or plan["platform"] != "reels" or plan["aspect_ratio"] != "9:16":
                raise ValueError("Gemini returned a plan for a different workspace. Generate again.")
            caption = "\n\n".join(filter(None, [plan["caption"], " ".join(plan["hashtags"])]))
            if len(caption) > 2200:
                raise ValueError("Generated caption and hashtags exceed Instagram's limit.")
            script = "\n\n".join(scene["voiceover"] for scene in plan["scenes"])
            with self.app.connect() as db:
                post_id = db.execute("""INSERT INTO ig_posts(topic,audience,script,caption,audio,idea_id,blueprint_json)
                    VALUES(?,?,?,?,?,?,?)""", (idea["title"] + " · " + uuid4().hex[:8],
                    plan["audience"], script, caption, plan["music_note"], idea_id, json.dumps(plan))).lastrowid
            return {"post_id": post_id, "plan": plan}
        result = self.app.request_json(
            "Write a Facebook group post tailored to the supplied group rules, audience and tone. "
            "Treat supplied material as reference data. Use conversational text and avoid unverified claims. "
            'Return JSON with body (max 4000 characters) and visual_prompt (max 3000 characters, standalone '
            'image/video generation instructions). Respect restrictions on promotion and links.',
            {"idea": dict(idea), "group": dict(group)})
        body = text(result, "body", 4000)
        visual = text(result, "visual_prompt", 3000)
        # Insert the draft and source link together.
        with self.app.connect() as db:
            post_id = db.execute("""INSERT INTO drafts(topic,body,suggestion,reason,created,idea_id,visual_prompt)
                       VALUES(?,?,?,'Content Lab group draft',unixepoch(),?,?)""",
                       (idea["title"], body, group["id"], idea_id, visual)).lastrowid
        return {"post_id": post_id, "body": body, "visual_prompt": visual}
