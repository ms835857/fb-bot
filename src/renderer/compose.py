"""Assemble timed visuals, narration, music, and ASS captions with FFmpeg."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .stock import Visual


FPS = 30
PORTRAIT = (
    "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
    "crop=1080:1920,setsar=1"
)
NORMALIZE = "loudnorm=I=-16:TP=-1.5:LRA=7,aresample=48000"


@dataclass(frozen=True)
class RenderScene:
    visual: Visual
    seconds: float


def compose(scenes, voiceover, captions, destination, *, music=None, ffmpeg="ffmpeg"):
    """Write a vertical MP4. The ordered scenes define the output duration."""
    scenes = list(scenes)
    voiceover = Path(voiceover).resolve(strict=True)
    arguments = ["-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                 "-filter_complex_threads", "2", "-i", str(voiceover)]
    filters, labels = [], []
    elapsed = 0.0
    frames = 0
    for index, scene in enumerate(scenes, 1):
        if not isfinite(scene.seconds) or not 0 < scene.seconds <= 90:
            raise ValueError("Each scene needs a positive duration of at most 90 seconds.")
        elapsed += scene.seconds
        boundary = round(elapsed * FPS)
        count = boundary - frames
        if count < 1:
            raise ValueError("Each scene must occupy at least one video frame.")
        frames = boundary
        path = scene.visual.path.resolve(strict=True)
        arguments += ["-i", str(path)]
        if scene.visual.kind == "text_card":
            motion = (
                "zoompan=z='min(1+on*0.0008,1.10)'"
                ":x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2'"
                f":d={count}:s=1080x1920:fps={FPS}"
            )
        elif scene.visual.kind == "stock":
            motion = f"fps={FPS},tpad=stop_mode=clone:stop={count}"
        else:
            raise ValueError(f"Unsupported visual type: {scene.visual.kind}")
        label = f"[scene{index}]"
        labels.append(label)
        filters.append(
            f"[{index}:v]{PORTRAIT},{motion},trim=end_frame={count},"
            f"setpts=PTS-STARTPTS,setsar=1,format=yuv420p{label}"
        )

    if not 15 * FPS <= frames <= 90 * FPS:
        raise ValueError("A Reel must be 15 to 90 seconds.")
    duration = f"{frames / FPS:.9f}"
    filters.append(f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0,ass=captions.ass[video]")

    # Pad narration to the scene timeline. The optional bed stays at low gain.
    narration = f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,apad,atrim=duration={duration}"
    if music is None:
        filters.append(f"{narration},{NORMALIZE}[audio]")
    else:
        arguments += ["-stream_loop", "-1", "-i", str(Path(music).resolve(strict=True))]
        filters.extend([
            f"{narration}[voice]",
            f"[{len(scenes) + 1}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume=0.10,atrim=duration={duration}[bed]",
            f"[voice][bed]amix=inputs=2:duration=first:normalize=0,{NORMALIZE}[audio]",
        ])

    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as staging:
        # A fixed basename keeps user paths out of FFmpeg's filter syntax.
        work = Path(staging)
        shutil.copyfile(captions, work / "captions.ass")
        output = work / "reel.mp4"
        result = subprocess.run(
            [ffmpeg, *arguments, "-filter_complex", ";".join(filters), "-map", "[video]",
             "-map", "[audio]", "-c:v", "libx264", "-preset", "fast", "-threads:v", "4",
             "-profile:v", "high", "-level:v", "4.1", "-pix_fmt", "yuv420p",
             "-r", str(FPS), "-g", "60", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
             "-t", duration, "-movflags", "+faststart", str(output)],
            cwd=work, capture_output=True, text=True, timeout=600,
        )
        if result.returncode:
            raise RuntimeError(f"FFmpeg composition failed: {result.stderr.strip()[-2000:]}")
        output.replace(destination)
    return destination
