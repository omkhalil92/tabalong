"""macOS now-playing reader via the bundled mediaremote-adapter.

Interface
─────────
The adapter ships as two files in vendor/:
  • libMediaRemoteAdapter.dylib  — wraps Apple's private MediaRemote framework
  • run.pl                       — Perl shim that loads the dylib and streams events

We invoke:
  perl vendor/run.pl vendor/libMediaRemoteAdapter.dylib loop

The process prints one newline-terminated JSON line per track event:
  {"payload": {"title": "...", "artist": "...", "album": "...",
               "bundleIdentifier": "...", "isPlaying": true, ...}}

The sentinel string "NIL" (without quotes) means no media player is active.

FAIL-LOUD CONTRACT
──────────────────
Any condition that prevents track detection surfaces a clear, specific
error message via error_callback.  We never sit silently — that reads
as broken to the user and churns early adopters.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable, Optional

from .base import Track

logger = logging.getLogger(__name__)

_STARTUP_TIMEOUT = 6.0


def _vendor_dir() -> Path:
    """Locate the directory containing run.pl + libMediaRemoteAdapter.dylib."""
    candidates = [
        Path(sys.executable).parent,
        Path(sys.executable).parent / "vendor",
    ]
    # PyInstaller BUNDLE: executable lives in Contents/MacOS/ but datas go to
    # Contents/Resources/ — check there too.
    macos_dir = Path(sys.executable).parent
    if macos_dir.name == "MacOS":
        resources = macos_dir.parent / "Resources"
        candidates.append(resources)
        candidates.append(resources / "vendor")
    # PyInstaller onefile mode
    if hasattr(sys, "_MEIPASS"):
        meipass = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        candidates.extend([meipass, meipass / "vendor"])
    # Development: vendor/ at repo root
    candidates.append(Path(__file__).parent.parent.parent / "vendor")

    for p in candidates:
        if (p / "run.pl").exists():
            return p
    return Path("vendor")  # will fail loud at runtime


def _parse_event(line: str) -> Optional[Track]:
    """Parse one JSON line from the adapter.  Returns None on NIL or bad data."""
    line = line.strip()
    if not line or line == "NIL":
        return None
    try:
        outer = json.loads(line)
    except json.JSONDecodeError:
        logger.debug("Non-JSON line from adapter: %r", line)
        return None

    # The adapter emits {"payload": {...}} wrapping the TrackInfo.Payload fields.
    payload = outer.get("payload") if isinstance(outer, dict) else None
    if not isinstance(payload, dict):
        # Tolerate flat format in case a future adapter version changes the shape
        payload = outer

    title = payload.get("title") or ""
    artist = payload.get("artist") or ""
    if not title:
        return None

    return Track(
        title=title,
        artist=artist,
        album=payload.get("album") or None,
        source_app=(
            payload.get("bundleIdentifier")
            or payload.get("applicationName")
            or None
        ),
    )


class MacOSReaderError(RuntimeError):
    pass


class MacOSReader:
    def __init__(self, vendor_dir: Optional[Path] = None) -> None:
        self._vendor = vendor_dir or _vendor_dir()
        self._on_change: Optional[Callable[[Track], None]] = None
        self._error_callback: Optional[Callable[[str], None]] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._process: Optional[subprocess.Popen] = None

    def set_error_callback(self, callback: Callable[[str], None]) -> None:
        self._error_callback = callback

    def start(self, on_change: Callable[[Track], None]) -> None:
        self._on_change = on_change
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="MacOSReader"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._process:
            try:
                self._process.terminate()
            except OSError:
                pass
        if self._thread:
            self._thread.join(timeout=3.0)

    # ------------------------------------------------------------------

    def _fail(self, message: str) -> None:
        logger.error("MacOSReader: %s", message)
        if self._error_callback:
            self._error_callback(message)
        else:
            raise MacOSReaderError(message)

    def _run(self) -> None:
        run_pl = self._vendor / "run.pl"
        dylib  = self._vendor / "libMediaRemoteAdapter.dylib"

        for path, label in [(run_pl, "run.pl"), (dylib, "libMediaRemoteAdapter.dylib")]:
            if not path.exists():
                self._fail(
                    f"Couldn't detect what's playing on this Mac.\n\n"
                    f"Required file not found: {path}\n\n"
                    f"Reinstall TabAlong to restore the bundled helper files."
                )
                return

        try:
            self._process = subprocess.Popen(
                ["/usr/bin/perl", str(run_pl), str(dylib), "loop"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            self._fail(
                f"Couldn't detect what's playing on this Mac.\n\n"
                f"Failed to launch the media adapter: {exc}"
            )
            return

        got_output = threading.Event()
        last_track: Optional[Track] = None

        def read_lines() -> None:
            nonlocal last_track
            for raw in self._process.stdout:  # type: ignore[union-attr]
                if self._stop_event.is_set():
                    return
                got_output.set()
                track = _parse_event(raw)
                if track is None:
                    continue
                if last_track is None or track != last_track:
                    last_track = track
                    if self._on_change:
                        self._on_change(track)

        reader_thread = threading.Thread(target=read_lines, daemon=True)
        reader_thread.start()

        if not got_output.wait(timeout=_STARTUP_TIMEOUT):
            if not self._stop_event.is_set():
                self._fail(
                    "Couldn't detect what's playing on this Mac.\n\n"
                    f"The media adapter started but produced no output within "
                    f"{_STARTUP_TIMEOUT:.0f} seconds.\n\n"
                    "This can happen after a macOS update that breaks the private "
                    "MediaRemote framework.  Check for an updated version of TabAlong."
                )
            return

        reader_thread.join()

        if not self._stop_event.is_set():
            stderr = ""
            try:
                stderr = self._process.stderr.read() if self._process.stderr else ""
            except OSError:
                pass
            detail = f"\n\nAdapter output:\n{stderr.strip()}" if stderr.strip() else ""
            self._fail(
                "Couldn't detect what's playing on this Mac.\n\n"
                "The media adapter exited unexpectedly.  This usually means a macOS "
                "update broke the private MediaRemote framework it relies on.\n\n"
                "Check for a TabAlong update, or visit the project page for "
                "workarounds." + detail
            )
