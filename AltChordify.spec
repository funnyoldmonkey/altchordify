# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for AltChordify unpacked Windows build (--onedir)."""

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs

datas = [
    ("assets", "assets"),
    ("VERSION", "."),
    ("LICENSE", "."),
]
binaries = []
hiddenimports = [
    "altchordify",
    "altchordify.main",
    "altchordify.updater",
    "altchordify.ui.main_window",
    "altchordify.ui.splash",
    "altchordify.ui.update_dialog",
    "altchordify.music.chord_detector",
    "altchordify.audio.separator",
    "altchordify.lyrics.transcriber",
    "onnxruntime",
    "ctranslate2",
    "faster_whisper",
    "yt_dlp",
    "av",
]

# Bundle Silero VAD onnx model inside faster_whisper and dynamic libs for CTranslate2/ONNX/PyAV
datas += collect_data_files("faster_whisper")
binaries += collect_dynamic_libs("ctranslate2")
binaries += collect_dynamic_libs("onnxruntime")

av_datas, av_bins, av_hidden = collect_all("av")
datas += av_datas
binaries += av_bins
hiddenimports += av_hidden

block_cipher = None

a = Analysis(
    ["src\\altchordify\\main.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "torch",
        "torchaudio",
        "torchvision",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.Qt3DInput",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AltChordify",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets\\icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AltChordify",
)
