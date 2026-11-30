"""Unit tests for the structured scene plan and video prompt compiler."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.dashboard.prompt_compiler.compiler import PromptCompiler, lint_shot
from src.dashboard.prompt_compiler.models import ScenePlan, Shot
from src.dashboard.prompt_compiler.video_models import load_video_models


def make_scene(scene_id, start, end, **overrides):
    values = {
        "id": scene_id,
        "start": start,
        "end": end,
        "beat": f"Beat {scene_id}",
        "voiceover": f"Explain beat {scene_id} clearly.",
        "shot_size": "medium shot",
        "camera_motion": "slow push in",
        "subject_action": "The presenter points to a short checklist",
        "environment": "A bright, tidy home office",
        "lighting": "soft daylight",
        "visual_type": "text_card",
        "on_screen_text": "A useful checklist",
        "transition_out": "cut",
    }
    values.update(overrides)
    return values


def make_plan(**overrides):
    values = {
        "workspace": "instagram",
        "platform": "reels",
        "audience": "US small business owners",
        "angle": "Three steps to simplify the first week",
        "goal": "Offer practical advice",
        "total_duration_sec": 15,
        "aspect_ratio": "9:16",
        "fps": 30,
        "tone": "clear and helpful",
        "hook": "Make the first week easier",
        "cta": "Save this checklist",
        "scenes": [
            make_scene("intro", 0, 5),
            make_scene("steps", 5, 10),
            make_scene("close", 10, 15),
        ],
        "caption": "A practical checklist for a smoother first week.",
        "hashtags": ["#smallbusiness", "#workflow"],
        "cover_text": "A smoother first week",
        "music_note": "Use light instrumental audio during editing.",
    }
    values.update(overrides)
    return values


def make_shot(**overrides):
    values = {
        "shot_id": "shot-1",
        "scene_id": "scene-1",
        "start": 0,
        "end": 4,
        "duration_sec": 4,
        "shot_size": "medium shot",
        "camera_motion": "slow push in",
        "subject": "A presenter",
        "subject_action": "The presenter points to a checklist",
        "environment": "A bright home office",
    }
    values.update(overrides)
    return Shot(**values)


def test_scene_plan_rejects_overlap():
    plan = make_plan(scenes=[make_scene("one", 0, 5), make_scene("two", 4, 9), make_scene("three", 9, 15)])
    with pytest.raises(ValidationError, match="overlap"):
        ScenePlan(**plan)


def test_scene_plan_rejects_duration_mismatch():
    with pytest.raises(ValidationError, match="sum to total_duration_sec"):
        ScenePlan(**make_plan(scenes=[make_scene("one", 0, 4), make_scene("two", 4, 8), make_scene("three", 8, 14)]))


def test_scene_plan_rejects_duplicate_ids_and_invalid_hashtags():
    scenes = [make_scene("same", 0, 5), make_scene("same", 5, 10), make_scene("last", 10, 15)]
    with pytest.raises(ValidationError, match="unique"):
        ScenePlan(**make_plan(scenes=scenes))
    with pytest.raises(ValidationError, match="start with #"):
        ScenePlan(**make_plan(hashtags=["smallbusiness"]))


def test_promptfoo_schema_uses_gemini_response_schema_keywords():
    schema_path = Path(__file__).resolve().parents[1] / "schemas" / "scene_plan.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    unsupported = {"$schema", "$defs", "$ref", "const", "pattern", "minLength", "maxLength", "exclusiveMinimum", "exclusiveMaximum", "additionalProperties"}

    def all_keys(value):
        if isinstance(value, dict):
            for key, child in value.items():
                yield key
                yield from all_keys(child)
        elif isinstance(value, list):
            for child in value:
                yield from all_keys(child)

    assert not (set(all_keys(schema)) & unsupported)
    assert "scenes" in schema["required"]


def test_veo_duration_must_be_allowed():
    profiles = load_video_models()
    shot = make_shot(duration_sec=10, end=10)
    findings = list(lint_shot(shot, profiles["veo-3.1"], 10, aspect_ratio="9:16"))
    assert any(item.code == "duration" and item.severity == "error" for item in findings)


def test_veo_dialogue_fits_eight_seconds():
    profiles = load_video_models()
    shot = make_shot(dialogue="word " * 40)
    findings = list(lint_shot(shot, profiles["veo-3.1"], 4, aspect_ratio="9:16"))
    assert any(item.code == "dialogue_length" and item.severity == "warning" for item in findings)


def test_runway_warns_that_negative_prompt_is_not_supported():
    profiles = load_video_models()
    shot = make_shot(negative=["no blur"])
    findings = list(lint_shot(shot, profiles["runway-gen-4"], 5, aspect_ratio="9:16"))
    assert any(item.code == "negative_removed" and item.severity == "warning" for item in findings)


def test_vertical_lint_requires_caption_band_when_disabled():
    plan = ScenePlan(**make_plan())
    result = PromptCompiler().compile(plan, "seedance-2", caption_band=False)
    assert any(item.code == "caption_band" and item.severity == "warning" for item in result.findings)


def test_vertical_lint_rejects_unsupported_aspect_ratio():
    plan = ScenePlan(**make_plan(aspect_ratio="16:9"))
    result = PromptCompiler().compile(plan, "seedance-2")
    assert not result.valid
    assert any(item.code == "aspect_ratio" and item.severity == "error" for item in result.findings)


def test_compiler_expands_long_scenes_and_preserves_timeline():
    plan = ScenePlan(**make_plan(
        total_duration_sec=30,
        scenes=[make_scene("one", 0, 10), make_scene("two", 10, 20), make_scene("three", 20, 30)],
    ))
    result = PromptCompiler().compile(plan, "kling-2.5-turbo")
    assert result.valid
    assert len(result.clips) == 6
    assert [(clip.shot.start, clip.shot.end) for clip in result.clips] == [
        (0, 5), (5, 10), (10, 15), (15, 20), (20, 25), (25, 30),
    ]
    assert all(clip.generation_seconds == 5 for clip in result.clips)


@pytest.mark.parametrize("model_id", ["veo-3.1", "sora-2", "kling-2.5-turbo", "runway-gen-4", "seedance-2"])
def test_each_configured_model_emits_a_prompt(model_id):
    plan = ScenePlan(**make_plan())
    result = PromptCompiler().compile(plan, model_id)
    assert result.clips
    assert all(clip.prompt for clip in result.clips)
    if model_id == "veo-3.1":
        assert isinstance(result.clips[0].prompt, dict)
    else:
        assert isinstance(result.clips[0].prompt, str)


def test_compiler_rejects_unknown_model():
    with pytest.raises(ValueError, match="configured video model"):
        PromptCompiler().compile(ScenePlan(**make_plan()), "unconfigured-model")

