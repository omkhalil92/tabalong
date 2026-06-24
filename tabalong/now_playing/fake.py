"""Scripted reader that emits preset track changes — used during development
and in tests so the full pipeline can be exercised without OS integration."""
from __future__ import annotations

import threading
from typing import Callable, Optional

from .base import Track

DEMO_TRACKS: list[Track] = [
    Track("Wonderwall", "Oasis"),
    Track("Hotel California (Remastered 2013)", "Eagles"),
    Track("Bohemian Rhapsody - Live Aid", "Queen"),
    Track("Stairway to Heaven [2012 Remaster]", "Led Zeppelin"),
    Track("Wish You Were Here - 2011 Remastered Version", "Pink Floyd"),
    Track("Sweet Home Chicago (feat. Eric Clapton)", "Robert Johnson"),
    Track("Nothing Else Matters - Remastered", "Metallica"),
]


class FakeReader:
    """Emits scripted track changes at a fixed interval.

    Parameters
    ----------
    tracks:
        Ordered list of tracks to emit. Defaults to DEMO_TRACKS.
    interval:
        Seconds to wait between emitting each track.
    loop:
        When True, cycle through the list indefinitely.
    """

    def __init__(
        self,
        tracks: list[Track] | None = None,
        interval: float = 5.0,
        loop: bool = False,
    ) -> None:
        self._tracks = tracks if tracks is not None else DEMO_TRACKS
        self._interval = interval
        self._loop = loop
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    def start(self, on_change: Callable[[Track], None]) -> None:
        self._stop_event.clear()

        def run() -> None:
            while not self._stop_event.is_set():
                for track in self._tracks:
                    if self._stop_event.is_set():
                        return
                    on_change(track)
                    self._stop_event.wait(self._interval)
                if not self._loop:
                    break

        self._thread = threading.Thread(target=run, daemon=True, name="FakeReader")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)
