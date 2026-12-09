"""Vocal and accompaniment stem separation (UVR-MDX-NET ONNX + DSP HPSS fallback)."""

from __future__ import annotations

import logging
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import onnxruntime as ort
from scipy.ndimage import median_filter
from scipy.signal import butter, istft, sosfiltfilt, stft

from altchordify.audio.loader import LoadedAudio, resample_audio
from altchordify.paths import get_models_dir

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], None]

MDX_MODEL_FILENAME = "UVR-MDX-NET-Inst_HQ_3.onnx"
MDX_MODEL_URL = (
    "https://github.com/TRvlvr/model_repo/releases/download/"
    "all_public_uvr_models/UVR-MDX-NET-Inst_HQ_3.onnx"
)

# Verified hyperparameters for UVR-MDX-NET-Inst_HQ_3
MDX_N_FFT = 6144
MDX_HOP = 1024
MDX_DIM_F = 3072
MDX_DIM_T = 256
MDX_COMPENSATE = 1.035


@dataclass(slots=True)
class SeparatedAudio:
    harmonic_22k: np.ndarray  # Instrumental / harmonic stem at 22050 Hz mono for chord & key detection
    vocals_16k: np.ndarray    # Vocal stem at 16000 Hz mono for English STT
    method: str               # "mdx-net" or "dsp-fallback"


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        from altchordify.audio.loader import CancelledError
        raise CancelledError("Operation cancelled by user.")


def ensure_mdx_model(
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Download UVR-MDX-NET-Inst_HQ_3.onnx once into %LOCALAPPDATA%/AltChordify/models/separator."""
    model_dir = get_models_dir() / "separator"
    model_path = model_dir / MDX_MODEL_FILENAME
    if model_path.is_file() and model_path.stat().st_size > 10_000_000:
        return model_path

    part_path = model_dir / f"{MDX_MODEL_FILENAME}.part"
    req = urllib.request.Request(
        MDX_MODEL_URL,
        headers={"User-Agent": "AltChordify/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            chunk_size = 262144
            with open(part_path, "wb") as f:
                while True:
                    _check_cancel(cancel_event)
                    buf = resp.read(chunk_size)
                    if not buf:
                        break
                    f.write(buf)
                    downloaded += len(buf)
                    if progress_cb and total > 0:
                        pct = min(28.0, 2.0 + 26.0 * (downloaded / total))
                        mb_done = downloaded / (1024 * 1024)
                        mb_tot = total / (1024 * 1024)
                        progress_cb(
                            pct,
                            f"Downloading vocal separator model ({mb_done:.1f}/{mb_tot:.1f} MB)...",
                        )
        part_path.replace(model_path)
        return model_path
    except Exception:
        part_path.unlink(missing_ok=True)
        raise


def _create_onnx_session(model_path: Path) -> ort.InferenceSession:
    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    available = ort.get_available_providers()
    if "CUDAExecutionProvider" in available:
        try:
            return ort.InferenceSession(
                str(model_path),
                sess_options=opts,
                providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
            )
        except Exception:
            pass
    return ort.InferenceSession(
        str(model_path),
        sess_options=opts,
        providers=["CPUExecutionProvider"],
    )


def _mdx_stft(x: np.ndarray, n_fft: int, hop: int, dim_f: int, dim_t: int, win: np.ndarray) -> np.ndarray:
    """Exact NumPy equivalent of unnormalized torch.stft(..., center=True, pad_mode='reflect')."""
    pad = n_fft // 2
    xp = np.pad(x, (pad, pad), mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(xp, n_fft)[::hop][:dim_t]
    spec = np.fft.rfft(frames * win[None, :], n=n_fft, axis=-1)
    return spec.T[:dim_f, :]


def _mdx_istft(spec: np.ndarray, n_fft: int, hop: int, dim_f: int, dim_t: int, chunk_samples: int, win: np.ndarray) -> np.ndarray:
    """Exact NumPy equivalent of torch.istft(..., center=True)."""
    full = np.zeros((n_fft // 2 + 1, dim_t), dtype=np.complex64)
    full[:dim_f, :] = spec
    frames = np.fft.irfft(full.T, n=n_fft, axis=-1) * win[None, :]
    buf = np.zeros(chunk_samples + n_fft, dtype=np.float32)
    wsum = np.zeros(chunk_samples + n_fft, dtype=np.float32)
    win_sq = win ** 2
    for t in range(dim_t):
        s = t * hop
        buf[s : s + n_fft] += frames[t]
        wsum[s : s + n_fft] += win_sq
    pad = n_fft // 2
    wsum = np.maximum(wsum, 1e-8)
    return (buf / wsum)[pad : pad + chunk_samples]


def _separate_with_mdx_net(
    stereo_44k: np.ndarray,
    model_path: Path,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Run UVR-MDX-NET-Inst_HQ_3 with overlap-add chunking on stereo 44.1 kHz audio."""
    session = _create_onnx_session(model_path)
    input_meta = session.get_inputs()[0]
    input_name = input_meta.name
    shape = input_meta.shape

    dim_f = int(shape[2]) if len(shape) >= 4 and isinstance(shape[2], int) else MDX_DIM_F
    dim_t = int(shape[3]) if len(shape) >= 4 and isinstance(shape[3], int) else MDX_DIM_T

    n_fft = MDX_N_FFT
    hop = MDX_HOP
    chunk_samples = (dim_t - 1) * hop
    step_samples = chunk_samples // 2  # 50% overlap for click-free OLA

    total_len = stereo_44k.shape[1]
    pad_tail = max(0, chunk_samples - total_len)
    padded = np.pad(stereo_44k, ((0, 0), (0, pad_tail)), mode="constant")
    padded_len = padded.shape[1]

    # Compute chunk start positions covering the entire signal
    starts: list[int] = []
    pos = 0
    while pos + chunk_samples < padded_len:
        starts.append(pos)
        pos += step_samples
    starts.append(max(0, padded_len - chunk_samples))
    starts = list(dict.fromkeys(starts))

    if len(starts) == 1:
        ola_win = np.ones(chunk_samples, dtype=np.float32)
    else:
        ola_win = np.hanning(chunk_samples).astype(np.float32)

    acc_inst = np.zeros_like(padded, dtype=np.float32)
    acc_weight = np.zeros(padded_len, dtype=np.float32)
    # Periodic Hann window matching torch.hann_window(n_fft)
    stft_win = np.hanning(n_fft + 1)[:-1].astype(np.float32)

    n_chunks = len(starts)
    for idx, start in enumerate(starts):
        _check_cancel(cancel_event)
        chunk = padded[:, start : start + chunk_samples]  # (2, chunk_samples)

        sL = _mdx_stft(chunk[0], n_fft, hop, dim_f, dim_t, stft_win)
        sR = _mdx_stft(chunk[1], n_fft, hop, dim_f, dim_t, stft_win)
        inp = np.stack(
            [
                sL.real.astype(np.float32, copy=False),
                sL.imag.astype(np.float32, copy=False),
                sR.real.astype(np.float32, copy=False),
                sR.imag.astype(np.float32, copy=False),
            ],
            axis=0,
        )[None, :, :, :]

        out = session.run(None, {input_name: inp})[0][0]  # (4, dim_f, dim_t)

        recL = _mdx_istft(out[0] + 1j * out[1], n_fft, hop, dim_f, dim_t, chunk_samples, stft_win)
        recR = _mdx_istft(out[2] + 1j * out[3], n_fft, hop, dim_f, dim_t, chunk_samples, stft_win)
        inst_chunk = np.stack([recL, recR], axis=0) * MDX_COMPENSATE

        acc_inst[:, start : start + chunk_samples] += inst_chunk * ola_win[None, :]
        acc_weight[start : start + chunk_samples] += ola_win

        if progress_cb:
            pct = 30.0 + 65.0 * ((idx + 1) / n_chunks)
            progress_cb(pct, f"Separating vocals & accompaniment ({idx + 1}/{n_chunks})...")

    acc_weight = np.maximum(acc_weight, 1e-6)
    instrumental = (acc_inst / acc_weight[None, :])[:, :total_len]
    np.nan_to_num(instrumental, copy=False, nan=0.0, posinf=1.0, neginf=-1.0)
    vocals = (stereo_44k - instrumental).astype(np.float32, copy=False)
    return instrumental, vocals


def _separate_dsp_fallback(
    loaded: LoadedAudio,
    progress_cb: ProgressCallback | None = None,
) -> SeparatedAudio:
    """Fast DSP harmonic-percussive + vocal-bandpass fallback when MDX-Net is off or unavailable."""
    if progress_cb:
        progress_cb(25.0, "Applying harmonic-percussive separation...")

    # Harmonic extraction at 22050 Hz for clean chord detection
    y = loaded.mono_22k
    _, _, z = stft(y, fs=22050, nperseg=4096, noverlap=4096 - 512)
    mag = np.abs(z)
    h_mag = median_filter(mag, size=(1, 31))
    p_mag = median_filter(mag, size=(31, 1))
    h_mask = (h_mag ** 2) / (h_mag ** 2 + p_mag ** 2 + 1e-10)
    _, harmonic_22k = istft(z * h_mask, fs=22050, nperseg=4096, noverlap=4096 - 512)
    harmonic_22k = harmonic_22k[: len(y)].astype(np.float32, copy=False)

    if progress_cb:
        progress_cb(70.0, "Enhancing vocal frequency range...")

    # Center-weighted vocal bandpass (85 Hz - 7600 Hz) at 16 kHz
    sos = butter(4, [85.0, 7600.0], btype="bandpass", fs=16000, output="sos")
    vocals_16k = sosfiltfilt(sos, loaded.mono_16k).astype(np.float32, copy=False)

    if progress_cb:
        progress_cb(100.0, "Stem separation ready.")

    return SeparatedAudio(
        harmonic_22k=harmonic_22k,
        vocals_16k=vocals_16k,
        method="dsp-fallback",
    )


def separate_stems(
    loaded: LoadedAudio,
    use_vocal_separation: bool = True,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> SeparatedAudio:
    """Separate instrumental (harmonic) and vocal stems from loaded audio."""
    _check_cancel(cancel_event)
    if not use_vocal_separation:
        return _separate_dsp_fallback(loaded, progress_cb=progress_cb)

    try:
        if progress_cb:
            progress_cb(2.0, "Checking vocal separation model...")
        model_path = ensure_mdx_model(progress_cb=progress_cb, cancel_event=cancel_event)
        instrumental_44k, vocals_44k = _separate_with_mdx_net(
            loaded.stereo_44k,
            model_path,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )
        if progress_cb:
            progress_cb(97.0, "Resampling separated stems...")
        inst_mono_44k = np.mean(instrumental_44k, axis=0).astype(np.float32, copy=False)
        voc_mono_44k = np.mean(vocals_44k, axis=0).astype(np.float32, copy=False)

        harmonic_22k = resample_audio(inst_mono_44k, 44100, 22050)
        vocals_16k = resample_audio(voc_mono_44k, 44100, 16000)

        if progress_cb:
            progress_cb(100.0, "Vocal & instrumental separation complete.")
        return SeparatedAudio(
            harmonic_22k=harmonic_22k,
            vocals_16k=vocals_16k,
            method="mdx-net",
        )
    except Exception as exc:
        # Re-raise explicit user cancellation immediately
        if exc.__class__.__name__ == "CancelledError":
            raise
        logger.warning("MDX-Net separation unavailable (%s); falling back to DSP separation.", exc)
        return _separate_dsp_fallback(loaded, progress_cb=progress_cb)
