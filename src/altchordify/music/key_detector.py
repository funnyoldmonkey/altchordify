"""Multi-profile + bass-tonic + chord-refined musical key detection."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from altchordify.models import ChordSegment
from altchordify.music.features import AcousticFeatures
from altchordify.music.theory import (
    CHORD_QUALITIES,
    NUM_QUALITIES,
    diatonic_chord_mask,
    format_key_name,
    parse_chord_label,
)

# Temperley-Kostka-Payne (2005)
_TKP_MAJOR = np.array([5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 4.0], dtype=np.float64)
_TKP_MINOR = np.array([5.0, 2.0, 3.5, 4.5, 2.0, 4.0, 2.0, 4.5, 3.5, 2.0, 1.5, 4.0], dtype=np.float64)

# Sha'ath / EDMA pop-calibrated key profiles
_SHAATH_MAJOR = np.array([6.6, 2.0, 3.5, 2.3, 4.6, 4.0, 2.5, 5.2, 2.4, 3.7, 2.3, 3.4], dtype=np.float64)
_SHAATH_MINOR = np.array([6.5, 2.7, 3.5, 5.4, 2.6, 3.5, 2.5, 5.2, 4.0, 2.7, 4.3, 3.2], dtype=np.float64)

# Krumhansl-Schmuckler (1990)
_KS_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], dtype=np.float64)
_KS_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17], dtype=np.float64)


@dataclass(slots=True)
class KeyCandidate:
    root_pc: int
    mode: str       # "major" | "minor"
    key_name: str
    score: float


def _pearson_corr(x: np.ndarray, y: np.ndarray) -> float:
    x_c = x - np.mean(x)
    y_c = y - np.mean(y)
    denom = float(np.linalg.norm(x_c) * np.linalg.norm(y_c))
    if denom <= 1e-12:
        return 0.0
    return float(np.dot(x_c, y_c) / denom)


def detect_key_candidates(features: AcousticFeatures, top_k: int = 4) -> list[KeyCandidate]:
    """Score all 24 major/minor keys using ensemble profiles + opening/closing cadence + bass tonic."""
    chroma = features.chroma
    bass = features.bass_chroma
    energy = features.rms_energy
    n_frames = chroma.shape[1]
    if n_frames == 0:
        return [KeyCandidate(0, "major", "C Major", 0.0)]

    # Weight active frames and boost opening 12% and closing 12% cadential sections
    weights = np.where(energy > 0.08 * np.max(energy), energy, 0.0)
    if np.sum(weights) <= 1e-12:
        weights = np.ones(n_frames, dtype=np.float64)

    cadence_w = np.ones(n_frames, dtype=np.float64)
    edge = max(1, int(0.12 * n_frames))
    cadence_w[:edge] = 1.6
    cadence_w[-edge:] = 1.8
    total_w = weights * cadence_w

    global_chroma = chroma @ total_w
    global_bass = bass @ total_w
    if np.sum(global_bass) > 1e-12:
        global_bass = global_bass / np.sum(global_bass)

    # First & last active bass segments give strong tonic evidence
    active_segs = np.where(features.segment_energy > 0.08 * np.max(features.segment_energy))[0]
    first_bass_pc = int(np.argmax(features.segment_bass[:, active_segs[0]])) if len(active_segs) else -1
    last_bass_pc = int(np.argmax(features.segment_bass[:, active_segs[-1]])) if len(active_segs) else -1

    candidates: list[KeyCandidate] = []
    for root in range(12):
        for mode, profiles in (
            ("major", ((_TKP_MAJOR, 0.40), (_SHAATH_MAJOR, 0.40), (_KS_MAJOR, 0.20))),
            ("minor", ((_TKP_MINOR, 0.40), (_SHAATH_MINOR, 0.40), (_KS_MINOR, 0.20))),
        ):
            corr_sum = 0.0
            for prof, w in profiles:
                shifted = np.roll(prof, root)
                corr_sum += w * _pearson_corr(global_chroma, shifted)

            bass_tonic = float(global_bass[root])
            cadence_bonus = 0.0
            if root == first_bass_pc:
                cadence_bonus += 0.05
            if root == last_bass_pc:
                cadence_bonus += 0.08

            total_score = corr_sum + 0.35 * bass_tonic + cadence_bonus
            candidates.append(
                KeyCandidate(
                    root_pc=root,
                    mode=mode,
                    key_name=format_key_name(root, mode),
                    score=total_score,
                )
            )

    candidates.sort(key=lambda c: c.score, reverse=True)
    return candidates[:top_k]


def refine_key_with_chords(
    candidates: list[KeyCandidate],
    chords: list[ChordSegment],
) -> KeyCandidate:
    """Resolve relative major/minor and close key ties using detected chord progression evidence."""
    valid_chords = [c for c in chords if c.label != "N"]
    if not valid_chords or not candidates:
        return candidates[0]

    total_dur = sum(max(0.0, c.end - c.start) for c in valid_chords)
    if total_dur <= 1e-6:
        return candidates[0]

    suffix_to_idx = {q[0]: idx for idx, q in enumerate(CHORD_QUALITIES)}
    first_parsed = parse_chord_label(valid_chords[0].label)
    last_parsed = parse_chord_label(valid_chords[-1].label)

    best_cand = candidates[0]
    best_total = -1e9

    for cand in candidates:
        diatonic_bonus_vec = diatonic_chord_mask(cand.root_pc, cand.mode)
        diatonic_dur = 0.0
        tonic_dur = 0.0
        dominant_dur = 0.0
        dom_pc = (cand.root_pc + 7) % 12

        for seg in valid_chords:
            parsed = parse_chord_label(seg.label)
            if parsed is None:
                continue
            pc, suf = parsed
            dur = max(0.0, seg.end - seg.start)
            q_idx = suffix_to_idx.get(suf)
            if q_idx is not None:
                state = pc * NUM_QUALITIES + q_idx
                if diatonic_bonus_vec[state] > 0:
                    diatonic_dur += dur
            if pc == cand.root_pc and (
                (cand.mode == "major" and suf in ("", "maj7", "sus4", "sus2"))
                or (cand.mode == "minor" and suf in ("m", "m7"))
            ):
                tonic_dur += dur
            if pc == dom_pc and suf in ("", "7", "m"):
                dominant_dur += dur

        diatonic_frac = diatonic_dur / total_dur
        tonic_frac = tonic_dur / total_dur
        dom_frac = dominant_dur / total_dur

        open_tonic = (
            1.0
            if first_parsed is not None
            and first_parsed[0] == cand.root_pc
            and (
                (cand.mode == "major" and first_parsed[1] in ("", "maj7", "sus4", "sus2"))
                or (cand.mode == "minor" and first_parsed[1] in ("m", "m7"))
            )
            else 0.0
        )
        close_tonic = (
            1.0
            if last_parsed is not None
            and last_parsed[0] == cand.root_pc
            and (
                (cand.mode == "major" and last_parsed[1] in ("", "maj7", "sus4", "sus2"))
                or (cand.mode == "minor" and last_parsed[1] in ("m", "m7"))
            )
            else 0.0
        )

        # Combine acoustic profile correlation with harmonic cadence evidence
        combined = (
            cand.score
            + 0.40 * diatonic_frac
            + 0.35 * tonic_frac
            + 0.10 * dom_frac
            + 0.14 * open_tonic
            + 0.22 * close_tonic
        )
        if combined > best_total:
            best_total = combined
            best_cand = cand

    return best_cand
