"""Validated data models shared by planning and prompt emission."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Scene(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str = Field(min_length=1)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    beat: str = ""
    voiceover: str
    shot_size: str
    camera_motion: str
    subject_action: str
    environment: str
    lighting: str = ""
    visual_type: Literal["ai_video", "stock", "text_card", "screen_recording"] = "text_card"
    on_screen_text: str = ""
    transition_out: str = ""


class ScenePlan(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    version: Literal["1.0"] = "1.0"
    workspace: Literal["instagram", "facebook"]
    platform: Literal["reels", "feed", "page"]
    audience: str = Field(min_length=3)
    angle: str = Field(min_length=10)
    goal: str = ""
    total_duration_sec: int = Field(ge=15, le=90)
    aspect_ratio: Literal["9:16", "16:9", "1:1", "4:5"]
    fps: Literal[24, 25, 30]
    tone: str
    hook: str = Field(max_length=120)
    cta: str
    scenes: list[Scene] = Field(min_length=3, max_length=8)
    caption: str = Field(max_length=2200)
    hashtags: list[str] = Field(max_length=12)
    cover_text: str = Field(max_length=60)
    first_comment: str = Field(default="", max_length=2200)
    music_note: str
    ai_label_required: bool = False

    @model_validator(mode="after")
    def validate_timeline(self):
        previous_end = 0.0
        if len({scene.id for scene in self.scenes}) != len(self.scenes):
            raise ValueError("Scene IDs must be unique.")
        duration = 0.0
        for scene in self.scenes:
            if scene.end <= scene.start:
                raise ValueError(f"Scene {scene.id} must end after it starts.")
            if scene.start < previous_end - 1e-6:
                raise ValueError("Scenes must not overlap and must be in chronological order.")
            previous_end = scene.end
            duration += scene.end - scene.start
        if abs(duration - self.total_duration_sec) > 0.5:
            raise ValueError("Scene durations must sum to total_duration_sec within 0.5 seconds.")
        if self.platform == "reels" and not 15 <= self.total_duration_sec <= 90:
            raise ValueError("Reels must be 15 to 90 seconds.")
        if any(not tag.startswith("#") for tag in self.hashtags):
            raise ValueError("Hashtags must start with #.")
        return self


class Shot(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    shot_id: str = Field(min_length=1)
    scene_id: str = Field(min_length=1)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    duration_sec: float = Field(gt=0)
    shot_size: str
    angle: str = ""
    lens: str = ""
    depth_of_field: str = ""
    camera_motion: str
    subject: str
    subject_action: str
    environment: str
    lighting: str = ""
    palette: str = ""
    audio: str = ""
    dialogue: str | None = None
    transition_in: str = ""
    transition_out: str = ""
    negative: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_timing(self):
        if self.end <= self.start or abs((self.end - self.start) - self.duration_sec) > 0.05:
            raise ValueError("Shot duration must equal end minus start.")
        return self


class RenderPack(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    pack_id: str = Field(min_length=1)
    created_at: str
    scene_plan_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    models: list[str]
    lint_errors: int = Field(ge=0)
    lint_warnings: int = Field(ge=0)
    files: dict[str, str]


class LintFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    code: str
    severity: Literal["error", "warning", "info"]
    message: str
    scene_id: str | None = None
    shot_id: str | None = None
