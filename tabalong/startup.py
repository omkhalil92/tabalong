"""Launch-at-startup helpers for macOS and Windows."""
from __future__ import annotations

import logging
import platform
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

_LABEL = "com.tabalong.app"


def _exe_path() -> str:
    return sys.executable


# ---------------------------------------------------------------------------
# macOS — LaunchAgent plist
# ---------------------------------------------------------------------------

def _plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{_LABEL}.plist"


def _write_plist(exe: str) -> None:
    content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>{_LABEL}</string>
    <key>ProgramArguments</key>
    <array><string>{exe}</string></array>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><false/>
</dict>
</plist>"""
    p = _plist_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)


def _set_macos(enable: bool) -> None:
    import subprocess
    p = _plist_path()
    if enable:
        _write_plist(_exe_path())
        subprocess.run(["launchctl", "load", str(p)], capture_output=True)
    else:
        if p.exists():
            subprocess.run(["launchctl", "unload", str(p)], capture_output=True)
            p.unlink(missing_ok=True)


def _is_enabled_macos() -> bool:
    return _plist_path().exists()


# ---------------------------------------------------------------------------
# Windows — HKCU Run registry key
# ---------------------------------------------------------------------------

def _set_windows(enable: bool) -> None:
    import winreg
    key = winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        0, winreg.KEY_SET_VALUE,
    )
    try:
        if enable:
            winreg.SetValueEx(key, "TabAlong", 0, winreg.REG_SZ, _exe_path())
        else:
            try:
                winreg.DeleteValue(key, "TabAlong")
            except FileNotFoundError:
                pass
    finally:
        winreg.CloseKey(key)


def _is_enabled_windows() -> bool:
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0, winreg.KEY_READ,
        )
        try:
            winreg.QueryValueEx(key, "TabAlong")
            return True
        except FileNotFoundError:
            return False
        finally:
            winreg.CloseKey(key)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_enabled() -> bool:
    if platform.system() == "Darwin":
        return _is_enabled_macos()
    if platform.system() == "Windows":
        return _is_enabled_windows()
    return False


def set_enabled(enable: bool) -> None:
    try:
        if platform.system() == "Darwin":
            _set_macos(enable)
        elif platform.system() == "Windows":
            _set_windows(enable)
    except Exception:
        logger.exception("Failed to %s launch at startup", "enable" if enable else "disable")
