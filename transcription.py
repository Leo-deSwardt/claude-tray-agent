"""Local, offline speech-to-text via faster-whisper. The model loads
lazily on first use (and downloads once, ~145MB from Hugging Face) so
app startup stays fast when voice input is never used. No UI code lives
here -- this module only knows how to turn PCM audio into text.
"""
import base64

import numpy as np

MODEL_SIZE = "base"

_model = None


def _get_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")
    return _model


def _resample(samples: np.ndarray, orig_sr: int, target_sr: int = 16000) -> np.ndarray:
    if orig_sr == target_sr or len(samples) == 0:
        return samples
    duration = len(samples) / orig_sr
    target_len = max(1, int(duration * target_sr))
    orig_x = np.linspace(0, duration, len(samples), endpoint=False)
    target_x = np.linspace(0, duration, target_len, endpoint=False)
    return np.interp(target_x, orig_x, samples).astype(np.float32)


def transcribe_base64_pcm16(base64_pcm: str, sample_rate: int) -> str:
    """base64_pcm: base64-encoded little-endian 16-bit mono PCM samples."""
    raw = base64.b64decode(base64_pcm)
    pcm16 = np.frombuffer(raw, dtype=np.int16)
    samples = pcm16.astype(np.float32) / 32768.0
    samples = _resample(samples, sample_rate)

    model = _get_model()
    segments, _ = model.transcribe(samples, language="en", vad_filter=True)
    return "".join(segment.text for segment in segments).strip()
