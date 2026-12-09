"""Acoustic synthesizer fixtures for AltChordify accuracy and E2E testing."""

from __future__ import annotations

import numpy as np

from altchordify.music.theory import CHORD_QUALITIES, parse_chord_label

_QUALITY_MAP = {q[0]: q[1] for q in CHORD_QUALITIES}


def midi_to_hz(midi: float, detune_cents: float = 0.0) -> float:
    return 440.0 * (2.0 ** ((midi + detune_cents / 100.0 - 69.0) / 12.0))


def synthesize_chord_progression(
    progression: list[tuple[str, float]],
    sr: int = 22050,
    detune_cents: float = 0.0,
    with_drums: bool = False,
    stereo: bool = False,
) -> np.ndarray:
    """
    Synthesize realistic polyphonic acoustic chords (fundamentals + harmonics + bass + ADSR + optional drums).
    """
    segments: list[np.ndarray] = []

    for label, duration in progression:
        n = int(round(duration * sr))
        t = np.arange(n, dtype=np.float64) / sr
        sig = np.zeros(n, dtype=np.float64)

        parsed = parse_chord_label(label)
        if parsed is not None:
            root_pc, suffix = parsed
            intervals = _QUALITY_MAP.get(suffix, (0, 4, 7))

            # Bass voice in octave 2 (MIDI 36..47)
            bass_midi = 36 + root_pc
            f_bass = midi_to_hz(bass_midi, detune_cents)
            for h, amp in ((1, 1.0), (2, 0.45), (3, 0.22)):
                sig += 0.42 * amp * np.sin(2.0 * np.pi * f_bass * h * t)

            # Mid-range chord voicing in octave 4 (MIDI 60..71)
            for idx, iv in enumerate(intervals):
                note_midi = 60 + ((root_pc + iv) % 12) + (12 if iv >= 10 else 0)
                f0 = midi_to_hz(note_midi, detune_cents)
                for h in range(1, 6):
                    amp = 0.55 ** (h - 1)
                    sig += 0.25 * amp * np.sin(2.0 * np.pi * (f0 * h) * t + 0.17 * idx)

            # Natural plucked/strummed envelope
            attack = np.minimum(1.0, t / 0.025)
            decay = np.exp(-0.55 * t)
            release = np.minimum(1.0, (duration - t) / 0.04)
            sig *= attack * (0.45 + 0.55 * decay) * release

        if with_drums:
            rng = np.random.default_rng(42)
            beat_dt = 0.5  # 120 BPM drum pulse
            beat_idx = 0
            while beat_idx * beat_dt < duration - 0.05:
                s0 = int(round(beat_idx * beat_dt * sr))
                k_len = min(int(0.11 * sr), n - s0)
                if k_len > 10:
                    tk = np.arange(k_len, dtype=np.float64) / sr
                    if beat_idx % 2 == 0:
                        # Kick drum: rapid pitch drop 130 Hz -> 48 Hz
                        f_inst = 48.0 + 85.0 * np.exp(-tk * 38.0)
                        kick = 0.75 * np.sin(2.0 * np.pi * np.cumsum(f_inst) / sr) * np.exp(-tk * 22.0)
                        sig[s0 : s0 + k_len] += kick
                    else:
                        # Snare burst
                        snare = 0.45 * rng.normal(0.0, 1.0, k_len) * np.exp(-tk * 28.0)
                        sig[s0 : s0 + k_len] += snare
                beat_idx += 1

        segments.append(sig)

    mono = np.concatenate(segments).astype(np.float32)
    peak = float(np.max(np.abs(mono)))
    if peak > 1e-6:
        mono = (mono / peak * 0.80).astype(np.float32)

    if stereo:
        return np.stack([mono, mono], axis=0)
    return mono
