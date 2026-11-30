"""Generate local narration as a mono PCM WAV."""

from pathlib import Path
from tempfile import TemporaryDirectory
import wave


class Voiceover:
    def __init__(self, *, voice="af_heart", piper_model=None):
        self.voice = voice
        self.piper_model = Path(piper_model).resolve() if piper_model else None
        self.pipeline = None

    def render(self, text, destination, *, engine="auto", speed=1.0):
        if not text.strip() or not 0.5 <= speed <= 2:
            raise ValueError("Provide narration and a speed between 0.5 and 2.")
        engines = {"auto": ("kokoro", "piper") if self.piper_model else ("kokoro",),
                   "kokoro": ("kokoro",), "piper": ("piper",)}
        if engine not in engines:
            raise ValueError("Choose auto, kokoro, or piper.")
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        errors = []
        with TemporaryDirectory(dir=destination.parent) as staging:
            for name in engines[engine]:
                output = Path(staging) / f"{name}.wav"
                try:
                    if name == "kokoro":
                        self._kokoro(text, output, speed)
                    else:
                        self._piper(text, output, speed)
                    with wave.open(str(output), "rb") as audio:
                        if not audio.getnframes() or audio.getnchannels() != 1 or audio.getsampwidth() != 2:
                            raise ValueError("Expected nonempty mono PCM16 audio.")
                except Exception as exc:
                    errors.append(f"{name}: {exc}")
                    continue
                output.replace(destination)
                return destination
        raise RuntimeError("Voiceover failed: " + " / ".join(errors))

    def _kokoro(self, text, output, speed):
        import numpy as np
        from kokoro import KPipeline

        if self.pipeline is None:
            self.pipeline = KPipeline(lang_code=self.voice[0], device="cpu")
        with wave.open(str(output), "wb") as audio:
            audio.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            for _, _, samples in self.pipeline(text, voice=self.voice, speed=speed):
                pcm = (np.clip(np.asarray(samples), -1, 1) * 32767).astype("<i2")
                audio.writeframes(pcm.tobytes())

    def _piper(self, text, output, speed):
        from piper import PiperVoice, SynthesisConfig

        if self.piper_model is None or not self.piper_model.is_file():
            raise ValueError("Configure a local Piper ONNX voice and its JSON settings.")
        voice = PiperVoice.load(str(self.piper_model))
        with wave.open(str(output), "wb") as audio:
            voice.synthesize_wav(text, audio, syn_config=SynthesisConfig(length_scale=1 / speed))
