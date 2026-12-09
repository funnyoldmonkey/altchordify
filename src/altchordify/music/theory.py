"""Music theory, Circle-of-Fifths enharmonic spelling, and overtone-aware chord templates."""

from __future__ import annotations

import numpy as np

SHARP_NAMES: tuple[str, ...] = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
FLAT_NAMES: tuple[str, ...] = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")

NOTE_TO_PC: dict[str, int] = {
    "C": 0, "B#": 0,
    "C#": 1, "Db": 1,
    "D": 2,
    "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4,
    "F": 5, "E#": 5,
    "F#": 6, "Gb": 6,
    "G": 7,
    "G#": 8, "Ab": 8,
    "A": 9,
    "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11,
}

# Circle of Fifths: keys that conventionally use flats vs sharps
FLAT_MAJOR_PCS = frozenset({5, 10, 3, 8, 1, 6})   # F, Bb, Eb, Ab, Db, Gb
FLAT_MINOR_PCS = frozenset({2, 7, 0, 5, 10, 3})   # Dm, Gm, Cm, Fm, Bbm, Ebm

# Chord qualities in fixed canonical order (12 * 9 + 1 = 109 states)
CHORD_QUALITIES: tuple[tuple[str, tuple[int, ...], float], ...] = (
    # (suffix, intervals, complexity_penalty)
    ("",     (0, 4, 7),     0.00),  # Major triad
    ("m",    (0, 3, 7),     0.00),  # Minor triad
    ("7",    (0, 4, 7, 10), 0.14),  # Dominant 7th
    ("maj7", (0, 4, 7, 11), 0.16),  # Major 7th
    ("m7",   (0, 3, 7, 10), 0.14),  # Minor 7th
    ("sus4", (0, 5, 7),     0.15),  # Suspended 4th
    ("sus2", (0, 2, 7),     0.16),  # Suspended 2nd
    ("dim",  (0, 3, 6),     0.18),  # Diminished triad
    ("aug",  (0, 4, 8),     0.22),  # Augmented triad
)

NUM_ROOTS = 12
NUM_QUALITIES = len(CHORD_QUALITIES)
NUM_CHORD_STATES = NUM_ROOTS * NUM_QUALITIES + 1
NO_CHORD_IDX = NUM_ROOTS * NUM_QUALITIES  # Last index is 'N' (no chord)


def key_uses_flats(root_pc: int, mode: str) -> bool:
    if mode.lower() == "minor":
        return (root_pc % 12) in FLAT_MINOR_PCS
    return (root_pc % 12) in FLAT_MAJOR_PCS


def pc_to_name(pc: int, use_flats: bool = False) -> str:
    idx = pc % 12
    return FLAT_NAMES[idx] if use_flats else SHARP_NAMES[idx]


def format_key_name(root_pc: int, mode: str) -> str:
    use_flats = key_uses_flats(root_pc, mode)
    mode_cap = "Minor" if mode.lower() == "minor" else "Major"
    return f"{pc_to_name(root_pc, use_flats)} {mode_cap}"


def parse_key_name(key_str: str) -> tuple[int, str]:
    parts = key_str.strip().split()
    if len(parts) != 2:
        raise ValueError(f"Invalid key string: {key_str}")
    pc = NOTE_TO_PC[parts[0]]
    mode = "minor" if parts[1].lower().startswith("min") else "major"
    return pc, mode


def parse_chord_label(label: str) -> tuple[int, str] | None:
    if not label or label == "N":
        return None
    if len(label) >= 2 and label[1] in ("#", "b"):
        root_str = label[:2]
        suffix = label[2:]
    else:
        root_str = label[:1]
        suffix = label[1:]
    if root_str not in NOTE_TO_PC:
        return None
    return NOTE_TO_PC[root_str], suffix


def format_chord_state(state_idx: int, use_flats: bool = False) -> str:
    if state_idx == NO_CHORD_IDX:
        return "N"
    root_pc = state_idx // NUM_QUALITIES
    q_idx = state_idx % NUM_QUALITIES
    suffix = CHORD_QUALITIES[q_idx][0]
    return f"{pc_to_name(root_pc, use_flats)}{suffix}"


def transpose_chord(label: str, semitones: int, target_use_flats: bool) -> str:
    parsed = parse_chord_label(label)
    if parsed is None:
        return label
    root_pc, suffix = parsed
    new_pc = (root_pc + semitones) % 12
    return f"{pc_to_name(new_pc, target_use_flats)}{suffix}"


def transpose_key(key_str: str, semitones: int) -> tuple[str, bool]:
    root_pc, mode = parse_key_name(key_str)
    new_pc = (root_pc + semitones) % 12
    use_flats = key_uses_flats(new_pc, mode)
    return format_key_name(new_pc, mode), use_flats


def build_chord_templates() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Build overtone-aware chroma templates, bass compatibility vectors, and complexity penalties.

    Returns:
        chroma_templates: shape (NUM_CHORD_STATES, 12), L2-normalized per chord
        bass_templates:   shape (NUM_CHORD_STATES, 12), L2-normalized per chord
        penalties:        shape (NUM_CHORD_STATES,)
    """
    chroma_templates = np.zeros((NUM_CHORD_STATES, 12), dtype=np.float64)
    bass_templates = np.zeros((NUM_CHORD_STATES, 12), dtype=np.float64)
    penalties = np.zeros(NUM_CHORD_STATES, dtype=np.float64)

    # Acoustic harmonic series relative to chord tones:
    # h=1: +0 (1.0), h=2: +0 (0.55), h=3: +7 (0.30), h=4: +0 (0.16), h=5: +4 (0.10), h=6: +7 (0.06)
    harmonics = ((0, 1.00), (0, 0.50), (7, 0.24), (0, 0.12), (4, 0.08))

    for root in range(NUM_ROOTS):
        for q_idx, (suffix, intervals, penalty) in enumerate(CHORD_QUALITIES):
            state = root * NUM_QUALITIES + q_idx
            vec = np.zeros(12, dtype=np.float64)
            # Root gets slightly stronger weight than upper chord tones
            for i_pos, interval in enumerate(intervals):
                tone_weight = 1.0 if i_pos == 0 else (0.90 if i_pos < 3 else 0.85)
                base_pc = (root + interval) % 12
                for h_shift, h_amp in harmonics:
                    vec[(base_pc + h_shift) % 12] += tone_weight * h_amp

            norm = np.linalg.norm(vec)
            if norm > 0:
                chroma_templates[state] = vec / norm

            # Bass compatibility: root strongly preferred; 5th/3rd allowed as inversions
            b_vec = np.zeros(12, dtype=np.float64)
            b_vec[root % 12] = 1.0
            for interval in intervals[1:]:
                if interval == 7:
                    b_vec[(root + interval) % 12] = max(b_vec[(root + interval) % 12], 0.35)
                elif interval in (3, 4):
                    b_vec[(root + interval) % 12] = max(b_vec[(root + interval) % 12], 0.28)
                else:
                    b_vec[(root + interval) % 12] = max(b_vec[(root + interval) % 12], 0.05)
            b_norm = np.linalg.norm(b_vec)
            if b_norm > 0:
                bass_templates[state] = b_vec / b_norm

            penalties[state] = penalty

    # No-chord ('N') flat uniform template with higher baseline penalty
    chroma_templates[NO_CHORD_IDX] = np.full(12, 1.0 / np.sqrt(12.0), dtype=np.float64)
    bass_templates[NO_CHORD_IDX] = np.full(12, 1.0 / np.sqrt(12.0), dtype=np.float64)
    penalties[NO_CHORD_IDX] = 0.45

    return chroma_templates, bass_templates, penalties


def diatonic_chord_mask(root_pc: int, mode: str) -> np.ndarray:
    """Return a diatonic affinity bonus vector (length NUM_CHORD_STATES) for a given key."""
    bonus = np.zeros(NUM_CHORD_STATES, dtype=np.float64)
    if mode.lower() == "minor":
        # Natural minor + harmonic minor V/V7
        diatonic = {
            (root_pc + 0) % 12: ("m", "m7"),
            (root_pc + 2) % 12: ("dim",),
            (root_pc + 3) % 12: ("", "maj7"),
            (root_pc + 5) % 12: ("m", "m7"),
            (root_pc + 7) % 12: ("m", "", "7"),  # v or V / V7
            (root_pc + 8) % 12: ("", "maj7"),
            (root_pc + 10) % 12: ("", "7"),
        }
        tonic_q = "m"
    else:
        diatonic = {
            (root_pc + 0) % 12: ("", "maj7", "sus4", "sus2"),
            (root_pc + 2) % 12: ("m", "m7"),
            (root_pc + 4) % 12: ("m", "m7"),
            (root_pc + 5) % 12: ("", "maj7"),
            (root_pc + 7) % 12: ("", "7", "sus4"),
            (root_pc + 9) % 12: ("m", "m7"),
            (root_pc + 11) % 12: ("dim",),
        }
        tonic_q = ""

    suffix_to_idx = {q[0]: idx for idx, q in enumerate(CHORD_QUALITIES)}
    for pc, allowed in diatonic.items():
        for suf in allowed:
            state = pc * NUM_QUALITIES + suffix_to_idx[suf]
            bonus[state] = 0.08 if suf in ("", "m", "7", "m7", "maj7") else 0.06
    # Extra mild tonic boost
    tonic_state = (root_pc % 12) * NUM_QUALITIES + suffix_to_idx[tonic_q]
    bonus[tonic_state] = 0.10
    return bonus
