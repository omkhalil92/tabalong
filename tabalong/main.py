"""TabAlong entry point.

Thread model
────────────
Main thread   → pywebview event loop (webview.start blocks here).
               TrayIcon is also *created* here (NSStatusItem needs main thread).
on_ready cb   → (non-main thread) wires the loop, starts reader, activates tray.
NowPlayingReader → daemon thread.
"""
from __future__ import annotations

import logging
import platform
import threading

from .loop import AppLoop
from .prefs import Prefs
from .ui.tray import TrayIcon
from .ui.window import AppWindow

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


def _make_reader(prefs: Prefs):
    system = platform.system()
    if system == "Windows":
        from .now_playing.windows import WindowsReader
        return WindowsReader()
    if system == "Darwin":
        from .now_playing.macos import MacOSReader
        return MacOSReader()
    logger.warning("No native reader for %s — using FakeReader", system)
    from .now_playing.fake import FakeReader
    return FakeReader()


def main() -> None:
    prefs = Prefs()
    window = AppWindow()
    window.create()

    loop_ref: list[AppLoop] = []

    def open_prefs() -> None:
        # On macOS the tray menu callback runs on the main thread; calling
        # pywebview.create_window() synchronously from there deadlocks the
        # cocoa loop.  Dispatch to a background thread so creation works.
        logger.info("Opening preferences window")

        def _open() -> None:
            try:
                from .ui.prefs_window import open_prefs_window
                open_prefs_window(prefs, on_save=lambda _: logger.info("Preferences saved"))
            except Exception:
                logger.exception("Failed to open preferences window")

        threading.Thread(target=_open, daemon=True, name="PrefsWindow").start()

    def quit_app() -> None:
        try:
            import webview
            if webview.windows:
                webview.windows[0].destroy()
        except Exception:
            pass

    def toggle_pause() -> None:
        if loop_ref:
            loop_ref[0].paused = not loop_ref[0].paused

    # ── Create tray on the main thread ────────────────────────────────────
    # On macOS, pystray.Icon() creates an NSStatusItem which requires the
    # main thread.  We do it here, before webview.start() takes over.
    tray = TrayIcon(
        on_quit=quit_app,
        on_find_tab=lambda: loop_ref[0].find_tab_for_current() if loop_ref else None,
        on_toggle_pause=toggle_pause,
        on_open_prefs=open_prefs,
    )

    def on_ready() -> None:
        from .license import check_license
        lic = check_license()
        window.set_is_pro(lic.is_pro)

        reader = _make_reader(prefs)
        loop = AppLoop(
            navigate_fn=window.navigate,
            status_fn=window.set_status,
            prefs=prefs,
            smart_navigate_fn=window.smart_navigate,
        )
        loop_ref.append(loop)

        if platform.system() == "Darwin" and hasattr(reader, "set_error_callback"):
            def on_macos_error(msg: str) -> None:
                window.set_status(f"Error: {msg.splitlines()[0]}")
                logger.error("macOS reader error:\n%s", msg)
            reader.set_error_callback(on_macos_error)

        # macOS: activates detached into webview's NSApp loop.
        # Windows: spawns the Win32 tray thread.
        tray.start()

        window.set_status("Waiting for a track to start…")

        threading.Thread(
            target=reader.start,
            args=(loop.on_track_change,),
            daemon=True,
            name="NowPlayingReader",
        ).start()

    window.start(on_ready=on_ready)


if __name__ == "__main__":
    main()
