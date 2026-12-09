"""End-to-end AltChordify analysis pipeline with monotonic progress tracking."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from altchordify.audio.loader import CancelledError, decode_audio_file, load_youtube_audio
from altchordify.audio.separator import separate_stems
from altchordify.formatter.chord_sheet import collect_unique_chords, format_chord_sheet
from altchordify.lyrics.transcriber import transcribe_english_lyrics
from altchordify.models import AnalysisConfig, AnalysisResult, LanguageMode, ProgressUpdate
from altchordify.music.chord_detector import detect_key_and_chords
from altchordify.music.features import extract_acoustic_features

ProgressListener = Callable[[ProgressUpdate], None]


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("Operation cancelled by user.")


def run_analysis(
    config: AnalysisConfig,
    progress_cb: ProgressListener | None = None,
    cancel_event: threading.Event | None = None,
) -> AnalysisResult:
    """Execute the full AltChordify pipeline for YouTube links or local music files."""
    is_english = config.language == LanguageMode.ENGLISH.value

    if is_english:
        # (stage_index, stage_name, start_pct, end_pct)
        weights = [
            (0, "Audio", 0.0, 15.0),
            (1, "Separation", 15.0, 40.0),
            (2, "Key & Tempo", 40.0, 50.0),
            (3, "Chords", 50.0, 65.0),
            (4, "English Lyrics", 65.0, 95.0),
            (5, "Format", 95.0, 100.0),
        ]
    else:
        weights = [
            (0, "Audio", 0.0, 20.0),
            (1, "Separation", 20.0, 55.0),
            (2, "Key & Tempo", 55.0, 70.0),
            (3, "Chords", 70.0, 95.0),
            (4, "Format", 95.0, 100.0),
        ]

    last_overall = 0.0

    def _emit(stage_pos: int, stage_pct: float, message: str) -> None:
        nonlocal last_overall
        if not progress_cb:
            return
        idx, name, s0, s1 = weights[stage_pos]
        clamped = max(0.0, min(100.0, stage_pct))
        overall = max(last_overall, s0 + (s1 - s0) * (clamped / 100.0))
        last_overall = overall
        progress_cb(
            ProgressUpdate(
                stage_index=idx,
                stage_name=name,
                overall_percent=overall,
                stage_percent=clamped,
                message=message,
            )
        )

    # Stage 1: Load / Download Audio
    _check_cancel(cancel_event)
    _emit(0, 0.0, "Preparing audio input...")
    if config.is_youtube:
        loaded = load_youtube_audio(
            config.source,
            progress_cb=lambda p, m: _emit(0, p, m),
            cancel_event=cancel_event,
        )
    else:
        loaded = decode_audio_file(
            Path(config.source),
            progress_cb=lambda p, m: _emit(0, p, m),
            cancel_event=cancel_event,
        )

    # Stage 2: Vocal & Accompaniment Stem Separation
    _check_cancel(cancel_event)
    _emit(1, 0.0, "Separating vocals & harmonic accompaniment...")
    stems = separate_stems(
        loaded,
        use_vocal_separation=config.use_vocal_separation,
        progress_cb=lambda p, m: _emit(1, p, m),
        cancel_event=cancel_event,
    )

    # Stage 3: Acoustic Feature Extraction (HPSS, Tuning, Chroma, Tempo, Beats)
    _check_cancel(cancel_event)
    _emit(2, 10.0, "Extracting harmonic chroma, tuning & tempo...")
    features = extract_acoustic_features(
        harmonic_22k=stems.harmonic_22k,
        raw_mono_22k=loaded.mono_22k,
        sr=22050,
    )
    _emit(2, 100.0, f"Tempo detected: {round(features.tempo_bpm)} BPM")

    # Stage 4: Key & Chord Detection
    _check_cancel(cancel_event)
    _emit(3, 15.0, "Detecting musical key & chord progression...")
    key_name, chords = detect_key_and_chords(features)
    _emit(3, 100.0, f"Detected key: {key_name}")

    # Stage 5 (English only): Whisper Vocal Transcription
    lyric_lines = []
    if is_english:
        _check_cancel(cancel_event)
        _emit(4, 0.0, "Transcribing English lyrics...")
        lyric_lines = transcribe_english_lyrics(
            vocals_16k=stems.vocals_16k,
            accuracy_profile=config.accuracy_profile,
            progress_cb=lambda p, m: _emit(4, p, m),
            cancel_event=cancel_event,
        )

    # Final Stage: Alignment & Formatting
    fmt_stage = 5 if is_english else 4
    _check_cancel(cancel_event)
    _emit(fmt_stage, 30.0, "Formatting chord sheet...")
    unique_chords = collect_unique_chords(chords)
    formatted_text = format_chord_sheet(
        title=loaded.title,
        key=key_name,
        tempo_bpm=features.tempo_bpm,
        language=config.language,
        chords=chords,
        lyric_lines=lyric_lines,
    )
    _emit(fmt_stage, 100.0, "Complete!")

    return AnalysisResult(
        title=loaded.title,
        source=config.source,
        language=config.language,
        key=key_name,
        tempo_bpm=features.tempo_bpm,
        duration=loaded.duration,
        chords=chords,
        lyric_lines=lyric_lines,
        unique_chords=unique_chords,
        formatted_text=formatted_text,
        separation_used=stems.method,
    )
