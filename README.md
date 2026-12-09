<div align="center">
  <img src="assets/logo.png" alt="AltChordify Logo" width="120" />
  <h1>AltChordify</h1>
  <p><strong>AI-Powered Musical Key, Chord Progression &amp; Synced English Lyric Extractor</strong></p>

  <p>
    <a href="https://github.com/funnyoldmonkey/altchordify/releases/latest">
      <img src="https://img.shields.io/github/v/release/funnyoldmonkey/altchordify?color=10B981&label=Latest%20Release&style=for-the-badge" alt="Latest Release" />
    </a>
    <a href="LICENSE">
      <img src="https://img.shields.io/badge/License-MIT-34D399?style=for-the-badge" alt="MIT License" />
    </a>
    <img src="https://img.shields.io/badge/Platform-Windows%20x64-059669?style=for-the-badge" alt="Windows x64" />
    <img src="https://img.shields.io/badge/Python-3.13-0D4A36?style=for-the-badge" alt="Python 3.13" />
    <a href="https://github.com/funnyoldmonkey/altchordify/actions/workflows/release.yml">
      <img src="https://img.shields.io/github/actions/workflow/status/funnyoldmonkey/altchordify/release.yml?label=CI%20Build&color=10B981&style=for-the-badge" alt="CI Build" />
    </a>
  </p>

  <p>
    <a href="https://github.com/funnyoldmonkey/altchordify/releases/latest/download/AltChordify-Setup-Latest.exe">
      <strong>⬇️ Download Windows Installer (.exe)</strong>
    </a>
    &nbsp;•&nbsp;
    <a href="https://github.com/funnyoldmonkey/altchordify/releases/latest">
      <strong>📦 All Release Downloads &amp; Portable ZIP</strong>
    </a>
  </p>
</div>

---

## Overview

**AltChordify** is an open-source Windows desktop application crafted in a sleek **shades-of-green** dark emerald interface. Paste any **YouTube link** or drop in a **local music file** (`MP3`, `WAV`, `FLAC`, `M4A`, `AAC`, `OGG`, `OPUS`, `WEBM`, `MP4`, `WMA`, `AIFF`) to extract the song's **musical key**, **chord progression**, **tempo (BPM)**, and—when **English** is selected—**word-synced lyrics** aligned directly above the words in clean `.txt` format.

---

## Download & Installation

| Package | Description | Download |
| :--- | :--- | :--- |
| **Windows Installer** | Recommended full installer with Start Menu shortcut, Desktop icon option, and clean uninstaller | [Download AltChordify-Setup-Latest.exe](https://github.com/funnyoldmonkey/altchordify/releases/latest/download/AltChordify-Setup-Latest.exe) |
| **Portable Unpacked ZIP** | Extract and run `AltChordify.exe` directly with no installation required | [Browse Latest Release Assets](https://github.com/funnyoldmonkey/altchordify/releases/latest) |

---

## Key Features

### 1. YouTube & Local Audio Input
- **YouTube Link Support**: Paste any `youtube.com`, `youtu.be`, `music.youtube.com`, or Shorts link—streamed and decoded automatically with `yt-dlp` and `PyAV` (no separate `ffmpeg.exe` install required).
- **Drag & Drop Music Files**: Drop local audio or video files directly into the upload zone or browse with the native file picker.

### 2. Language-First Smart Pipeline
- **English Mode**: Extracts **Key + Chords + Word-Synced Lyrics** using `faster-whisper` (`small.en`, `medium.en`, or `large-v3-turbo`) on the isolated vocal stem.
- **Other Language Mode**: Skips lyric transcription completely and outputs **Key + Timestamped Chord Progression** cleanly.

### 3. Studio-Grade Chord, Key & Vocal Accuracy
- **ONNX Vocal & Instrumental Separation**: Separates vocals from instruments with `UVR-MDX-NET-Inst_HQ_3.onnx` (`onnxruntime`, zero PyTorch bloat) with automatic DSP harmonic-percussive fallback offline.
- **HPSS & Tuning Compensation**: Strips drums/percussion via Harmonic-Percussive Source Separation and estimates sub-semitone tuning offset via parabolic spectral peak interpolation.
- **Beat-Synchronous Viterbi HMM**: Uses high-resolution (`n_fft=8192`) harmonic & bass chromagrams, overtone-aware chord templates (`Major`, `m`, `7`, `maj7`, `m7`, `sus4`, `sus2`, `dim`, `aug`), Circle-of-Fifths enharmonic spelling (`#` vs `b`), and two-pass joint Key + Chord refinement (resolving relative major/minor pairs like `G Major` vs `E Minor`).

### 4. Exact `[Chords]` / `[Lyrics]` `.txt` Export & Live Transpose
- Exports clean, musician-ready text sheets with chord symbols aligned over the exact lyric syllables:
```text
Title: Amazing Grace
Key: G Major
Tempo: 92 BPM
Chords Used: G, C, D
Language: English
============================================================

G              C             G
Amazing grace, how sweet the sound

[Outro]
G  D  G
```
- **Instant Semitone Transposition**: Shift the key and every chord `-1` / `+1` semitone in real time with automatic Circle-of-Fifths sharp/flat respelling before copying or saving `.txt`.

### 5. Thoughtful Desktop Experience
- **3.8-Second Startup Splash Screen**: Shades-of-green splash screen displaying app details, loading progress, and attribution on launch.
- **Dual Live Progress Bars & Stage Stepper**: Track both **Overall** and **Current Stage** progress with a live elapsed timer and cancellation support.
- **Close-to-System-Tray Protection**: Clicking the window close (`X`) minimizes AltChordify to the Windows system tray instead of killing active processing; notifies you when background analysis finishes. Right-click the tray icon to **Show**, **Check for Updates**, or **Quit**.
- **Automatic & Manual In-App Self-Updater**: Checks GitHub Releases tags on startup and via the **Check Updates** button, then downloads and installs newer releases directly inside the app without needing to visit GitHub manually.

---

## Architecture

```text
YouTube URL / Music File
   └─▶ PyAV + yt-dlp (44.1 kHz stereo + 22.05 kHz & 16 kHz mono)
         └─▶ UVR-MDX-NET-Inst_HQ_3 (ONNX) / DSP HPSS Fallback
               ├── Instrumental Stem ─▶ Tuning + Harmonic/Bass Chroma + Beats ─▶ 2-Pass Key + Viterbi HMM Chords
               └── Vocal Stem (English) ─▶ faster-whisper (word timestamps + Silero VAD)
                                              └─▶ [Chords] / [Lyrics] Alignment & .txt Formatter
```

---

## Local Development & Building from Source

### Prerequisites
- Windows 10/11 (x64)
- Python 3.11+ (tested on Python 3.13)
- [Inno Setup 6](https://jrsoftware.org/isinfo.php) (only required if compiling the `.exe` installer locally)

### Setup & Run Tests
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements-dev.txt
.\.venv\Scripts\pytest.exe -m "not slow"
```

Run the app directly from source:
```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m altchordify.main
```

### Build Unpacked Folder & Windows Installer
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1
```
Outputs (gitignored):
- **Unpacked App**: `dist\AltChordify\AltChordify.exe`
- **Windows Installer**: `installer\output\AltChordify-Setup-v1.0.0.exe`

---

## Versioning & Automated GitHub Releases

Pushing any `v*.*.*` tag triggers [`.github/workflows/release.yml`](.github/workflows/release.yml) on `windows-latest` to run tests, build the unpacked portable `.zip` and Inno Setup `.exe` installers (`AltChordify-Setup-vX.Y.Z.exe` + `AltChordify-Setup-Latest.exe`), and publish a GitHub Release automatically.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\bump_version.ps1 -Version 1.0.1
git add VERSION pyproject.toml
git commit -m "Release v1.0.1"
git tag v1.0.1
git push origin main --tags
```

---

## License & Attribution

Released under the [MIT License](LICENSE).  
**Built by Jall Fiel**
