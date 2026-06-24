# PyInstaller spec — macOS (.app bundle)
#
# Build command (from repo root):
#   pyinstaller build/tabalong-macos.spec
#
# Requirements before building:
#   pip install pyinstaller pywebview pystray Pillow requests beautifulsoup4 platformdirs
#
# The mediaremote-adapter binary must be compiled and placed at:
#   vendor/mediaremote-adapter
# See: https://github.com/ejbills/mediaremote-adapter

import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent  # repo root

block_cipher = None

a = Analysis(
    [str(ROOT / "tabalong" / "__main__.py")],
    pathex=[str(ROOT)],
    binaries=[
        # dylib goes alongside the executable in Contents/MacOS/
        (str(ROOT / "vendor" / "libMediaRemoteAdapter.dylib"), "."),
    ],
    datas=[
        # run.pl must sit next to the dylib so Bundle.module resolves it
        (str(ROOT / "vendor" / "run.pl"), "."),
    ],
    hiddenimports=[
        # pywebview backend selection
        "webview.platforms.cocoa",
        # pystray macOS backend
        "pystray._darwin",
        # ensure requests keeps its certificates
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
    [],
    exclude_binaries=True,
    name="TabAlong",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "assets" / "icon.icns") if (ROOT / "assets" / "icon.icns").exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="TabAlong",
)

app = BUNDLE(
    coll,
    name="TabAlong.app",
    icon=str(ROOT / "assets" / "icon.icns") if (ROOT / "assets" / "icon.icns").exists() else None,
    bundle_identifier="com.tabalong.app",
    info_plist={
        "CFBundleName": "TabAlong",
        "CFBundleDisplayName": "TabAlong",
        "CFBundleShortVersionString": "0.1.0",
        "CFBundleVersion": "1",
        "NSHighResolutionCapable": True,
        # Needed for the mediaremote-adapter entitlement chain to work
        "NSAppleEventsUsageDescription": "TabAlong reads the current track from your music player.",
        "LSUIElement": True,   # hide from dock; live in menu bar only
    },
)
