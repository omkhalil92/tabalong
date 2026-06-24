"""Windows now-playing reader via PowerShell + SMTC (System Media Transport Controls).

Uses a PowerShell subprocess to query the Windows Runtime SMTC API — no winsdk
package required, works reliably in PyInstaller bundles.
"""
from __future__ import annotations

import logging
import subprocess
import threading
from typing import Callable, Optional

from .base import Track

logger = logging.getLogger(__name__)

_PS_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null

function Await($task) {
    $task.GetAwaiter().GetResult()
}

try {
    $managerType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime]
    $manager = Await($managerType::RequestAsync())
    $session = $manager.GetCurrentSession()
    if ($null -eq $session) { exit 0 }
    $props = Await($session.TryGetMediaPropertiesAsync())
    if ($null -eq $props -or [string]::IsNullOrEmpty($props.Title)) { exit 0 }
    $artist = if ($props.Artist) { $props.Artist } else { "" }
    Write-Output "$($props.Title)`t$($artist)"
} catch {
    exit 1
}
"""

POLL_INTERVAL = 2.0


class WindowsReader:
    def __init__(self) -> None:
        self._on_change: Optional[Callable[[Track], None]] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    def start(self, on_change: Callable[[Track], None]) -> None:
        self._on_change = on_change
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop, daemon=True, name="WindowsReader"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=3.0)

    def _poll_loop(self) -> None:
        last_track: Optional[Track] = None
        while not self._stop_event.wait(POLL_INTERVAL):
            track = self._read_track()
            if track and track != last_track:
                last_track = track
                if self._on_change:
                    self._on_change(track)

    def _read_track(self) -> Optional[Track]:
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=0x08000000,  # CREATE_NO_WINDOW
            )
            line = result.stdout.strip()
            if not line:
                return None
            parts = line.split("\t", 1)
            title = parts[0].strip()
            artist = parts[1].strip() if len(parts) > 1 else ""
            if not title:
                return None
            return Track(title=title, artist=artist)
        except Exception:
            logger.debug("Windows SMTC poll failed", exc_info=True)
            return None
