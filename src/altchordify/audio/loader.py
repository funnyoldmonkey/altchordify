"""Audio decoding (via PyAV) and YouTube audio downloading (via yt-dlp)."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import av
import numpy as np
from scipy.signal import resample_poly
import yt_dlp

from altchordify.paths import get_temp_dir

ProgressCallback = Callable[[float, str], None]

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".webm", ".mp4", ".wma", ".aiff"}
)

_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


class CancelledError(RuntimeError):
    """Raised when the user cancels an active analysis."""


@dataclass(slots=True)
class LoadedAudio:
    title: str
    stereo_44k: np.ndarray  # shape (2, N), float32 in [-1, 1]
    mono_22k: np.ndarray    # shape (M,), float32
    mono_16k: np.ndarray    # shape (K,), float32
    duration: float
    sample_rate: int = 44100


def is_youtube_url(text: str) -> bool:
    raw = text.strip()
    if not raw:
        return False
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parsed = urlparse(raw)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    if host not in _YOUTUBE_HOSTS:
        return False
    if host.endswith("youtu.be"):
        return len(parsed.path.strip("/")) > 0
    return parsed.path.startswith(("/watch", "/shorts/", "/live/")) or "v=" in parsed.query


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("Operation cancelled by user.")


def resample_audio(audio: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    """Resample 1D or 2D (channels, samples) float32 audio accurately."""
    if src_sr == dst_sr:
        return audio.astype(np.float32, copy=False)
    gcd = int(np.gcd(src_sr, dst_sr))
    up = dst_sr // gcd
    down = src_sr // gcd
    if audio.ndim == 1:
        return resample_poly(audio, up, down).astype(np.float32, copy=False)
    channels = [resample_poly(audio[ch], up, down) for ch in range(audio.shape[0])]
    min_len = min(len(c) for c in channels)
    return np.stack([c[:min_len] for c in channels], axis=0).astype(np.float32, copy=False)


def decode_audio_file(
    path: Path,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
    override_title: str | None = None,
) -> LoadedAudio:
    """Decode any supported audio/video container to stereo 44.1 kHz + 22.05 kHz & 16 kHz mono."""
    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {path}")

    _check_cancel(cancel_event)
    if progress_cb:
        progress_cb(5.0, f"Opening {path.name}...")

    chunks: list[np.ndarray] = []
    title = override_title or path.stem

    try:
        container = av.open(str(path))
    except Exception as exc:
        raise ValueError(f"Unable to open audio file '{path.name}': {exc}") from exc

    with container:
        audio_streams = [s for s in container.streams if s.type == "audio"]
        if not audio_streams:
            raise ValueError(f"No audio stream found in '{path.name}'.")
        stream = audio_streams[0]

        if not override_title:
            meta_title = (container.metadata or {}).get("title") or (stream.metadata or {}).get("title")
            if meta_title and meta_title.strip():
                title = meta_title.strip()

        est_duration = 0.0
        if stream.duration and stream.time_base:
            est_duration = float(stream.duration * stream.time_base)
        elif container.duration:
            est_duration = float(container.duration / av.time_base)

        resampler = av.AudioResampler(format="fltp", layout="stereo", rate=44100)
        decoded_samples = 0

        for packet in container.demux(stream):
            _check_cancel(cancel_event)
            for frame in packet.decode():
                resampled_frames = resampler.resample(frame)
                for r_frame in resampled_frames:
                    arr = r_frame.to_ndarray()
                    if arr.ndim == 1:
                        arr = np.stack([arr, arr], axis=0)
                    elif arr.shape[0] == 1:
                        arr = np.repeat(arr, 2, axis=0)
                    elif arr.shape[0] > 2:
                        arr = arr[:2]
                    chunks.append(arr.astype(np.float32, copy=False))
                    decoded_samples += arr.shape[1]

            if progress_cb and est_duration > 0:
                pct = min(85.0, 5.0 + 80.0 * (decoded_samples / 44100.0) / est_duration)
                progress_cb(pct, "Decoding audio stream...")

        # Flush resampler tail
        for r_frame in resampler.resample(None):
            arr = r_frame.to_ndarray()
            if arr.shape[0] == 1:
                arr = np.repeat(arr, 2, axis=0)
            chunks.append(arr[:2].astype(np.float32, copy=False))

    _check_cancel(cancel_event)
    if not chunks:
        raise ValueError(f"Decoded audio from '{path.name}' is empty.")

    stereo_44k = np.concatenate(chunks, axis=1)
    if stereo_44k.shape[1] < 4410:
        raise ValueError(f"Audio '{path.name}' is too short (under 0.1s).")

    # Sanitize NaNs/Infs and soft-clamp extreme outliers
    np.nan_to_num(stereo_44k, copy=False, nan=0.0, posinf=1.0, neginf=-1.0)
    peak = float(np.max(np.abs(stereo_44k)))
    if peak > 1.0:
        stereo_44k = stereo_44k / peak

    if progress_cb:
        progress_cb(90.0, "Preparing analysis sample rates...")

    mono_44k = np.mean(stereo_44k, axis=0).astype(np.float32, copy=False)
    mono_22k = resample_audio(mono_44k, 44100, 22050)
    mono_16k = resample_audio(mono_44k, 44100, 16000)
    duration = float(stereo_44k.shape[1] / 44100.0)

    if progress_cb:
        progress_cb(100.0, "Audio ready.")

    return LoadedAudio(
        title=title,
        stereo_44k=stereo_44k,
        mono_22k=mono_22k,
        mono_16k=mono_16k,
        duration=duration,
        sample_rate=44100,
    )


def load_youtube_audio(
    url: str,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> LoadedAudio:
    """Download best audio stream from a YouTube URL via yt-dlp and decode it."""
    if not is_youtube_url(url):
        raise ValueError("Please enter a valid YouTube link (youtube.com or youtu.be).")

    _check_cancel(cancel_event)
    job_dir = get_temp_dir() / f"yt_{uuid.uuid4().hex}"
    job_dir.mkdir(parents=True, exist_ok=True)
    out_template = str(job_dir / "source.%(ext)s")
    video_title: str | None = None

    def _hook(d: dict) -> None:
        _check_cancel(cancel_event)
        if not progress_cb:
            return
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            if total > 0:
                pct = min(68.0, 5.0 + 63.0 * (downloaded / total))
                progress_cb(pct, f"Downloading YouTube audio ({downloaded * 100.0 / total:.0f}%)...")
            else:
                progress_cb(25.0, "Downloading YouTube audio...")
        elif status == "finished":
            progress_cb(70.0, "Download complete. Decoding audio...")

    ydl_opts = {
        "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
        "outtmpl": out_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 30,
        "progress_hooks": [_hook],
    }

    try:
        if progress_cb:
            progress_cb(2.0, "Fetching YouTube stream info...")
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url.strip(), download=True)
            if isinstance(info, dict):
                video_title = info.get("title") or None
                requested = info.get("requested_downloads") or []
                if requested and requested[0].get("filepath"):
                    downloaded_path = Path(requested[0]["filepath"])
                else:
                    downloaded_path = Path(ydl.prepare_filename(info))
            else:
                downloaded_path = None

        if downloaded_path is None or not downloaded_path.is_file():
            files = [p for p in job_dir.iterdir() if p.is_file() and not p.name.endswith(".part")]
            if not files:
                raise RuntimeError("YouTube download produced no audio file.")
            downloaded_path = files[0]

        def _decode_progress(pct: float, msg: str) -> None:
            if progress_cb:
                progress_cb(70.0 + 0.30 * pct, msg)

        return decode_audio_file(
            downloaded_path,
            progress_cb=_decode_progress,
            cancel_event=cancel_event,
            override_title=video_title,
        )
    finally:
        for item in job_dir.glob("*"):
            try:
                item.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            job_dir.rmdir()
        except OSError:
            pass
