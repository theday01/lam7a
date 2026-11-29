# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for lamha-engine standalone EXE.

Build:
  cd engine
  pyinstaller lamha-engine.spec --noconfirm

Output: engine/dist/lamha-engine.exe
"""
import sys
import os
from pathlib import Path

spec_dir = Path(SPECPATH)  # noqa: F821  (SPECPATH is injected by PyInstaller)

# libass (inside FFmpeg) handles Arabic shaping + bidi, so arabic_reshaper and
# python-bidi are no longer dependencies.
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

yt_dlp_datas = collect_data_files('yt_dlp')
yt_dlp_submodules = collect_submodules('yt_dlp')

a = Analysis(
    [str(spec_dir / 'lamha_engine_entry.py')],
    pathex=[str(spec_dir)],
    binaries=[],
    datas=[
        *yt_dlp_datas,
        (str(spec_dir / 'fonts'), 'fonts'),
    ],
    hiddenimports=[
        'yt_dlp',
        *yt_dlp_submodules,
        'lamha_engine',
        'lamha_engine.models',
        'lamha_engine.limits',
        'lamha_engine.binaries',
        'lamha_engine.ingest',
        'lamha_engine.chunker',
        'lamha_engine.transcribe',
        'lamha_engine.clip_selector',
        'lamha_engine.offline_fallback',
        'lamha_engine.proxy_client',
        'lamha_engine.direct_api',
        'lamha_engine.local_asr',
        'lamha_engine.captions',
        'lamha_engine.renderer',
        'lamha_engine.cli',
        'json',
        'hashlib',
        'hmac',
        'urllib.request',
        'urllib.error',
        'zipfile',
        'wave',
        'subprocess',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'numpy', 'PIL', 'cv2'],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='lamha-engine',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
