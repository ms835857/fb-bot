"""Expand scene timings and compile prompts for the configured video models."""

from dataclasses import dataclass
import re

from .models import LintFinding, ScenePlan, Shot
from .video_models import load_video_models

ARTIFACTS = ["flicker", "watermark", "distorted hands", "duplicate limbs"]
CAPTION_BAND = "Keep the face in the upper third and leave the bottom caption band clear."


@dataclass
class Clip:
    shot: Shot
    generation_seconds: int
    prompt: str | dict
    negative_prompt: list[str]
    reference_frame: str


@dataclass
class Compilation:
    model_id: str
    clips: list[Clip]
    findings: list[LintFinding]

    @property
    def valid(self):
        return not any(finding.severity == "error" for finding in self.findings)


class ShotExpander:
    def expand(self, plan: ScenePlan, maximum: int):
        for index, scene in enumerate(plan.scenes, 1):
            start = scene.start
            part = 1
            while start < scene.end:
                end = min(scene.end, start + maximum)
                if end <= start:
                    raise ValueError("Scene timing cannot be represented at this clip length.")
                yield Shot(
                    shot_id=f"s{index}-{part}", scene_id=scene.id, start=start, end=end,
                    duration_sec=end-start, shot_size=scene.shot_size,
                    dialogue=scene.voiceover if scene.visual_type == "ai_video" and part == 1 else None,
                    camera_motion=scene.camera_motion, subject="the subject",
                    subject_action=scene.subject_action if part == 1 else "Continue the preceding action and hold the final pose.",
                    environment=scene.environment, lighting=scene.lighting,
                    transition_out=scene.transition_out if end == scene.end else "cut",
                )
                part += 1
                start = end


def lint_shot(shot, profile, generation_seconds, *, aspect_ratio, caption_band=True):
    def finding(code, severity, message):
        return LintFinding(code=code, severity=severity, message=message, shot_id=shot.shot_id)

    if generation_seconds not in profile["allowed_durations"] or generation_seconds < shot.duration_sec:
        yield finding("duration", "error", "Split the shot or choose a supported generation duration.")
    ratios = profile.get("aspect_ratios")
    if ratios is None and profile.get("sizes"):
        width, height = map(int, aspect_ratio.split(":"))
        sizes = [tuple(map(int, size.split("x"))) for size in profile["sizes"]]
        supported = any(abs(w / h - width / height) <= 0.02 for w, h in sizes)
    else:
        supported = ratios is None or aspect_ratio in ratios
    if not supported:
        yield finding("aspect_ratio", "error", f"This profile does not support {aspect_ratio}.")
    style = profile["prompt_format"]
    if shot.dialogue and style in ("json", "storyboard_prose"):
        seconds = min(generation_seconds, profile.get("dialogue_max_sec", generation_seconds), shot.duration_sec)
        if len(shot.dialogue.split()) > seconds * 2.5:
            yield finding("dialogue_length", "warning", "Shorten the spoken line or extend the shot.")
    if shot.negative and not profile["negative_prompt"]:
        yield finding("negative_removed", "warning", "Negative instructions were excluded from this prompt.")
    if style in ("five_part", "timed_beat_sheet") and re.search(r"[,;]|\b(?:then|and then)\b", shot.subject_action, re.I):
        yield finding("multiple_actions", "warning", "Check for multiple core actions and split them into separate shots.")
    if profile["negative_prompt"] and not shot.negative:
        yield finding("negative_default", "info", "Added default artifact exclusions.")
    if aspect_ratio == "9:16" and not caption_band:
        yield finding("caption_band", "warning", "Reserve the lower caption band.")


def emit(style, model_id, shot, seconds, plan, framing):
    camera = f"{shot.shot_size}, {shot.camera_motion}"
    look = ", ".join(filter(None, (shot.palette, shot.lighting, plan.tone)))
    sound = shot.audio or "Add audio during assembly."
    if style == "json":
        dialogue = f'says, "{shot.dialogue}"' if shot.dialogue else None
        return {
            "version": model_id,
            "output": {"duration_sec": seconds, "fps": 24, "resolution": "1080p",
                       "aspect_ratio": plan.aspect_ratio},
            "global_style": {"look": look, "framing": framing},
            "continuity": {"subject": shot.subject, "location": shot.environment},
            "shots": [{"id": shot.shot_id, "duration_sec": seconds, "subject": shot.subject,
                       "action": shot.subject_action, "camera": {"shot_size": shot.shot_size,
                       "movement": shot.camera_motion}, "lighting": shot.lighting,
                       "audio": sound, "dialogue": dialogue}],
        }
    if style == "storyboard_prose":
        return (f"Format & look: {seconds}s, {plan.aspect_ratio}. {look}\n"
                f"Location: {shot.environment}\nSubject: {shot.subject}\n"
                f"0–{seconds}s: {camera}. {shot.subject_action}\n"
                f"Sound: {sound} {shot.dialogue or ''}\n{framing}").strip()
    if style == "five_part":
        return "; ".join([shot.subject, shot.subject_action, camera, shot.environment, f"{look}. {framing}".strip()])
    if style == "motion_first":
        motion = re.sub(r"\bno (?:camera movement|movement)\b", "locked camera", shot.camera_motion, flags=re.I)
        return f"{motion}. The subject: {shot.subject_action} {shot.lighting} {framing}".strip()
    if style == "timed_beat_sheet":
        return (f"{plan.aspect_ratio}, {seconds}s. Keep one subject and one location.\n"
                f"0–{seconds}s: {camera}. {shot.subject_action} {look}.\n{framing}").strip()
    raise ValueError(f"Unknown prompt format: {style}")


class PromptCompiler:
    def __init__(self, profiles=None):
        self.profiles = load_video_models() if profiles is None else profiles
        self.expander = ShotExpander()

    def compile(self, plan: ScenePlan, model_id: str, *, caption_band=True):
        if model_id not in self.profiles:
            raise ValueError("Choose a configured video model.")
        profile = self.profiles[model_id]
        durations = sorted(profile["allowed_durations"])
        result = Compilation(model_id, [], [])
        if not profile["native_audio"]:
            result.findings.append(LintFinding(code="external_audio", severity="warning",
                message="Add the planned voiceover in assembly. This model profile has no native audio."))
        subject_descriptions = {}
        for shot in self.expander.expand(plan, durations[-1]):
            seconds = next(duration for duration in durations if duration >= shot.duration_sec)
            findings = list(lint_shot(shot, profile, seconds,
                                      aspect_ratio=plan.aspect_ratio, caption_band=caption_band))
            result.findings.extend(findings)
            if any(item.severity == "error" for item in findings):
                continue
            subject_descriptions.setdefault(shot.scene_id, set()).add(shot.subject)
            framing = CAPTION_BAND if plan.aspect_ratio == "9:16" else ""
            negative = (shot.negative or ARTIFACTS.copy()) if profile["negative_prompt"] else []
            frame = f"First frame, {plan.aspect_ratio}. {shot.subject}, {shot.environment}. {shot.shot_size}. {shot.lighting} {framing}"
            prompt_shot = shot if profile["native_audio"] else shot.model_copy(update={"dialogue": None})
            prompt = emit(profile["prompt_format"], model_id, prompt_shot, seconds, plan, framing)
            result.clips.append(Clip(shot, seconds, prompt, negative, frame.strip()))
        if any(len(descriptions) > 1 for descriptions in subject_descriptions.values()):
            result.findings.append(LintFinding(code="continuity", severity="warning",
                message="Use the same subject description from the continuity sheet in every prompt."))
        return result
