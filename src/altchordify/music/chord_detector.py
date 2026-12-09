"""Overtone-aware Viterbi HMM chord detector with joint key refinement."""

from __future__ import annotations

import numpy as np

from altchordify.models import ChordSegment
from altchordify.music.features import AcousticFeatures
from altchordify.music.key_detector import KeyCandidate, detect_key_candidates, refine_key_with_chords
from altchordify.music.theory import (
    NO_CHORD_IDX,
    NUM_CHORD_STATES,
    NUM_QUALITIES,
    build_chord_templates,
    diatonic_chord_mask,
    format_chord_state,
    key_uses_flats,
)

_CHROMA_TEMPLATES, _BASS_TEMPLATES, _COMPLEXITY_PENALTIES = build_chord_templates()


def _build_transition_matrix(self_stay_prob: float = 0.78) -> np.ndarray:
    """Build log-transition matrix (NUM_CHORD_STATES, NUM_CHORD_STATES) with circle-of-fifths bias."""
    n = NUM_CHORD_STATES
    trans = np.full((n, n), 1.0, dtype=np.float64)

    for i in range(NO_CHORD_IDX):
        root_i = i // NUM_QUALITIES
        for j in range(NO_CHORD_IDX):
            root_j = j // NUM_QUALITIES
            diff = (root_j - root_i) % 12
            if i == j:
                continue
            elif root_i == root_j:
                # Quality change on same root (e.g. Dsus4 -> D, C -> Cmaj7)
                trans[i, j] = 2.4
            elif diff in (5, 7):
                # Fourth / Fifth motion (circle of fifths)
                trans[i, j] = 2.6
            elif diff in (2, 3, 4, 8, 9, 10):
                # Stepwise or relative-major/minor root motion
                trans[i, j] = 1.5
        trans[i, NO_CHORD_IDX] = 0.25

    trans[NO_CHORD_IDX, :NO_CHORD_IDX] = 0.8
    trans[NO_CHORD_IDX, NO_CHORD_IDX] = 1.0

    # Normalize off-diagonal probabilities and set strong self-stay probability
    log_trans = np.zeros((n, n), dtype=np.float64)
    for i in range(n):
        row = trans[i].copy()
        row[i] = 0.0
        row_sum = float(np.sum(row))
        off_probs = (1.0 - self_stay_prob) * (row / max(row_sum, 1e-12))
        off_probs[i] = self_stay_prob
        log_trans[i] = np.log(np.maximum(off_probs, 1e-12))
    return log_trans


_LOG_TRANSITION = _build_transition_matrix(self_stay_prob=0.78)


def _viterbi_decode(
    seg_chroma: np.ndarray,
    seg_bass: np.ndarray,
    seg_energy: np.ndarray,
    key_cand: KeyCandidate,
) -> tuple[np.ndarray, np.ndarray]:
    """Decode optimal chord state sequence via Viterbi over beat/half-beat segments."""
    n_seg = seg_chroma.shape[1]
    if n_seg == 0:
        return np.array([], dtype=np.int32), np.array([], dtype=np.float64)

    # Cosine similarity with overtone-aware chord templates & bass templates
    chroma_sim = _CHROMA_TEMPLATES @ seg_chroma  # (109, S)
    bass_sim = _BASS_TEMPLATES @ seg_bass        # (109, S)
    diatonic_bonus = diatonic_chord_mask(key_cand.root_pc, key_cand.mode)

    # Silence / low-energy detection threshold
    max_e = float(np.max(seg_energy)) if len(seg_energy) else 0.0
    silence_thresh = max(1e-5, 0.03 * max_e)

    # Emission score per segment
    emissions = (
        6.5 * chroma_sim
        + 2.4 * bass_sim
        - 0.65 * _COMPLEXITY_PENALTIES[:, None]
        + 2.5 * diatonic_bonus[:, None]
    )

    # Boost 'N' strongly on silent/near-silent segments, penalize 'N' on active harmonic segments
    for s in range(n_seg):
        if seg_energy[s] < silence_thresh:
            emissions[:, s] = -10.0
            emissions[NO_CHORD_IDX, s] = 5.0
        else:
            emissions[NO_CHORD_IDX, s] -= 4.0

    # Viterbi DP
    dp = np.zeros((NUM_CHORD_STATES, n_seg), dtype=np.float64)
    back = np.zeros((NUM_CHORD_STATES, n_seg), dtype=np.int32)
    dp[:, 0] = emissions[:, 0]

    for t in range(1, n_seg):
        scores = dp[:, t - 1][:, None] + _LOG_TRANSITION  # (109, 109)
        best_prev = np.argmax(scores, axis=0)
        dp[:, t] = scores[best_prev, np.arange(NUM_CHORD_STATES)] + emissions[:, t]
        back[:, t] = best_prev

    states = np.zeros(n_seg, dtype=np.int32)
    states[-1] = int(np.argmax(dp[:, -1]))
    for t in range(n_seg - 1, 0, -1):
        states[t - 1] = int(back[states[t], t])

    # Confidence per segment: margin between chosen chord and runner-up root
    confidences = np.zeros(n_seg, dtype=np.float64)
    for t in range(n_seg):
        col = np.sort(chroma_sim[:, t])
        confidences[t] = float(np.clip(chroma_sim[states[t], t], 0.0, 1.0))

    return states, confidences


def _segments_to_chords(
    states: np.ndarray,
    confidences: np.ndarray,
    seg_starts: np.ndarray,
    seg_ends: np.ndarray,
    use_flats: bool,
    min_chord_duration: float = 0.35,
) -> list[ChordSegment]:
    """Merge consecutive identical chords and absorb fleeting micro-chords (< min_chord_duration)."""
    if len(states) == 0:
        return []

    raw: list[tuple[int, float, float, list[float]]] = []
    cur_state = int(states[0])
    cur_start = float(seg_starts[0])
    cur_end = float(seg_ends[0])
    cur_confs = [float(confidences[0])]

    for i in range(1, len(states)):
        st = int(states[i])
        if st == cur_state:
            cur_end = float(seg_ends[i])
            cur_confs.append(float(confidences[i]))
        else:
            raw.append((cur_state, cur_start, cur_end, cur_confs))
            cur_state = st
            cur_start = float(seg_starts[i])
            cur_end = float(seg_ends[i])
            cur_confs = [float(confidences[i])]
    raw.append((cur_state, cur_start, cur_end, cur_confs))

    # Absorb micro-chords shorter than min_chord_duration (unless it's the only chord)
    changed = True
    while changed and len(raw) > 1:
        changed = False
        for i, (st, s0, s1, confs) in enumerate(raw):
            dur = s1 - s0
            if dur < min_chord_duration:
                if i == 0:
                    nxt_st, _, nxt_e, nxt_c = raw[1]
                    raw[1] = (nxt_st, s0, nxt_e, confs + nxt_c)
                    raw.pop(0)
                elif i == len(raw) - 1:
                    prv_st, prv_s, _, prv_c = raw[i - 1]
                    raw[i - 1] = (prv_st, prv_s, s1, prv_c + confs)
                    raw.pop(i)
                else:
                    prv_st, prv_s, prv_e, prv_c = raw[i - 1]
                    nxt_st, nxt_s, nxt_e, nxt_c = raw[i + 1]
                    if (prv_e - prv_s) >= (nxt_e - nxt_s):
                        raw[i - 1] = (prv_st, prv_s, s1, prv_c + confs)
                    else:
                        raw[i + 1] = (nxt_st, s0, nxt_e, confs + nxt_c)
                    raw.pop(i)
                changed = True
                break

    # Final merge pass in case absorption made adjacent chords identical
    merged: list[ChordSegment] = []
    for st, s0, s1, confs in raw:
        label = format_chord_state(st, use_flats=use_flats)
        avg_conf = float(np.mean(confs)) if confs else 1.0
        if merged and merged[-1].label == label:
            prev = merged[-1]
            merged[-1] = ChordSegment(
                start=prev.start,
                end=s1,
                label=label,
                confidence=0.5 * (prev.confidence + avg_conf),
            )
        else:
            merged.append(ChordSegment(start=s0, end=s1, label=label, confidence=avg_conf))

    return merged


def detect_key_and_chords(features: AcousticFeatures) -> tuple[str, list[ChordSegment]]:
    """Two-pass joint key & chord estimation using beat-synchronous Viterbi decoding."""
    candidates = detect_key_candidates(features, top_k=4)
    initial_key = candidates[0]

    # Pass 1: decode with top key candidate
    states_1, confs_1 = _viterbi_decode(
        features.segment_chroma,
        features.segment_bass,
        features.segment_energy,
        initial_key,
    )
    use_flats_1 = key_uses_flats(initial_key.root_pc, initial_key.mode)
    chords_1 = _segments_to_chords(
        states_1, confs_1, features.segment_starts, features.segment_ends, use_flats_1
    )

    # Jointly verify/refine key (especially resolves relative major <-> minor)
    confirmed_key = refine_key_with_chords(candidates, chords_1)
    if confirmed_key.key_name != initial_key.key_name:
        states_2, confs_2 = _viterbi_decode(
            features.segment_chroma,
            features.segment_bass,
            features.segment_energy,
            confirmed_key,
        )
        use_flats_2 = key_uses_flats(confirmed_key.root_pc, confirmed_key.mode)
        chords_2 = _segments_to_chords(
            states_2, confs_2, features.segment_starts, features.segment_ends, use_flats_2
        )
        return confirmed_key.key_name, chords_2

    return confirmed_key.key_name, chords_1
