"""The main track-change loop: debounce → normalize → resolve → navigate.

Keeps the rest of the app decoupled from pywebview: `AppLoop` calls
`navigate_fn` and `status_fn` callbacks so it can be tested without a window.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

from .normalizer import build_query
from .now_playing.base import Track
from .prefs import Prefs
from .resolver import resolve, search_url

logger = logging.getLogger(__name__)

DEBOUNCE_SECONDS = 2.5


class AppLoop:
    """Wires a NowPlayingReader to the resolver and drives the UI callbacks.

    Parameters
    ----------
    navigate_fn:
        Called with a URL to load.  Must be safe to call from any thread.
    status_fn:
        Called with a human-readable status string (shown in the UI).
    prefs:
        Live prefs object; read on each resolution so changes take effect
        immediately without restarting.
    """

    def __init__(
        self,
        navigate_fn: Callable[[str], None],
        status_fn: Callable[[str], None],
        prefs: Prefs,
        debounce: float = DEBOUNCE_SECONDS,
        smart_navigate_fn: Optional[Callable] = None,
        notify_fn: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self._navigate = navigate_fn
        self._set_status = status_fn
        self._prefs = prefs
        self._debounce = debounce
        self._smart_navigate = smart_navigate_fn
        self._notify = notify_fn

        self._paused = False
        self._last_track: Optional[Track] = None
        self._pending_timer: Optional[threading.Timer] = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public control surface
    # ------------------------------------------------------------------

    @property
    def paused(self) -> bool:
        return self._paused

    @paused.setter
    def paused(self, value: bool) -> None:
        self._paused = value
        if value:
            self._set_status("Paused — TabAlong is not following")
            self._cancel_pending()

    def find_tab_for_current(self) -> None:
        """Resolve and navigate immediately — bypasses mode check (user-initiated)."""
        with self._lock:
            track = self._last_track
        if track:
            self._do_resolve(track, force_navigate=True)

    # ------------------------------------------------------------------
    # Track-change handler (called by NowPlayingReader from its thread)
    # ------------------------------------------------------------------

    def on_track_change(self, track: Track) -> None:
        with self._lock:
            if track == self._last_track:
                return  # same song (pause/resume/seek), ignore
            self._last_track = track
            self._cancel_pending()

            if self._paused:
                self._set_status(f"Detected (paused): {track.display()}")
                return

            self._set_status(f"Detected: {track.display()} — searching…")

            timer = threading.Timer(self._debounce, self._do_resolve, args=(track,))
            timer.daemon = True
            timer.start()
            self._pending_timer = timer

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _cancel_pending(self) -> None:
        if self._pending_timer:
            self._pending_timer.cancel()
            self._pending_timer = None

    def _do_resolve(self, track: Track, force_navigate: bool = False) -> None:
        from .license import check_license

        query = build_query(track)
        logger.info("Resolving: %r → query %r", track.display(), query)
        self._set_status(f"Looking up: {track.display()}…")

        lic = check_license()

        if self._prefs.mode == "follow" or force_navigate:
            if not lic.is_pro:
                # Free tier: open the search results page.
                url = search_url(query)
                if self._prefs.use_webview:
                    self._navigate(url)
                else:
                    import webbrowser
                    webbrowser.open(url)

            elif self._prefs.use_webview and self._smart_navigate:
                # Pro + webview: load the search page in-app so UG gets the
                # page view, then JS-extract the best tab and jump to it.
                self._smart_navigate(
                    search_url(query),
                    self._prefs.preference_chain,
                    self._prefs.min_votes,
                    track.artist,
                    track.title,
                )
                if self._notify:
                    self._notify("TabAlong", f"Found tab for {track.display()}")

            elif self._prefs.use_webview:
                # Pro + webview with no smart_navigate wired (tests / fallback).
                try:
                    url = resolve(
                        query,
                        preference_chain=self._prefs.preference_chain,
                        min_votes=self._prefs.min_votes,
                    )
                except Exception:
                    logger.exception("Resolver raised unexpectedly")
                    url = search_url(query)
                self._navigate(url)

            else:
                # Pro + browser: HTTP resolve then open in default browser.
                import webbrowser
                try:
                    url = resolve(
                        query,
                        preference_chain=self._prefs.preference_chain,
                        min_votes=self._prefs.min_votes,
                    )
                except Exception:
                    logger.exception("Resolver raised unexpectedly")
                    url = search_url(query)
                webbrowser.open(url)

        self._set_status(f"Now: {track.display()}")
