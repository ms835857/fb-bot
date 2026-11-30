from __future__ import annotations

import argparse
import sys
from typing import Any, Callable

import yaml

from .browser import get_browser_context, human_pause
from .steps import (
    auth_check,
    bio_and_intro,
    cleanup_friends,
    cleanup_groups,
    cleanup_posts,
    dry_run,
    media_upload,
    privacy_audit,
    profile_setup,
    work_and_about,
)
from .utils import resolve_path
from .utils.logger import console, get_logger, warn

logger = get_logger(__name__)

STEPS: dict[str, Callable[[Any, dict[str, Any]], bool]] = {
    "auth": auth_check.run,
    "bio": bio_and_intro.run,
    "media": media_upload.run,
    "work": work_and_about.run,
    "privacy": privacy_audit.run,
}

ORDER = ("auth", "bio", "media", "work", "privacy")


def load_config(path: str) -> dict[str, Any]:
    config_path = resolve_path(path)
    with config_path.open(encoding="utf-8") as handle:
        config = yaml.safe_load(handle)

    if not isinstance(config, dict):
        raise ValueError(f"Invalid config file: {config_path}")

    for section in ("browser", "delays", "profile"):
        if section not in config:
            raise ValueError(f"Missing config section: {section}")

    profile = config["profile"]
    limit = int(profile.get("bio_max_length", 101))
    bio = str(profile.get("bio", "")).strip()
    if len(bio) > limit:
        raise ValueError(
            f"profile.bio is {len(bio)} characters; Facebook allows {limit}. "
            "Shorten it in config.yaml before running."
        )
    if not bio:
        raise ValueError("profile.bio must not be empty")

    for key in ("company", "position", "city", "description"):
        if key not in profile.get("work", {}):
            raise ValueError(f"Missing profile.work.{key} in config.yaml")

    console.print(f"[green]Config validated ({config_path}); bio length {len(bio)}/{limit}.[/green]")
    return config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.main",
        description="Human-in-the-loop Facebook freight-dispatch profile setup workflow.",
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--step",
        choices=tuple(dict.fromkeys((*ORDER, *profile_setup.STEP_ORDER, "all"))),
        help="Workflow step. With --setup-profile: photo, cover, bio, intro, privacy, all.",
    )
    actions.add_argument(
        "--clean-posts",
        action="store_true",
        help="Archive or hide posts from the profile via Activity Log (hard cap 25/run).",
    )
    actions.add_argument(
        "--clean-groups",
        action="store_true",
        help="Leave non-whitelisted groups (hard cap 15/run).",
    )
    actions.add_argument(
        "--clean-friends",
        action="store_true",
        help="Unfriend non-whitelisted profiles (hard cap 15/run).",
    )
    parser.add_argument(
        "--setup-profile",
        action="store_true",
        help="Use the understated profile from config/profile.json (requires --step).",
    )
    parser.add_argument(
        "--profile-config",
        default="./config/profile.json",
        help="Path to profile.json (default: ./config/profile.json).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Items per cleanup run; clamped to each task's hard cap (default: 5).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read-only DOM inspection: log selectors and save screenshots; never click or upload.",
    )
    parser.add_argument(
        "--config",
        default="./config.yaml",
        help="Path to config.yaml (default: ./config.yaml).",
    )
    return parser


def run_step(name: str, page: Any, config: dict[str, Any]) -> bool:
    logger.info("Starting step: %s", name)
    result = STEPS[name](page, config)
    if result:
        logger.info("Finished step: %s", name)
    else:
        warn(f"Step '{name}' did not complete cleanly.")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cleanup_tasks = [
        name
        for name, flag in (
            ("posts", args.clean_posts),
            ("groups", args.clean_groups),
            ("friends", args.clean_friends),
        )
        if flag
    ]
    if not args.dry_run and not args.step and not cleanup_tasks and not args.setup_profile:
        parser.error("provide --step, --setup-profile, a --clean-* flag, or --dry-run")
    if args.setup_profile and cleanup_tasks:
        parser.error("--setup-profile cannot be combined with --clean-* flags")
    if args.setup_profile and not args.step:
        parser.error("--setup-profile requires --step (photo, cover, bio, intro, privacy, all)")
    if args.step and args.step != "all":
        valid_steps = profile_setup.STEP_ORDER if args.setup_profile else ORDER
        if args.step not in valid_steps:
            parser.error(f"--step {args.step} is unavailable in this mode. Choose from: {', '.join(valid_steps)}, all")
    if args.dry_run and args.step and not cleanup_tasks and not args.setup_profile:
        warn("--dry-run takes precedence; no workflow step will be executed.")
    config = load_config(args.config)
    if args.setup_profile:
        config["natural_profile"] = profile_setup.load_profile_config(args.profile_config)

    playwright, context = get_browser_context(config)
    page = context.pages[0] if context.pages else context.new_page()
    cooldown = float(config["delays"].get("between_steps_sec", 10.0))

    try:
        if cleanup_tasks:
            runners = {
                "posts": cleanup_posts.run,
                "groups": cleanup_groups.run,
                "friends": cleanup_friends.run,
            }
            return 0 if runners[cleanup_tasks[0]](page, config, args.limit, args.dry_run) else 1
        if args.setup_profile:
            if args.step == "all":
                for index, name in enumerate(profile_setup.STEP_ORDER):
                    if index:
                        human_pause(cooldown, cooldown)
                    if not profile_setup.run(page, config, name, args.dry_run):
                        warn(f"Stopping 'all' early at profile step '{name}'.")
                        return 1
                return 0
            return 0 if profile_setup.run(page, config, args.step, args.dry_run) else 1
        if args.dry_run:
            return 0 if dry_run.run(page, config) else 1
        if args.step == "all":
            for index, name in enumerate(ORDER):
                if index:
                    human_pause(cooldown, cooldown)
                if not run_step(name, page, config):
                    warn("Stopping 'all' early because a step did not complete.")
                    return 1
        else:
            return 0 if run_step(args.step, page, config) else 1
    finally:
        context.close()
        playwright.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
