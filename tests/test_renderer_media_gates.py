import json
from pathlib import Path
import subprocess

from src.renderer import media_gates


ROOT = Path(__file__).parent
GOLDEN = ROOT / "golden"


def _mp4(path, *, moov_first=True):
    def box(kind, payload=b""):
        return (8 + len(payload)).to_bytes(4, "big") + kind + payload

    ftyp = box(b"ftyp", b"isom")
    moov = box(b"moov", b"metadata")
    mdat = box(b"mdat", b"media payload")
    path.write_bytes(ftyp + (moov + mdat if moov_first else mdat + moov))
    return path


def _run_for_golden(monkeypatch, *, black_log=""):
    probe = (GOLDEN / "reel_probe.json").read_text(encoding="utf-8")
    loudness = (GOLDEN / "reel_ebur128.log").read_text(encoding="utf-8")

    def fake_run(args, **kwargs):
        output = probe if args[0] == "ffprobe" else (loudness if "-af" in args else black_log)
        return subprocess.CompletedProcess(args, 0, output if args[0] == "ffprobe" else "", output)

    monkeypatch.setattr(media_gates, "_run", fake_run)


def test_golden_reel_passes_media_gates(tmp_path, monkeypatch):
    _run_for_golden(monkeypatch)
    media = _mp4(tmp_path / "reel.mp4")
    ass = tmp_path / "captions.ass"
    ass.write_text("[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Hello\n", encoding="utf-8")

    report = media_gates.validate_reel(
        media, captions=ass, voiced_segments=[(0.9, 1.5), (1.7, 2.2)]
    )

    assert report.valid
    assert report.duration == 38
    assert report.integrated_lufs == -16


def test_rejects_video_contract_mismatch(tmp_path, monkeypatch):
    probe = json.loads((GOLDEN / "reel_probe.json").read_text(encoding="utf-8"))
    probe["streams"][0]["width"] = 720
    probe["format"]["duration"] = "12"

    def fake_run(args, **kwargs):
        output = json.dumps(probe) if args[0] == "ffprobe" else "I: -16.0 LUFS"
        return subprocess.CompletedProcess(args, 0, output if args[0] == "ffprobe" else "", output)

    monkeypatch.setattr(media_gates, "_run", fake_run)
    report = media_gates.validate_reel(_mp4(tmp_path / "reel.mp4"))

    codes = {finding.code for finding in report.findings}
    assert {"VIDEO_SIZE", "DURATION"} <= codes


def test_rejects_long_black_interval_and_moov_after_mdat(tmp_path, monkeypatch):
    _run_for_golden(monkeypatch, black_log="black_start:2.0 black_end:2.8 black_duration:0.8\n")
    report = media_gates.validate_reel(_mp4(tmp_path / "reel.mp4", moov_first=False))

    codes = {finding.code for finding in report.findings}
    assert {"BLACK_FRAME", "MOOV_ORDER"} <= codes


def test_rejects_caption_that_does_not_overlap_voice(tmp_path, monkeypatch):
    _run_for_golden(monkeypatch)
    ass = tmp_path / "captions.ass"
    ass.write_text("Dialogue: 0,0:00:04.00,0:00:05.00,Default,,0,0,0,,Hello\n", encoding="utf-8")

    report = media_gates.validate_reel(
        _mp4(tmp_path / "reel.mp4"), captions=ass, voiced_segments=[(1, 2)]
    )

    assert "CAPTION_SYNC" in {finding.code for finding in report.findings}


def test_caption_parser_reads_generated_ass_cues(tmp_path):
    ass = tmp_path / "captions.ass"
    ass.write_text("Comment: ignore\nDialogue: 0,0:00:01.20,0:00:02.50,Default,,0,0,0,,Test\n", encoding="utf-8")

    assert media_gates.read_ass_cues(ass) == [(1.2, 2.5)]
