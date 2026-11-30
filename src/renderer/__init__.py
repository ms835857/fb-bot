"""Local media inputs for Reel composition.

Install Kokoro and its system prerequisites for CPU narration. For Piper,
install piper-tts and pass the local ONNX voice path, with its JSON config
beside it. Text cards require Pillow 10.1 or newer. Pass a Pexels API key
to Stock to enable downloads. Cached clips and cards work offline.

Captioner requires faster-whisper and a local model or a model download
on first use. compose requires FFmpeg with libass, libx264, and AAC.
"""
