# PyInstaller spec — Windows (.exe)
#
# Build command (from repo root, run in a Windows environment):
#   pyinstaller build\tabalong-windows.spec
#
# Requirements before building:
#   pip install pyinstaller pywebview pystray Pillow requests beautifulsoup4 platformdirs winsdk

import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent  # repo root

block_cipher = None

a = Analysis(
    [str(ROOT / "tabalong" / "__main__.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=[
        # pywebview Windows backend (WebView2 / EdgeChromium)
        "webview.platforms.edgechromium",
        "webview.platforms.winforms",
        # pystray Windows backend
        "pystray._win32",
        # winrt WinRT bindings for SMTC now-playing
        "winrt.windows.media.control",
        "winrt.windows.foundation",
        "winrt._winrt_windows_media_control",
        "winrt._winrt_windows_foundation",
        # requests certificates
        "certifi",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="TabAlong",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,   # no terminal window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icon.ico") if (ROOT / "assets" / "icon.ico").exists() else None,
    version=str(ROOT / "build" / "version_info.txt") if (ROOT / "build" / "version_info.txt").exists() else None,
)
