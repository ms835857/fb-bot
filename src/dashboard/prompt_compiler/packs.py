"""Export local render packs and keep their catalog in SQLite."""

import csv
import hashlib
import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .compiler import PromptCompiler
from .models import ScenePlan
from .planner import ScenePlanner


class Packs:
    def __init__(self, app):

        self.app = app
        self.root = app.path.parent / "render-packs"
        with app.connect() as db:
            db.executescript((Path(__file__).parents[1] / "migrations/0003_render_runs.sql").read_text())

    def index(self):
        with self.app.connect() as db:
            return {"packs": [dict(row) for row in db.execute(
                "SELECT pack_id,pack_path,models_json,rating,created_at FROM render_runs ORDER BY id DESC"
            )], "models": list(PromptCompiler().profiles)}

    def rate(self, data):
        rating = data.get("rating")
        if type(rating) is not int or not 1 <= rating <= 5:
            raise ValueError("Choose a rating from 1 to 5.")
        pack_id = data.get("pack_id")
        if not isinstance(pack_id, str):
            raise ValueError("Choose a render pack.")
        with self.app.connect() as db:
            if not db.execute("UPDATE render_runs SET rating=?, updated_at=? WHERE pack_id=?",
                              (rating, datetime.now(timezone.utc).isoformat(), pack_id)).rowcount:
                raise ValueError("Render pack not found.")
        return self.index()

    def plan(self, data):
        if self.app.provider != "gemini":
            raise ValueError("Connect Gemini in Settings first.")
        import os

        model = os.getenv("DISPATCH_SCENE_MODEL", "gemini-3.5-flash-lite")
        return ScenePlanner(self.app.connect, self.app.key, model).plan(data.get("brief")).model_dump()

    def export(self, data):
        try:
            plan = ScenePlan.model_validate(data.get("plan"))
        except ValueError:
            raise ValueError("Enter a valid scene plan.") from None
        compiler = PromptCompiler()
        models = data.get("models")
        if (not isinstance(models, list) or not models or len(models) > len(compiler.profiles)
                or any(not isinstance(model, str) or model not in compiler.profiles for model in models)):
            raise ValueError("Choose configured video models.")
        compiled = [compiler.compile(plan, model) for model in dict.fromkeys(models)]
        findings = [dict(item.model_dump(), model=result.model_id)
                    for result in compiled for item in result.findings]
        if any(not result.valid for result in compiled):
            return {"findings": findings, "prompts": {}}

        now = datetime.now(timezone.utc)
        pack_id = f"{now:%Y-%m-%d}-{uuid4().hex[:12]}"
        destination = self.root / pack_id
        self.root.mkdir(exist_ok=True)
        plan_json = plan.model_dump_json(indent=2)
        digest = hashlib.sha256(plan_json.encode()).hexdigest()
        prompts = {}
        with tempfile.TemporaryDirectory(dir=self.root) as staging:

            folder = Path(staging) / pack_id
            folder.mkdir()

            def write(name, content):
                path = folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")

            write("00-director-brief.md", f"# {plan.angle}\n\n{plan.audience}\n\n{plan.goal}\n\n{plan.hook}\n")
            write("01-scene-plan.json", plan_json)
            with (folder / "02-shot-list.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["model", "shot_id", "scene_id", "start", "end", "shot_size", "camera", "action", "audio"])
                for result in compiled:
                    for clip in result.clips:
                        shot = clip.shot
                        writer.writerow([result.model_id, shot.shot_id, shot.scene_id, shot.start,
                                         shot.end, shot.shot_size, shot.camera_motion, shot.subject_action, shot.audio])
            for result in compiled:
                model = result.model_id
                if isinstance(result.clips[0].prompt, dict):
                    content = json.dumps([clip.prompt for clip in result.clips], ensure_ascii=False, indent=2)
                    extension = "json"
                else:
                    content = "\n\n".join(f"{clip.shot.shot_id} ({clip.generation_seconds}s)\n{clip.prompt}"
                                          for clip in result.clips)
                    extension = "txt"
                prompts[model] = content
                write(f"03-prompts/{model}.{extension}", content)
                for clip in result.clips:
                    write(f"06-reference-frames/{model}/{clip.shot.shot_id}.first-frame.txt", clip.reference_frame)
            write("04-negative-prompt.txt", "\n".join(
                f"{result.model_id} {clip.shot.shot_id}: {', '.join(clip.negative_prompt)}"
                for result in compiled for clip in result.clips if clip.negative_prompt))
            write("05-continuity-sheet.md", "# Continuity\n\n" + "\n".join(
                f"- {scene.id}: {scene.environment}. {scene.lighting}" for scene in plan.scenes))
            write("07-voiceover.txt", "\n".join(
                f"{scene.start:g}–{scene.end:g}s {scene.voiceover}" for scene in plan.scenes))
            write("09-assembly.md", f"# Assembly\n\n{plan.aspect_ratio} · {plan.fps} fps\n\n{plan.music_note}\n\n"
                  "Trim generated clips to the shot ranges in the CSV. Add captions after recording narration.\n")
            write("10-checklist.md", "# Generation settings\n\n" + "\n".join(
                f"- {result.model_id} {clip.shot.shot_id}: {clip.generation_seconds}s, {plan.aspect_ratio}"
                for result in compiled for clip in result.clips))
            write("manifest.json", json.dumps({"pack_id": pack_id, "scene_plan_hash": "sha256:" + digest, "created_at": now.isoformat(),
                  "models": list(prompts), "findings": findings}, ensure_ascii=False, indent=2))
            folder.rename(destination)
            try:
                with self.app.connect() as db:
                    db.execute("""INSERT INTO render_runs
                        (pack_id,scene_plan_json,scene_plan_hash,models_json,pack_path,lint_json,created_at,updated_at)
                        VALUES (?,?,?,?,?,?,?,?)""",
                        (pack_id, plan_json, digest, json.dumps(list(prompts)), str(destination),
                         json.dumps(findings), now.isoformat(), now.isoformat()))
            except Exception:
                shutil.rmtree(destination)
                raise
        return {"pack_id": pack_id, "path": str(destination), "findings": findings, "prompts": prompts}
