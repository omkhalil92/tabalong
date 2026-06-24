"""Windows now-playing reader via WinRT (winrt package).

Uses the winrt Python bindings to read System Media Transport Controls —
works with Spotify, Apple Music, YouTube Music, and any SMTC-aware player.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Callable, Optional

from .base import Track

logger = logging.getLogger(__name__)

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
            target=self._run, daemon=True, name="WindowsReader"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=3.0)

    def _run(self) -> None:
        try:
            asyncio.run(self._async_loop())
        except Exception:
            logger.exception("WindowsReader loop crashed")

    async def _async_loop(self) -> None:
        try:
            from winrt.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as Manager,
            )
        except ImportError:
            logger.error(
                "winrt not installed — Windows now-playing detection disabled.\n"
                "Install with: pip install winrt-Windows.Media.Control"
            )
            return

        last_track: Optional[Track] = None

        while not self._stop_event.is_set():
            try:
                manager = await Manager.request_async()
                session = manager.get_current_session()
                if session:
                    props = await session.try_get_media_properties_async()
                    if props and props.title:
                        track = Track(title=props.title, artist=props.artist or "")
                        if track != last_track:
                            last_track = track
                            if self._on_change:
                                self._on_change(track)
            except Exception:
                logger.debug("SMTC read failed", exc_info=True)

            await asyncio.sleep(POLL_INTERVAL)
