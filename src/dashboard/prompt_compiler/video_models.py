"""Load model capabilities from editable YAML configuration."""

from pathlib import Path
from typing import Any

import yaml


def load_video_models(path: Path | None = None) -> dict[str, dict[str, Any]]:
    config_path = path or Path(__file__).resolve().parents[3] / "config" / "video_models.yaml"
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise ValueError("Video model configuration must be a non-empty mapping.")
    for model_id, profile in data.items():
        if not isinstance(model_id, str) or not isinstance(profile, dict):
            raise ValueError("Each video model must have a name and a configuration.")
        durations = profile.get("allowed_durations")
        maximum = profile.get("max_clip_sec")
        if type(maximum) is not int or not isinstance(durations, list) or not durations or any(
            type(duration) is not int or duration < 1 or duration > maximum
            for duration in durations
        ):
            raise ValueError(f"{model_id} has invalid allowed clip durations.")
        if not isinstance(profile.get("prompt_format"), str) or any(type(profile.get(key)) is not bool for key in ("native_audio", "negative_prompt")):
            raise ValueError(f"{model_id} is missing required capability settings.")
    return data
