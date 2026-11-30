"""Validate rendered Reels against the media contract in the master spec."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess


@dataclass(frozen=True)
class MediaFinding:
    code: str
    message: str


@dataclass(frozen=True)
class MediaReport:
    findings: tuple[MediaFinding, ...]
    duration: float | None
    integrated_lufs: float | None

    @property
    def valid(self) -> bool:
        return not self.findings


_ASS_TIME = re.compile(r"^(\d+):(\d{2}):(\d{2})[.](\d{2})$")
_BLACK_START = re.compile(r"black_start:([0-9.]+)")
_BLACK_END = re.compile(r"black_end:([0-9.]+)\s+black_duration:([0-9.]+)")
_EBUR128_I = re.compile(r"\bI:\s*(-?(?:\d+(?:\.\d+)?|inf))\s*LUFS", re.IGNORECASE)


def _run(args: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def _ass_seconds(value: str) -> float | None:
    match = _ASS_TIME.match(value.strip())
    if not match:
        return None
    hours, minutes, seconds, centiseconds = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds + centiseconds / 100


def read_ass_cues(path: str | Path) -> list[tuple[float, float]]:
    """Read ASS Dialogue cue intervals, ignoring malformed/non-event lines."""
    cues = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.startswith("Dialogue:"):
            continue
        fields = line[len("Dialogue:"):].split(",", 3)
        if len(fields) < 3:
            continue
        start, end = _ass_seconds(fields[1]), _ass_seconds(fields[2])
        if start is not None and end is not None and end > start:
            cues.append((start, end))
    return cues


def moov_precedes_mdat(path: str | Path) -> bool:
    """Check top-level ISO BMFF boxes and require moov before media data."""
    size = Path(path).stat().st_size
    offset = 0
    moov_offset = mdat_offset = None
    with Path(path).open("rb") as media:
        while offset + 8 <= size:
            media.seek(offset)
            header = media.read(8)
            box_size, box_type = int.from_bytes(header[:4], "big"), header[4:8]
            header_size = 8
            if box_size == 1:
                extended = media.read(8)
                if len(extended) != 8:
                    break
                box_size = int.from_bytes(extended, "big")
                header_size = 16
            elif box_size == 0:
                box_size = size - offset
            if box_size < header_size or offset + box_size > size:
                break
            if box_type == b"moov" and moov_offset is None:
                moov_offset = offset
            if box_type == b"mdat" and mdat_offset is None:
                mdat_offset = offset
            if moov_offset is not None and mdat_offset is not None:
                return moov_offset < mdat_offset
            offset += box_size
    return False


def _probe(path: Path, ffprobe: str) -> dict:
    result = _run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    if result.returncode:
        raise RuntimeError(f"ffprobe failed: {result.stderr.strip()[-1000:]}")
    return json.loads(result.stdout)


def _ffmpeg_log(path: Path, ffmpeg: str, filter_name: str) -> str:
    result = _run([ffmpeg, "-hide_banner", "-i", str(path), *filter_name.split(), "-f", "null", "-"])
    # FFmpeg writes filter summaries to stderr and may return nonzero at EOF
    # for null output; a decode failure is still reported as a finding below.
    return result.stderr


def _framerate(value: str) -> float | None:
    try:
        numerator, denominator = value.split("/", 1)
        return float(numerator) / float(denominator)
    except (ValueError, ZeroDivisionError):
        return None


def validate_reel(
    path: str | Path,
    *,
    ffprobe: str = "ffprobe",
    ffmpeg: str = "ffmpeg",
    captions: str | Path | None = None,
    voiced_segments: list[tuple[float, float]] | None = None,
) -> MediaReport:
    """Run media gates and return all findings rather than stopping at first failure."""
    path = Path(path)
    findings: list[MediaFinding] = []
    try:
        probe = _probe(path, ffprobe)
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        return MediaReport((MediaFinding("PROBE_FAILED", str(exc)),), None, None)

    streams = probe.get("streams", [])
    video = next((item for item in streams if item.get("codec_type") == "video"), {})
    audio = next((item for item in streams if item.get("codec_type") == "audio"), {})
    fmt = probe.get("format", {})
    try:
        duration = float(fmt["duration"])
    except (KeyError, TypeError, ValueError):
        duration = None
    checks = [
        (video.get("codec_name") == "h264", "VIDEO_CODEC", "Video must use H.264."),
        (video.get("profile") == "High", "VIDEO_PROFILE", "Video profile must be H.264 High."),
        ((video.get("width"), video.get("height")) == (1080, 1920), "VIDEO_SIZE", "Video must be 1080x1920."),
        (video.get("pix_fmt") == "yuv420p", "PIXEL_FORMAT", "Video pixel format must be yuv420p."),
        (_framerate(video.get("r_frame_rate", "")) == 30, "FRAME_RATE", "Video must be 30 fps."),
        (audio.get("codec_name") == "aac", "AUDIO_CODEC", "Audio must use AAC."),
        (str(audio.get("sample_rate")) == "48000", "SAMPLE_RATE", "Audio sample rate must be 48 kHz."),
        (duration is not None and 15 <= duration <= 90, "DURATION", "Reel duration must be 15–90 seconds."),
    ]
    findings.extend(MediaFinding(code, message) for passed, code, message in checks if not passed)

    loudness_log = _ffmpeg_log(path, ffmpeg, "-af ebur128=framelog=verbose")
    loudness_values = _EBUR128_I.findall(loudness_log)
    try:
        integrated_lufs = float(loudness_values[-1]) if loudness_values else None
    except ValueError:
        integrated_lufs = None
    if integrated_lufs is None or abs(integrated_lufs + 16) > 1.0:
        findings.append(MediaFinding("LOUDNESS", "Integrated loudness must be -16 LUFS ±1."))

    black_log = _ffmpeg_log(path, ffmpeg, "-vf blackdetect=d=0.5:pix_th=0.10 -an")
    if any(float(duration_text) > 0.5 for _, duration_text in _BLACK_END.findall(black_log)):
        findings.append(MediaFinding("BLACK_FRAME", "Video contains a black interval longer than 0.5 seconds."))
    # A start without an end means the black interval continues through EOF.
    starts, ends = _BLACK_START.findall(black_log), _BLACK_END.findall(black_log)
    if len(starts) > len(ends):
        findings.append(MediaFinding("BLACK_FRAME", "Video ends in a black interval lasting over 0.5 seconds."))

    if not moov_precedes_mdat(path):
        findings.append(MediaFinding("MOOV_ORDER", "MP4 moov atom must appear before mdat."))

    if captions is not None:
        cues = read_ass_cues(captions)
        if voiced_segments is None:
            findings.append(MediaFinding("VOICE_TIMING_MISSING", "Voice activity intervals are required to validate caption sync."))
        elif not cues or any(not any(max(start, voice_start) < min(end, voice_end)
                                     for voice_start, voice_end in voiced_segments)
                             for start, end in cues):
            findings.append(MediaFinding("CAPTION_SYNC", "Every caption cue must overlap a voiced segment."))

    return MediaReport(tuple(findings), duration, integrated_lufs)
