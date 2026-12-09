"""Tests for exact [Chords]\\n[Lyrics] formatting, alignment, and Other-language mode."""

from __future__ import annotations

from altchordify.formatter.chord_sheet import format_chord_sheet, format_transposed_result
from altchordify.models import AnalysisResult, ChordSegment, LanguageMode, LyricLine, LyricWord


def test_english_exact_chord_above_lyric_format() -> None:
    chords = [
        ChordSegment(0.0, 2.0, "G"),
        ChordSegment(2.0, 4.0, "C"),
        ChordSegment(4.0, 6.0, "G"),
    ]
    lines = [
        LyricLine(
            start=0.0,
            end=5.8,
            words=[
                LyricWord(0.0, 0.8, "Amazing"),
                LyricWord(0.8, 1.8, "grace"),
                LyricWord(2.0, 2.7, "how"),
                LyricWord(2.7, 3.6, "sweet"),
                LyricWord(3.6, 4.0, "the"),
                LyricWord(4.0, 5.8, "sound"),
            ],
            text="Amazing grace how sweet the sound",
        )
    ]
    sheet = format_chord_sheet(
        title="Amazing Grace",
        key="G Major",
        tempo_bpm=92.0,
        language=LanguageMode.ENGLISH.value,
        chords=chords,
        lyric_lines=lines,
    )
    assert "Key: G Major" in sheet
    assert "Chords Used: G, C" in sheet
    assert "G             C             G\nAmazing grace how sweet the sound" in sheet


def test_english_intro_and_outro_sections() -> None:
    chords = [
        ChordSegment(0.0, 3.0, "G"),
        ChordSegment(3.0, 6.0, "C"),
        ChordSegment(6.0, 9.0, "G"),
    ]
    lines = [
        LyricLine(
            start=2.5,
            end=5.5,
            words=[LyricWord(2.5, 4.0, "Hello"), LyricWord(4.0, 5.5, "world")],
            text="Hello world",
        )
    ]
    sheet = format_chord_sheet(
        title="Test Song",
        key="G Major",
        tempo_bpm=100.0,
        language=LanguageMode.ENGLISH.value,
        chords=chords,
        lyric_lines=lines,
    )
    assert "[Intro]" in sheet
    assert "[Outro]" in sheet


def test_other_language_chords_and_key_only() -> None:
    chords = [
        ChordSegment(0.0, 2.0, "Em"),
        ChordSegment(2.0, 4.0, "C"),
        ChordSegment(4.0, 6.0, "G"),
        ChordSegment(6.0, 8.0, "D"),
    ]
    sheet = format_chord_sheet(
        title="Non-English Song",
        key="E Minor",
        tempo_bpm=110.0,
        language=LanguageMode.OTHER.value,
        chords=chords,
        lyric_lines=[],
    )
    assert "Key: E Minor" in sheet
    assert "Language: Other (Chords & Key Only)" in sheet
    assert "[00:00]  Em       C        G        D" in sheet


def test_transposed_result_updates_key_and_chords() -> None:
    res = AnalysisResult(
        title="Demo",
        source="demo.wav",
        language=LanguageMode.ENGLISH.value,
        key="G Major",
        tempo_bpm=100.0,
        duration=4.0,
        chords=[ChordSegment(0.0, 2.0, "G"), ChordSegment(2.0, 4.0, "C")],
        lyric_lines=[
            LyricLine(
                start=0.0,
                end=3.8,
                words=[LyricWord(0.0, 1.8, "Amazing"), LyricWord(2.0, 3.8, "grace")],
                text="Amazing grace",
            )
        ],
        unique_chords=["G", "C"],
        formatted_text="",
        separation_used="dsp-fallback",
    )
    new_key, new_unique, new_text = format_transposed_result(res, 2)
    assert new_key == "A Major"
    assert new_unique == ["A", "D"]
    assert "A       D\nAmazing grace" in new_text
