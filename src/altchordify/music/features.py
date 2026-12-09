"""Pure NumPy/SciPy acoustic feature extraction: HPSS, tuning, harmonic & bass chroma, and beat tracking."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import find_peaks, istft, stft


@dataclass(slots=True)
class AcousticFeatures:
    sr: int
    hop_length: int
    frame_times: np.ndarray        # shape (T,)
    tuning_semitones: float
    chroma: np.ndarray             # shape (12, T), L2-normalized harmonic chroma
    bass_chroma: np.ndarray        # shape (12, T), L2-normalized bass chroma
    rms_energy: np.ndarray         # shape (T,)
    tempo_bpm: float
    beat_times: np.ndarray         # shape (B,)
    beat_regularity: float
    segment_starts: np.ndarray     # shape (S,)
    segment_ends: np.ndarray       # shape (S,)
    segment_chroma: np.ndarray     # shape (12, S)
    segment_bass: np.ndarray       # shape (12, S)
    segment_energy: np.ndarray     # shape (S,)


def harmonic_percussive_waveform(y: np.ndarray, sr: int = 22050) -> np.ndarray:
    """Extract the harmonic waveform component via 2D median-filtered STFT Wiener masking."""
    if len(y) < 4096:
        return y.astype(np.float32, copy=False)
    nperseg = 4096
    noverlap = 4096 - 512
    _, _, z = stft(y, fs=sr, nperseg=nperseg, noverlap=noverlap, window="hann")
    mag = np.abs(z)
    h_mag = median_filter(mag, size=(1, 31))
    p_mag = median_filter(mag, size=(31, 1))
    mask = (h_mag ** 2) / (h_mag ** 2 + p_mag ** 2 + 1e-10)
    _, h_wave = istft(z * mask, fs=sr, nperseg=nperseg, noverlap=noverlap, window="hann")
    return h_wave[: len(y)].astype(np.float32, copy=False)


def estimate_tuning_semitones(mag_spec: np.ndarray, freqs: np.ndarray) -> float:
    """Estimate global tuning offset in [-0.5, +0.5] semitones relative to A4=440 Hz."""
    valid_mask = (freqs >= 100.0) & (freqs <= 2000.0)
    valid_indices = np.where(valid_mask)[0]
    if len(valid_indices) < 5:
        return 0.0

    # Average power spectrum across active frames
    frame_energy = np.sum(mag_spec ** 2, axis=0)
    active = frame_energy > (0.05 * np.max(frame_energy) + 1e-12)
    if not np.any(active):
        return 0.0
    mean_mag = np.mean(mag_spec[:, active], axis=1)

    sub_mag = mean_mag[valid_indices]
    peaks, _ = find_peaks(sub_mag, prominence=0.05 * np.max(sub_mag))
    if len(peaks) == 0:
        return 0.0

    df = float(freqs[1] - freqs[0])
    offsets: list[float] = []
    weights: list[float] = []
    for p in peaks:
        k = int(valid_indices[p])
        if k <= 0 or k >= len(mean_mag) - 1:
            continue
        # Parabolic interpolation around peak bin
        alpha = float(mean_mag[k - 1])
        beta = float(mean_mag[k])
        gamma = float(mean_mag[k + 1])
        denom = alpha - 2.0 * beta + gamma
        delta = 0.5 * (alpha - gamma) / denom if abs(denom) > 1e-12 else 0.0
        delta = max(-0.5, min(0.5, delta))
        f_est = float(freqs[k]) + delta * df
        if f_est <= 0:
            continue
        midi = 69.0 + 12.0 * np.log2(f_est / 440.0)
        frac = ((midi - round(midi)) + 0.5) % 1.0 - 0.5
        offsets.append(float(frac))
        weights.append(beta)

    if not offsets:
        return 0.0

    # 36-bin circular histogram in [-0.5, +0.5]
    n_bins = 36
    hist, edges = np.histogram(offsets, bins=n_bins, range=(-0.5, 0.5), weights=weights)
    # Smooth circularly by 1 neighbor
    smooth = 0.25 * np.roll(hist, 1) + 0.50 * hist + 0.25 * np.roll(hist, -1)
    best_bin = int(np.argmax(smooth))
    return float(0.5 * (edges[best_bin] + edges[best_bin + 1]))


def _build_pitch_class_filterbank(
    freqs: np.ndarray,
    tuning_semitones: float,
    midi_min: int,
    midi_max: int,
    sigma_semitones: float = 0.28,
) -> np.ndarray:
    """Build a (12, F) pitch-class projection matrix from STFT frequency bins."""
    fb = np.zeros((12, len(freqs)), dtype=np.float64)
    ref_440 = 440.0 * (2.0 ** (tuning_semitones / 12.0))
    positive = freqs > 20.0
    f_pos = freqs[positive]
    midi_bins = 69.0 + 12.0 * np.log2(f_pos / ref_440)

    for midi in range(midi_min, midi_max + 1):
        pc = midi % 12
        diff = midi_bins - float(midi)
        weights = np.exp(-0.5 * (diff / sigma_semitones) ** 2)
        weights[np.abs(diff) > 1.2] = 0.0
        fb[pc, positive] += weights

    # Normalize each pitch class row's energy density so higher octaves don't overwhelm lower ones
    row_sums = np.sum(fb, axis=1, keepdims=True)
    fb = np.divide(fb, np.maximum(row_sums, 1e-12))
    return fb


def _estimate_tempo_and_beats(
    mag_spec: np.ndarray,
    freqs: np.ndarray,
    sr: int,
    hop_length: int,
    duration: float,
) -> tuple[float, np.ndarray, float]:
    """Estimate global tempo (BPM) and DP beat positions (Ellis 2007)."""
    n_frames = mag_spec.shape[1]
    if n_frames < 16 or duration < 1.5:
        return 120.0, np.arange(0.0, duration, 0.5, dtype=np.float64), 0.0

    # Band-limited log-magnitude spectral flux onset strength
    band = (freqs >= 40.0) & (freqs <= 8000.0)
    log_mag = np.log1p(10.0 * mag_spec[band, :])
    diff = np.diff(log_mag, axis=1, prepend=log_mag[:, :1])
    onset = np.mean(np.maximum(0.0, diff), axis=0)
    onset = onset - np.median(onset)
    onset = np.maximum(0.0, onset)
    max_o = float(np.max(onset))
    if max_o <= 1e-8:
        return 120.0, np.arange(0.0, duration, 0.5, dtype=np.float64), 0.0
    onset = onset / max_o

    fps = sr / hop_length
    min_bpm, max_bpm = 55.0, 185.0
    min_lag = max(2, int(round(60.0 * fps / max_bpm)))
    max_lag = min(n_frames - 2, int(round(60.0 * fps / min_bpm)))
    if max_lag <= min_lag:
        return 120.0, np.arange(0.0, duration, 0.5, dtype=np.float64), 0.0

    # Normalized autocorrelation with log-Gaussian tempo prior centered at 112 BPM
    ac = np.correlate(onset, onset, mode="full")[n_frames - 1 :]
    lags = np.arange(min_lag, max_lag + 1)
    bpms = 60.0 * fps / lags
    prior = np.exp(-0.5 * (np.log2(bpms / 112.0) / 0.75) ** 2)
    scores = ac[lags] * prior
    best_idx = int(np.argmax(scores))
    best_lag = int(lags[best_idx])
    tempo_bpm = float(bpms[best_idx])

    # Beat regularity measure from autocorrelation peak contrast
    ac_zero = float(ac[0]) if ac[0] > 1e-12 else 1.0
    regularity = float(np.clip(ac[best_lag] / ac_zero, 0.0, 1.0))

    # Ellis (2007) dynamic programming beat tracker
    period = max(2.0, float(best_lag))
    cum_score = np.zeros(n_frames, dtype=np.float64)
    backlink = np.full(n_frames, -1, dtype=np.int32)
    lam = 60.0

    k_min = max(1, int(round(0.5 * period)))
    k_max = int(round(1.5 * period))
    ks = np.arange(k_min, k_max + 1)
    trans_pen = -lam * (np.log(ks / period) ** 2)

    for t in range(n_frames):
        prev_idx = t - ks
        valid = prev_idx >= 0
        if not np.any(valid):
            cum_score[t] = onset[t]
        else:
            cand = cum_score[prev_idx[valid]] + trans_pen[valid]
            best_pos = int(np.argmax(cand))
            cum_score[t] = onset[t] + cand[best_pos]
            backlink[t] = int(prev_idx[valid][best_pos])

    # Trace back from best end beat
    tail_start = max(0, n_frames - int(round(2.0 * period)))
    cur = tail_start + int(np.argmax(cum_score[tail_start:]))
    beat_frames: list[int] = []
    while cur >= 0:
        beat_frames.append(cur)
        cur = int(backlink[cur])
    beat_frames.reverse()
    beat_times = np.array(beat_frames, dtype=np.float64) * (hop_length / sr)
    return tempo_bpm, beat_times, regularity


def _build_analysis_segments(
    frame_times: np.ndarray,
    chroma: np.ndarray,
    bass_chroma: np.ndarray,
    rms_energy: np.ndarray,
    duration: float,
    tempo_bpm: float,
    beat_times: np.ndarray,
    regularity: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Group frames into half-beat / beat or fixed 0.25s analysis segments with median pooling."""
    boundaries: list[float] = [0.0]
    if regularity >= 0.16 and len(beat_times) >= 4:
        subdivide = 2 if tempo_bpm <= 135.0 else 1
        pts = list(beat_times)
        if pts[0] > 0.15:
            pts.insert(0, 0.0)
        if duration - pts[-1] > 0.15:
            pts.append(duration)
        for a, b in zip(pts[:-1], pts[1:]):
            if b - a < 0.08:
                continue
            if subdivide == 2 and (b - a) >= 0.36:
                mid = 0.5 * (a + b)
                boundaries.extend([mid, b])
            else:
                boundaries.append(b)
    else:
        step = 0.25
        t = step
        while t < duration - 0.10:
            boundaries.append(t)
            t += step
        boundaries.append(duration)

    # Ensure strictly increasing with minimum 0.12s width
    clean_b: list[float] = [0.0]
    for b in boundaries[1:]:
        if b - clean_b[-1] >= 0.12:
            clean_b.append(min(duration, b))
    if clean_b[-1] < duration - 0.02:
        clean_b.append(duration)
    elif len(clean_b) >= 2:
        clean_b[-1] = duration
    else:
        clean_b.append(duration)

    seg_starts = np.array(clean_b[:-1], dtype=np.float64)
    seg_ends = np.array(clean_b[1:], dtype=np.float64)
    n_seg = len(seg_starts)

    seg_chroma = np.zeros((12, n_seg), dtype=np.float64)
    seg_bass = np.zeros((12, n_seg), dtype=np.float64)
    seg_energy = np.zeros(n_seg, dtype=np.float64)

    for i in range(n_seg):
        idx = np.where((frame_times >= seg_starts[i]) & (frame_times < seg_ends[i]))[0]
        if len(idx) == 0:
            nearest = int(np.argmin(np.abs(frame_times - 0.5 * (seg_starts[i] + seg_ends[i]))))
            idx = np.array([nearest])
        c_med = np.median(chroma[:, idx], axis=1)
        c_norm = np.linalg.norm(c_med)
        seg_chroma[:, i] = c_med / c_norm if c_norm > 1e-12 else c_med

        b_med = np.median(bass_chroma[:, idx], axis=1)
        b_norm = np.linalg.norm(b_med)
        seg_bass[:, i] = b_med / b_norm if b_norm > 1e-12 else b_med

        seg_energy[i] = float(np.median(rms_energy[idx]))

    return seg_starts, seg_ends, seg_chroma, seg_bass, seg_energy


def extract_acoustic_features(
    harmonic_22k: np.ndarray,
    raw_mono_22k: np.ndarray | None = None,
    sr: int = 22050,
) -> AcousticFeatures:
    """Extract HPSS-cleaned harmonic & bass chromagrams, tuning, tempo, and beat segments."""
    # Ensure harmonic isolation even if caller passed raw mix
    h_wave = harmonic_percussive_waveform(harmonic_22k, sr=sr)
    duration = float(len(h_wave) / sr)

    n_fft = 8192
    hop_length = 1024
    freqs, frame_times, z_harm = stft(
        h_wave,
        fs=sr,
        nperseg=n_fft,
        noverlap=n_fft - hop_length,
        window="hann",
        boundary="zeros",
        padded=True,
    )
    mag_harm = np.abs(z_harm)

    # Beat tracking uses raw mix if provided (percussion helps beat accuracy!), else harmonic
    if raw_mono_22k is not None and len(raw_mono_22k) == len(h_wave):
        _, _, z_raw = stft(
            raw_mono_22k,
            fs=sr,
            nperseg=2048,
            noverlap=2048 - 1024,
            window="hann",
            boundary="zeros",
            padded=True,
        )
        mag_raw = np.abs(z_raw)
        raw_freqs = np.fft.rfftfreq(2048, 1.0 / sr)
        tempo_bpm, beat_times, regularity = _estimate_tempo_and_beats(
            mag_raw, raw_freqs, sr, 1024, duration
        )
    else:
        tempo_bpm, beat_times, regularity = _estimate_tempo_and_beats(
            mag_harm, freqs, sr, hop_length, duration
        )

    tuning = estimate_tuning_semitones(mag_harm, freqs)

    # Harmonic chroma (C2..B6)
    harm_fb = _build_pitch_class_filterbank(
        freqs, tuning, midi_min=36, midi_max=95, sigma_semitones=0.28
    )
    power_harm = mag_harm ** 2
    raw_chroma = harm_fb @ power_harm
    # Scale-invariant log compression balances soft upper chord tones (3rd/5th/7th) against loud roots
    c_peak = np.maximum(np.max(raw_chroma, axis=0, keepdims=True), 1e-12)
    chroma = np.log1p(10.0 * (raw_chroma / c_peak))
    c_norms = np.linalg.norm(chroma, axis=0, keepdims=True)
    chroma = np.divide(chroma, np.maximum(c_norms, 1e-12))

    # Bass chroma (E1..B3, MIDI 28..59)
    bass_fb = _build_pitch_class_filterbank(
        freqs, tuning, midi_min=28, midi_max=59, sigma_semitones=0.32
    )
    raw_bass = bass_fb @ power_harm
    b_peak = np.maximum(np.max(raw_bass, axis=0, keepdims=True), 1e-12)
    bass_chroma = np.log1p(8.0 * (raw_bass / b_peak))
    b_norms = np.linalg.norm(bass_chroma, axis=0, keepdims=True)
    bass_chroma = np.divide(bass_chroma, np.maximum(b_norms, 1e-12))

    rms_energy = np.sqrt(np.mean(power_harm, axis=0))

    seg_starts, seg_ends, seg_chroma, seg_bass, seg_energy = _build_analysis_segments(
        frame_times=frame_times,
        chroma=chroma,
        bass_chroma=bass_chroma,
        rms_energy=rms_energy,
        duration=duration,
        tempo_bpm=tempo_bpm,
        beat_times=beat_times,
        regularity=regularity,
    )

    return AcousticFeatures(
        sr=sr,
        hop_length=hop_length,
        frame_times=frame_times,
        tuning_semitones=tuning,
        chroma=chroma,
        bass_chroma=bass_chroma,
        rms_energy=rms_energy,
        tempo_bpm=tempo_bpm,
        beat_times=beat_times,
        beat_regularity=regularity,
        segment_starts=seg_starts,
        segment_ends=seg_ends,
        segment_chroma=seg_chroma,
        segment_bass=seg_bass,
        segment_energy=seg_energy,
    )
