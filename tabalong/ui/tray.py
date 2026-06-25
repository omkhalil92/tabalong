"""System-tray / menu-bar icon.

macOS threading contract
────────────────────────
NSStatusItem must be created on the main thread.  main.py creates TrayIcon()
before webview.start() takes over the main thread, so __init__ runs there.
start() is called later from the on_ready thread and only calls run_detached(),
which is thread-safe (it just signals readiness into pywebview's NSApp loop).

Windows
───────
pystray runs in a daemon thread as usual.
"""
from __future__ import annotations

import logging
import platform
import threading
from typing import Callable, Optional

logger = logging.getLogger(__name__)


def _make_icon_image(size: int = 64) -> "Image.Image":
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (size, size), (26, 26, 46, 255))
    draw = ImageDraw.Draw(img)
    margin = size // 8
    # Strings
    for y in [size // 3, size // 2, 2 * size // 3]:
        draw.line([(margin, y), (size - margin, y)], fill=(100, 180, 255, 220), width=2)
    # Dot
    cx, cy, r = size * 2 // 3, size // 3, size // 10
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(100, 180, 255, 255))
    return img


class TrayIcon:
    def __init__(
        self,
        on_quit: Callable[[], None],
        on_find_tab: Callable[[], None],
        on_toggle_pause: Callable[[], None],
        on_open_prefs: Optional[Callable[[], None]] = None,
    ) -> None:
        self._on_quit = on_quit
        self._on_find_tab = on_find_tab
        self._on_toggle_pause = on_toggle_pause
        self._on_open_prefs = on_open_prefs
        self._icon = None
        self._paused = False
        self._current_song = ""

        # On macOS the NSStatusItem must be created on the main thread.
        # main.py constructs TrayIcon before webview.start(), so we are
        # still on the main thread here.
        if platform.system() == "Darwin":
            self._create_icon()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self) -> None:
        if platform.system() == "Darwin":
            # Icon already exists; hook it into pywebview's NSApp event loop.
            if self._icon:
                self._icon.run_detached()
        else:
            threading.Thread(target=self._run_windows, daemon=True, name="TrayIcon").start()

    def update_status(self, message: str) -> None:
        self._current_song = message
        if self._icon:
            self._icon.title = f"TabAlong: {message}"

    def notify(self, title: str, message: str) -> None:
        """Show an OS notification."""
        try:
            if platform.system() == "Darwin":
                import subprocess
                subprocess.Popen(
                    ["osascript", "-e",
                     f'display notification "{message}" with title "{title}"'],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            elif platform.system() == "Windows" and self._icon:
                self._icon.notify(message, title)
        except Exception:
            logger.debug("Notification failed", exc_info=True)

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self._rebuild_menu()

    # ------------------------------------------------------------------

    def _create_icon(self) -> None:
        try:
            import pystray
        except ImportError:
            logger.warning("pystray not installed — menu bar icon unavailable")
            return
        image = _make_icon_image()
        self._icon = pystray.Icon(
            name="TabAlong",
            icon=image,
            title="TabAlong",
            menu=self._build_menu(),
        )

    def _run_windows(self) -> None:
        """Windows path: create icon and run its Win32 loop in this thread."""
        self._create_icon()
        if self._icon:
            self._icon.run()

    def _toggle_startup(self) -> None:
        from ..startup import is_enabled, set_enabled
        set_enabled(not is_enabled())
        self._rebuild_menu()

    def _build_menu(self) -> "pystray.Menu":
        import pystray
        from ..startup import is_enabled

        pause_label = "Resume" if self._paused else "Pause"
        startup_label = "✓ Launch at Login" if is_enabled() else "Launch at Login"
        items = [
            pystray.MenuItem("TabAlong", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Find Tab Now", lambda _: self._on_find_tab()),
            pystray.MenuItem(pause_label, lambda _: self._on_toggle_pause()),
        ]
        if self._on_open_prefs:
            items.append(pystray.MenuItem("Preferences…", lambda _: self._on_open_prefs()))
        items += [
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(startup_label, lambda _: self._toggle_startup()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda _: self._do_quit()),
        ]
        return pystray.Menu(*items)

    def _rebuild_menu(self) -> None:
        if self._icon:
            self._icon.menu = self._build_menu()

    def _do_quit(self) -> None:
        if self._icon:
            self._icon.stop()
        self._on_quit()
