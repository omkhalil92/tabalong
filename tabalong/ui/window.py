"""pywebview window wrapper.

Responsibilities:
- Create and own the single app window.
- Expose `navigate(url)` safe to call from any thread.
- Inject a thin status bar into each loaded page so the user always sees
  what TabAlong has detected without needing a separate panel.
"""
from __future__ import annotations

import logging
import threading
from typing import Optional

logger = logging.getLogger(__name__)

UG_HOME = "https://www.ultimate-guitar.com"

# Injected after each page load — a fixed bottom bar showing detection status.
_STATUS_BAR_JS = """
(function() {{
    var BAR_ID = 'tabalong-bar';
    var existing = document.getElementById(BAR_ID);
    if (existing) {{ existing.remove(); }}
    var bar = document.createElement('div');
    bar.id = BAR_ID;
    bar.style.cssText = [
        'position:fixed',
        'bottom:0',
        'left:0',
        'right:0',
        'height:26px',
        'background:#1a1a2e',
        'color:#c8c8d4',
        'font-size:11px',
        'font-family:system-ui,-apple-system,sans-serif',
        'display:flex',
        'align-items:center',
        'padding:0 12px',
        'z-index:2147483647',
        'gap:10px',
        'border-top:1px solid #333',
        'box-sizing:border-box',
    ].join(';');
    bar.innerHTML = '<span style="opacity:.6">TabAlong</span><span>{status}</span>';
    document.body.appendChild(bar);
    // Push page content up so bar doesn't overlap the last line.
    document.body.style.paddingBottom = '26px';
}})();
"""


class AppWindow:
    """Thin wrapper around a pywebview window."""

    def __init__(self) -> None:
        self._window = None  # set in create()
        self._status = "Starting…"
        self._status_lock = threading.Lock()

    def create(self) -> None:
        """Create the pywebview window (must be called before start())."""
        import webview  # pywebview

        self._window = webview.create_window(
            title="TabAlong",
            url=UG_HOME,
            width=1280,
            height=840,
            min_size=(800, 600),
            text_select=True,
        )
        self._window.events.loaded += self._on_loaded

    def start(self, on_ready: Optional[callable] = None) -> None:
        """Block until the window is closed (call from main thread)."""
        import webview

        webview.start(func=on_ready, debug=False)

    # ------------------------------------------------------------------

    def navigate(self, url: str) -> None:
        """Load a new URL.  Safe to call from any thread."""
        if self._window:
            self._window.load_url(url)

    def set_status(self, message: str) -> None:
        """Update the injected status bar text.  Safe to call from any thread."""
        with self._status_lock:
            self._status = message
        if self._window:
            escaped = message.replace("'", "\\'").replace("\n", " ")
            self._window.evaluate_js(
                f"(function(){{"
                f"  var b=document.getElementById('tabalong-bar');"
                f"  if(b){{var spans=b.querySelectorAll('span');if(spans[1])spans[1].textContent='{escaped}';}}"
                f"}})();"
            )
        self._update_title(message)

    # ------------------------------------------------------------------

    def _on_loaded(self) -> None:
        with self._status_lock:
            status = self._status
        escaped = status.replace("'", "\\'").replace("\n", " ")
        js = _STATUS_BAR_JS.format(status=escaped)
        if self._window:
            self._window.evaluate_js(js)

    def _update_title(self, status: str) -> None:
        if self._window:
            try:
                self._window.title = f"TabAlong — {status}"
            except Exception:
                pass  # title updates are best-effort; some backends don't support it
