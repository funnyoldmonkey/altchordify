"""Comprehensive music theory, key detection, chord detection, and transposition accuracy tests."""

from __future__ import annotations

from altchordify.music.chord_detector import detect_key_and_chords
from altchordify.music.features import extract_acoustic_features
from altchordify.music.theory import transpose_chord, transpose_key
from tests.conftest import synthesize_chord_progression


def _chord_labels(progression, **kwargs) -> tuple[str, list[str], float]:
    audio = synthesize_chord_progression(progression, sr=22050, **kwargs)
    features = extract_acoustic_features(audio, raw_mono_22k=audio, sr=22050)
    key_name, chords = detect_key_and_chords(features)
    labels = [c.label for c in chords if c.label != "N"]
    return key_name, labels, features.tuning_semitones


def test_g_major_amazing_grace() -> None:
    prog = [("G", 2.0), ("C", 2.0), ("G", 2.0), ("D", 2.0), ("G", 2.0)]
    key_name, labels, _ = _chord_labels(prog)
    assert key_name == "G Major"
    assert labels == ["G", "C", "G", "D", "G"]


def test_e_minor_relative_minor_disambiguation() -> None:
    prog = [("Em", 2.0), ("C", 2.0), ("G", 2.0), ("D", 2.0), ("Em", 2.0)]
    key_name, labels, _ = _chord_labels(prog)
    assert key_name == "E Minor"
    assert labels == ["Em", "C", "G", "D", "Em"]


def test_f_major_uses_flat_spelling() -> None:
    prog = [("F", 2.0), ("Bb", 2.0), ("C", 2.0), ("Dm", 2.0), ("Bb", 2.0), ("C", 2.0), ("F", 2.0)]
    key_name, labels, _ = _chord_labels(prog)
    assert key_name == "F Major"
    assert labels == ["F", "Bb", "C", "Dm", "Bb", "C", "F"]
    assert "A#" not in labels


def test_bb_major_flat_spelling() -> None:
    prog = [("Bb", 2.0), ("Eb", 2.0), ("F", 2.0), ("Gm", 2.0), ("Eb", 2.0), ("F", 2.0), ("Bb", 2.0)]
    key_name, labels, _ = _chord_labels(prog)
    assert key_name == "Bb Major"
    assert labels == ["Bb", "Eb", "F", "Gm", "Eb", "F", "Bb"]


def test_seventh_and_sus_chords() -> None:
    prog = [("C", 2.0), ("Am7", 2.0), ("Dm7", 2.0), ("G7", 2.0), ("C", 2.0)]
    key_name, labels, _ = _chord_labels(prog)
    assert key_name == "C Major"
    assert labels == ["C", "Am7", "Dm7", "G7", "C"]

    prog_sus = [("D", 2.0), ("Dsus4", 2.0), ("D", 2.0), ("A7", 2.0), ("D", 2.0)]
    key_sus, labels_sus, _ = _chord_labels(prog_sus)
    assert key_sus == "D Major"
    assert labels_sus == ["D", "Dsus4", "D", "A7", "D"]


def test_detuned_audio_plus_30_cents() -> None:
    prog = [("A", 2.0), ("D", 2.0), ("E", 2.0), ("A", 2.0)]
    key_name, labels, tuning = _chord_labels(prog, detune_cents=30.0)
    assert 0.15 <= tuning <= 0.45
    assert key_name == "A Major"
    assert labels == ["A", "D", "E", "A"]


def test_drum_and_percussion_resilience() -> None:
    prog = [("C", 2.0), ("G", 2.0), ("Am", 2.0), ("F", 2.0), ("C", 2.0)]
    key_name, labels, _ = _chord_labels(prog, with_drums=True)
    assert key_name == "C Major"
    assert labels == ["C", "G", "Am", "F", "C"]


def test_transposition_circle_of_fifths() -> None:
    new_key, use_flats = transpose_key("G Major", 2)
    assert new_key == "A Major"
    assert use_flats is False
    assert transpose_chord("G", 2, use_flats) == "A"

    f_key, f_flats = transpose_key("C Major", 5)
    assert f_key == "F Major"
    assert f_flats is True
    assert transpose_chord("F", 5, f_flats) == "Bb"
