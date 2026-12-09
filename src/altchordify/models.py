"""Core data models for AltChordify."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class LanguageMode(str, Enum):
    ENGLISH = "english"
    OTHER = "other"


class AccuracyProfile(str, Enum):
    FAST = "fast"
    BALANCED = "balanced"
    MAXIMUM = "maximum"

    @property
    def whisper_model_name(self) -> str:
        mapping = {
            AccuracyProfile.FAST: "small.en",
            AccuracyProfile.BALANCED: "medium.en",
            AccuracyProfile.MAXIMUM: "large-v3-turbo",
        }
        return mapping[self]


@dataclass(slots=True)
class AnalysisConfig:
    source: str
    is_youtube: bool
    language: str = LanguageMode.ENGLISH.value
    accuracy_profile: str = AccuracyProfile.BALANCED.value
    use_vocal_separation: bool = True

    @property
    def language_mode(self) -> LanguageMode:
        return LanguageMode(self.language)

    @property
    def whisper_model_name(self) -> str:
        return AccuracyProfile(self.accuracy_profile).whisper_model_name


@dataclass(slots=True)
class ChordSegment:
    start: float
    end: float
    label: str
    confidence: float = 1.0


@dataclass(slots=True)
class LyricWord:
    start: float
    end: float
    text: str


@dataclass(slots=True)
class LyricLine:
    start: float
    end: float
    words: list[LyricWord] = field(default_factory=list)
    text: str = ""


@dataclass(slots=True)
class ProgressUpdate:
    stage_index: int
    stage_name: str
    overall_percent: float
    stage_percent: float
    message: str


@dataclass(slots=True)
class AnalysisResult:
    title: str
    source: str
    language: str
    key: str
    tempo_bpm: float
    duration: float
    chords: list[ChordSegment]
    lyric_lines: list[LyricLine]
    unique_chords: list[str]
    formatted_text: str
    separation_used: str
