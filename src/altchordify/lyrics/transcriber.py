"""English lyric transcription using faster-whisper on isolated vocal stems."""

from __future__ import annotations

import logging
import re
import threading
from typing import Callable

import numpy as np
from faster_whisper import WhisperModel

from altchordify.audio.loader import CancelledError
from altchordify.models import AccuracyProfile, LyricLine, LyricWord
from altchordify.paths import get_models_dir

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], None]

_HALLUCINATION_PHRASES = frozenset(
    {
        "thank you for watching",
        "thanks for watching",
        "subscribe",
        "like and subscribe",
        "please subscribe",
        "thank you",
        "bye",
        "you",
    }
)
_TAG_PATTERN = re.compile(r"^[\[\(].*[\]\)]$")


def _cuda_cublas_available() -> bool:
    import ctypes
    import sys

    if sys.platform != "win32":
        return True
    for dll in ("cublas64_12.dll", "cublasLt64_12.dll"):
        try:
            ctypes.WinDLL(dll)
        except OSError:
            return False
    return True


def _load_whisper_model(model_name: str, force_cpu: bool = False) -> WhisperModel:
    download_root = str(get_models_dir() / "whisper")
    if not force_cpu and _cuda_cublas_available():
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count() > 0:
                return WhisperModel(
                    model_name,
                    device="cuda",
                    compute_type="float16",
                    download_root=download_root,
                )
        except Exception as exc:
            logger.info("CUDA Whisper unavailable (%s); using CPU int8.", exc)

    return WhisperModel(
        model_name,
        device="cpu",
        compute_type="int8",
        download_root=download_root,
    )


def _is_hallucination(text: str, no_speech_prob: float, avg_logprob: float) -> bool:
    cleaned = re.sub(r"[^\w\s\[\]()']", "", text.strip().lower())
    if not cleaned:
        return True
    if _TAG_PATTERN.match(text.strip()):
        return True
    if cleaned in _HALLUCINATION_PHRASES and no_speech_prob > 0.35:
        return True
    if no_speech_prob > 0.78 and avg_logprob < -1.2:
        return True
    return False


def _group_words_into_lines(words: list[LyricWord]) -> list[LyricLine]:
    if not words:
        return []

    lines: list[LyricLine] = []
    cur: list[LyricWord] = []

    def _flush() -> None:
        if not cur:
            return
        text = " ".join(w.text.strip() for w in cur if w.text.strip())
        # Collapse extra spaces before punctuation
        text = re.sub(r"\s+([,.;:!?])", r"\1", text).strip()
        if text:
            lines.append(LyricLine(start=cur[0].start, end=cur[-1].end, words=list(cur), text=text))
        cur.clear()

    for w in words:
        if not w.text.strip():
            continue
        if not cur:
            cur.append(w)
            continue

        prev = cur[-1]
        gap = max(0.0, w.start - prev.end)
        projected_len = sum(len(x.text) + 1 for x in cur) + len(w.text)
        prev_ends_sentence = prev.text.strip().endswith((".", "!", "?"))
        prev_ends_clause = prev.text.strip().endswith((",", ";", ":"))

        if (
            gap >= 0.85
            or (prev_ends_sentence and gap >= 0.40)
            or (prev_ends_clause and projected_len >= 42 and gap >= 0.30)
            or projected_len >= 62
        ):
            _flush()
        cur.append(w)

    _flush()
    return lines


def transcribe_english_lyrics(
    vocals_16k: np.ndarray,
    accuracy_profile: str = AccuracyProfile.BALANCED.value,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> list[LyricLine]:
    """Transcribe English singing/speech from 16 kHz mono vocal audio with word timestamps."""
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("Operation cancelled by user.")

    if len(vocals_16k) < 1600:
        return []

    rms = float(np.sqrt(np.mean(vocals_16k ** 2)))
    if rms < 1e-4:
        if progress_cb:
            progress_cb(100.0, "No vocals detected (instrumental track).")
        return []

    # Peak-normalize vocal track to -1 dBFS (~0.89)
    peak = float(np.max(np.abs(vocals_16k)))
    norm_vocals = (vocals_16k / max(peak, 1e-8) * 0.89).astype(np.float32, copy=False)
    total_duration = float(len(norm_vocals) / 16000.0)

    model_name = AccuracyProfile(accuracy_profile).whisper_model_name
    if progress_cb:
        progress_cb(5.0, f"Loading Whisper ({model_name}) English model...")

    def _run_transcribe(use_force_cpu: bool) -> list[LyricWord]:
        model = _load_whisper_model(model_name, force_cpu=use_force_cpu)
        if cancel_event is not None and cancel_event.is_set():
            raise CancelledError("Operation cancelled by user.")

        if progress_cb:
            progress_cb(15.0, "Transcribing English lyrics...")

        segments, _ = model.transcribe(
            norm_vocals,
            language="en",
            word_timestamps=True,
            beam_size=5,
            best_of=5,
            temperature=(0.0, 0.2, 0.4),
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters={
                "min_silence_duration_ms": 700,
                "speech_pad_ms": 400,
                "threshold": 0.30,
            },
        )

        collected: list[LyricWord] = []
        for seg in segments:
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError("Operation cancelled by user.")

            no_speech_prob = float(getattr(seg, "no_speech_prob", 0.0) or 0.0)
            avg_logprob = float(getattr(seg, "avg_logprob", 0.0) or 0.0)
            if _is_hallucination(seg.text or "", no_speech_prob, avg_logprob):
                continue

            seg_words = getattr(seg, "words", None) or []
            if seg_words:
                for w in seg_words:
                    token = (w.word or "").strip()
                    if not token:
                        continue
                    collected.append(
                        LyricWord(
                            start=float(w.start),
                            end=float(w.end),
                            text=token,
                        )
                    )
            else:
                tokens = (seg.text or "").strip().split()
                if tokens:
                    span = max(0.1, float(seg.end - seg.start))
                    dt = span / len(tokens)
                    for idx, tok in enumerate(tokens):
                        collected.append(
                            LyricWord(
                                start=float(seg.start) + idx * dt,
                                end=float(seg.start) + (idx + 1) * dt,
                                text=tok,
                            )
                        )

            if progress_cb and total_duration > 0:
                pct = min(96.0, 15.0 + 81.0 * (float(seg.end) / total_duration))
                progress_cb(pct, "Transcribing English lyrics...")
        return collected

    try:
        words = _run_transcribe(use_force_cpu=False)
    except RuntimeError as exc:
        if "cublas" in str(exc).lower() or "cuda" in str(exc).lower() or "cudnn" in str(exc).lower():
            logger.warning("CUDA Whisper runtime failed (%s); retrying on CPU int8.", exc)
            words = _run_transcribe(use_force_cpu=True)
        else:
            raise

    lines = _group_words_into_lines(words)
    if progress_cb:
        progress_cb(100.0, f"Detected {len(lines)} lyric line(s).")
    return lines
