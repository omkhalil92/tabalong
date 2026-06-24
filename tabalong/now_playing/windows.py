"""Windows now-playing reader via Windows.Media.Control (WinRT).

Requires the `winsdk` package (pip install winsdk).  The reader subscribes to
CurrentSessionChanged and MediaPropertiesChanged events so it reacts immediately
rather than polling.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Callable, Optional

from .base import Track

logger = logging.getLogger(__name__)


class WindowsReader:
    def __init__(self) -> None:
        self._on_change: Optional[Callable[[Track], None]] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def start(self, on_change: Callable[[Track], None]) -> None:
        self._on_change = on_change
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._thread_main, daemon=True, name="WindowsReader"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._loop:
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout=3.0)

    # ------------------------------------------------------------------

    def _thread_main(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._async_main())
        except Exception:
            logger.exception("WindowsReader async loop crashed")
        finally:
            self._loop.close()

    async def _async_main(self) -> None:
        try:
            from winsdk.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as Manager,
            )
        except ImportError:
            logger.error(
                "winsdk not installed — install it with: pip install winsdk\n"
                "Windows now-playing detection will not work without it."
            )
            return

        manager = await Manager.request_async()
        last_track: Optional[Track] = None

        state: dict = {"session": manager.get_current_session()}

        async def read_track() -> Optional[Track]:
            session = state["session"]
            if not session:
                return None
            try:
                props = await session.try_get_media_properties_async()
            except Exception:
                return None
            if not props or not props.title:
                return None
            return Track(
                title=props.title,
                artist=props.artist or "",
                album=props.album_title or None,
                source_app=session.source_app_user_model_id or None,
            )

        async def notify_if_changed() -> None:
            nonlocal last_track
            track = await read_track()
            if track and (last_track is None or track != last_track):
                last_track = track
                if self._on_change:
                    self._on_change(track)

        def _subscribe_session(session) -> None:
            if session:
                try:
                    session.media_properties_changed += on_props_changed
                except Exception:
                    pass

        def on_session_changed(sender, _args) -> None:
            new_session = sender.get_current_session()
            state["session"] = new_session
            _subscribe_session(new_session)
            asyncio.run_coroutine_threadsafe(notify_if_changed(), self._loop)

        def on_props_changed(_sender, _args) -> None:
            asyncio.run_coroutine_threadsafe(notify_if_changed(), self._loop)

        manager.current_session_changed += on_session_changed
        _subscribe_session(state["session"])

        # Fire once immediately to catch the track that's already playing.
        await notify_if_changed()

        # Poll every 3s as a fallback — catches players that don't fire events.
        _poll_counter = 0
        while not self._stop_event.is_set():
            await asyncio.sleep(1.0)
            _poll_counter += 1
            if _poll_counter % 3 == 0:
                await notify_if_changed()
