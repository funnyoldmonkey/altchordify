"""End-to-end pipeline tests: PyAV WAV/MP3 decoding, MDX-Net separation, Whisper STT, progress & cancel."""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import av
import numpy as np
import pytest

from altchordify.audio.loader import CancelledError, decode_audio_file, resample_audio
from altchordify.models import AnalysisConfig, LanguageMode, ProgressUpdate
from altchordify.pipeline import run_analysis
from tests.conftest import synthesize_chord_progression


def _write_wav_via_pyav(path: Path, stereo_44k: np.ndarray, sr: int = 44100) -> None:
    with av.open(str(path), mode="w") as container:
        stream = container.add_stream("pcm_s16le", rate=sr, layout="stereo")
        pcm = np.clip(stereo_44k, -1.0, 1.0)
        interleaved = (pcm.T.reshape(-1) * 32767.0).astype(np.int16)
        frame = av.AudioFrame.from_ndarray(interleaved.reshape(1, -1), format="s16", layout="stereo")
        frame.sample_rate = sr
        for pkt in stream.encode(frame):
            container.mux(pkt)
        for pkt in stream.encode(None):
            container.mux(pkt)


def _write_mp3_via_pyav(path: Path, stereo_44k: np.ndarray, sr: int = 44100) -> None:
    with av.open(str(path), mode="w") as container:
        stream = container.add_stream("mp3", rate=sr, layout="stereo")
        pcm = np.clip(stereo_44k, -1.0, 1.0).astype(np.float32)
        chunk_sz = 1152
        for pos in range(0, pcm.shape[1], chunk_sz):
            seg = pcm[:, pos : pos + chunk_sz]
            if seg.shape[1] < chunk_sz:
                seg = np.pad(seg, ((0, 0), (0, chunk_sz - seg.shape[1])))
            frame = av.AudioFrame.from_ndarray(seg, format="fltp", layout="stereo")
            frame.sample_rate = sr
            for pkt in stream.encode(frame):
                container.mux(pkt)
        for pkt in stream.encode(None):
            container.mux(pkt)


def test_pyav_decode_wav_and_mp3(tmp_path: Path) -> None:
    prog = [("G", 2.0), ("C", 2.0), ("G", 2.0)]
    stereo = synthesize_chord_progression(prog, sr=44100, stereo=True)

    wav_path = tmp_path / "song.wav"
    mp3_path = tmp_path / "song.mp3"
    _write_wav_via_pyav(wav_path, stereo)
    _write_mp3_via_pyav(mp3_path, stereo)

    loaded_wav = decode_audio_file(wav_path)
    loaded_mp3 = decode_audio_file(mp3_path)
    assert loaded_wav.duration > 5.5
    assert loaded_mp3.duration > 5.5
    assert loaded_wav.stereo_44k.shape[0] == 2


def test_e2e_other_language_pipeline(tmp_path: Path) -> None:
    prog = [("E", 2.0), ("A", 2.0), ("B", 2.0), ("E", 2.0)]
    stereo = synthesize_chord_progression(prog, sr=44100, with_drums=True, stereo=True)
    wav_path = tmp_path / "instrumental.wav"
    _write_wav_via_pyav(wav_path, stereo)

    updates: list[ProgressUpdate] = []
    res = run_analysis(
        AnalysisConfig(
            source=str(wav_path),
            is_youtube=False,
            language=LanguageMode.OTHER.value,
            use_vocal_separation=False,
        ),
        progress_cb=updates.append,
    )
    assert res.key == "E Major"
    assert [c.label for c in res.chords if c.label != "N"] == ["E", "A", "B", "E"]
    assert res.lyric_lines == []
    assert "Language: Other (Chords & Key Only)" in res.formatted_text
    assert updates[-1].overall_percent == 100.0
    assert all(b.overall_percent >= a.overall_percent for a, b in zip(updates, updates[1:]))


def test_pipeline_cancellation(tmp_path: Path) -> None:
    prog = [("G", 2.0), ("C", 2.0)]
    stereo = synthesize_chord_progression(prog, sr=44100, stereo=True)
    wav_path = tmp_path / "cancel_test.wav"
    _write_wav_via_pyav(wav_path, stereo)

    cancel = threading.Event()
    cancel.set()
    with pytest.raises(CancelledError):
        run_analysis(
            AnalysisConfig(source=str(wav_path), is_youtube=False, language=LanguageMode.OTHER.value),
            cancel_event=cancel,
        )


@pytest.mark.slow
def test_e2e_english_with_vocal_separation_and_whisper(tmp_path: Path) -> None:
    """Full English E2E test mixing synthetic G-C-G-D-G chords with real English TTS vocals."""
    import subprocess
    import sys

    tts_mp3 = tmp_path / "vocals.mp3"
    tts_text = "Amazing grace, how sweet the sound, that saved a wretch like me."
    try:
        import edge_tts

        async def _gen() -> None:
            comm = edge_tts.Communicate(tts_text, "en-US-AriaNeural", rate="-15%")
            await comm.save(str(tts_mp3))

        asyncio.run(_gen())
    except ImportError:
        # Use system python (outside .venv) where edge-tts may be installed
        code = (
            "import asyncio, edge_tts; "
            f"asyncio.run(edge_tts.Communicate({tts_text!r}, 'en-US-AriaNeural', rate='-15%').save({str(tts_mp3)!r}))"
        )
        proc = subprocess.run(["python", "-c", code], capture_output=True, text=True)
        if proc.returncode != 0 or not tts_mp3.is_file():
            pytest.skip(f"edge-tts unavailable: {proc.stderr}")
    vocal_audio = decode_audio_file(tts_mp3)

    # Create G -> C -> G -> D -> G instrumental matching vocal duration
    seg_dur = max(1.6, (vocal_audio.duration + 0.8) / 5.0)
    prog = [("G", seg_dur), ("C", seg_dur), ("G", seg_dur), ("D", seg_dur), ("G", seg_dur)]
    inst_stereo = synthesize_chord_progression(prog, sr=44100, stereo=True)

    # Mix vocals onto center stereo image over accompaniment
    mix = inst_stereo.copy()
    v_len = min(mix.shape[1] - 8820, vocal_audio.stereo_44k.shape[1])
    mix[:, 8820 : 8820 + v_len] = 0.55 * mix[:, 8820 : 8820 + v_len] + 0.65 * vocal_audio.stereo_44k[:, :v_len]

    song_wav = tmp_path / "amazing_grace_mix.wav"
    _write_wav_via_pyav(song_wav, mix)

    res = run_analysis(
        AnalysisConfig(
            source=str(song_wav),
            is_youtube=False,
            language=LanguageMode.ENGLISH.value,
            accuracy_profile="fast",
            use_vocal_separation=True,
        )
    )
    assert res.separation_used == "mdx-net"
    assert res.key == "G Major"
    labels = [c.label for c in res.chords if c.label != "N"]
    assert labels == ["G", "C", "G", "D", "G"]
    full_lyrics = " ".join(line.text.lower() for line in res.lyric_lines)
    assert "amazing" in full_lyrics and "grace" in full_lyrics
    assert "sweet" in full_lyrics
    assert "G" in res.formatted_text
    print("\n--- E2E Formatted Output ---\n" + res.formatted_text)
