"""Music DSP, key detection, chord recognition, and theory utilities."""

from .chord_detector import detect_key_and_chords
from .features import AcousticFeatures, extract_acoustic_features
from .key_detector import KeyCandidate, detect_key_candidates, refine_key_with_chords
from .theory import transpose_chord, transpose_key

__all__ = [
    "AcousticFeatures",
    "KeyCandidate",
    "detect_key_and_chords",
    "detect_key_candidates",
    "extract_acoustic_features",
    "refine_key_with_chords",
    "transpose_chord",
    "transpose_key",
]
