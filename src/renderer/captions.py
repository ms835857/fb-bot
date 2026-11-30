"""Write captions and a transcript from faster-whisper word timestamps."""

from dataclasses import dataclass
from html import escape
from math import ceil, floor, isfinite
from pathlib import Path


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class CaptionFiles:
    ass: Path
    srt: Path
    transcript: Path


ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Inter,62,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,5,0,2,88,88,420,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _timestamp(ticks, *, ass):
    seconds, fraction = divmod(ticks, 100 if ass else 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if ass:
        return f"{hours}:{minutes:02}:{seconds:02}.{fraction:02}"
    return f"{hours:02}:{minutes:02}:{seconds:02},{fraction:03}"


def write_captions(words, directory):
    words = [Word(" ".join(word.text.split()), word.start, word.end)
             for word in words if word.text.strip()]
    if not words:
        raise ValueError("Transcription yielded no timed words.")
    previous = 0.0
    for word in words:
        if not (isfinite(word.start) and isfinite(word.end) and previous <= word.start < word.end):
            raise ValueError("Word timestamps must be ordered and have positive duration.")
        previous = word.start

    ass_lines, srt_blocks = [], []
    index = 0
    while index < len(words):
        remaining = len(words) - index
        count = 3 if remaining == 5 else min(4, remaining)
        group = words[index:index + count]
        index += count
        start = group[0].start
        end = max(word.end for word in group)
        if index < len(words):
            end = min(end, words[index].start)
        ass_start, ass_end = ceil(start * 100), floor(end * 100)
        if ass_end <= ass_start:
            raise ValueError("A caption cue is too short for ASS timing.")
        text = " ".join(word.text for word in group)
        # Keep transcript punctuation literal so it cannot become an ASS override.
        ass_text = text.translate(str.maketrans({"{": "｛", "}": "｝", chr(92): "＼"}))
        ass_lines.append(
            f"Dialogue: 0,{_timestamp(ass_start, ass=True)},{_timestamp(ass_end, ass=True)},"
            f"Default,,0,0,0,,{ass_text}"
        )
        srt_start = _timestamp(ceil(start * 1000), ass=False)
        srt_end = _timestamp(floor(end * 1000), ass=False)
        srt_blocks.append(f"{len(ass_lines)}\n{srt_start} --> {srt_end}\n{escape(text, quote=False)}")

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    files = CaptionFiles(directory / "captions.ass", directory / "captions.srt",
                         directory / "transcript.txt")
    files.ass.write_text(ASS_HEADER + "\n".join(ass_lines) + "\n", encoding="utf-8")
    files.srt.write_text("\n\n".join(srt_blocks) + "\n", encoding="utf-8")
    files.transcript.write_text(" ".join(word.text for word in words) + "\n", encoding="utf-8")
    return files


class Captioner:
    def __init__(self, model="base.en"):
        self.model_name = model
        self.model = None

    def render(self, voiceover, directory):
        from faster_whisper import WhisperModel

        if self.model is None:
            self.model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
        segments, _ = self.model.transcribe(str(voiceover), word_timestamps=True)
        return write_captions(
            (Word(word.word, word.start, word.end) for segment in segments
             for word in segment.words or () if word.end > word.start),
            directory,
        )
