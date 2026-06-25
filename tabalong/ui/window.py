"""pywebview window wrapper."""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Optional

from platformdirs import user_data_dir

logger = logging.getLogger(__name__)

UG_HOME = "https://www.ultimate-guitar.com"

_STORAGE_DIR = Path(user_data_dir("TabAlong", appauthor=False)) / "webdata"

_STATUS_BAR_JS = """
(function() {{
    var BAR_ID = 'tabalong-bar';
    var existing = document.getElementById(BAR_ID);
    if (existing) {{ existing.remove(); }}
    var bar = document.createElement('div');
    bar.id = BAR_ID;
    bar.style.cssText = [
        'position:fixed','bottom:0','left:0','right:0','height:26px',
        'background:#1a1a2e','color:#c8c8d4','font-size:11px',
        'font-family:system-ui,-apple-system,sans-serif',
        'display:flex','align-items:center','padding:0 12px',
        'z-index:2147483647','gap:10px','border-top:1px solid #333',
        'box-sizing:border-box',
    ].join(';');
    bar.innerHTML = '<span style="opacity:.6">TabAlong</span><span>{status}</span>{upsell}';
    document.body.appendChild(bar);
    document.body.style.paddingBottom = '26px';
}})();
"""

# Safari 17 UA — makes OAuth providers (Google, Apple, Facebook) treat us like
# a real browser instead of rejecting the embedded WKWebView.
_SAFARI_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/17.6 Safari/605.1.15"
)

# Intercept OAuth popups — both window.open() and <a> link clicks.
_POPUP_INTERCEPT_JS = """
(function() {
    if (window.__tabalong_patched) return;
    window.__tabalong_patched = true;

    var OAUTH = [
        'accounts.google.com',
        'appleid.apple.com',
        'facebook.com/login',
        'facebook.com/dialog',
        'facebook.com/oauth',
        'id.openpass.com',
        '/auth/google','/auth/facebook','/auth/apple',
        'openid-connect','oauth2/auth',
    ];

    function isOAuth(url) {
        return url && typeof url === 'string' &&
               OAUTH.some(function(d){ return url.indexOf(d) !== -1; });
    }

    function sendToApi(url) {
        if (window.pywebview && window.pywebview.api) {
            window.pywebview.api.open_oauth_popup(url);
            return true;
        }
        return false;
    }

    // Intercept window.open()
    var _orig = window.open;
    window.open = function(url, target, features) {
        if (isOAuth(url) && sendToApi(url)) {
            return {closed:false,close:function(){},postMessage:function(){}};
        }
        return _orig ? _orig.call(this, url, target, features) : null;
    };

    // Intercept <a href> clicks for OAuth links
    document.addEventListener('click', function(e) {
        var a = e.target.closest('a[href]');
        if (!a) return;
        var href = a.getAttribute('href') || '';
        if (isOAuth(href) && sendToApi(href)) {
            e.preventDefault();
            e.stopPropagation();
        }
    }, true);
})();
"""


class _WindowAPI:
    """JS-callable API exposed via pywebview's js_api bridge."""

    def __init__(self, owner: "AppWindow") -> None:
        self._owner = owner

    def open_oauth_popup(self, url: str) -> None:
        """Open an OAuth popup as a child pywebview window.

        Both the main window and the popup share the same webdata storage, so
        the session cookie the OAuth provider sets is visible to both.  When
        the popup navigates back to ultimate-guitar.com we close it and reload
        the main window.
        """
        import webview

        try:
            popup = webview.create_window(
                title="Sign In",
                url=url,
                width=500,
                height=660,
                resizable=True,
            )
        except Exception:
            logger.exception("Could not create OAuth popup window")
            return

        def _on_popup_loaded() -> None:
            try:
                current = popup.get_current_url() or ""
            except Exception:
                current = ""
            if "ultimate-guitar.com" in current and "google" not in current:
                # OAuth finished — close popup, refresh main window.
                try:
                    popup.destroy()
                except Exception:
                    pass
                try:
                    main_url = self._owner._window.get_current_url() or UG_HOME
                    self._owner._window.load_url(main_url)
                except Exception:
                    pass

        popup.events.loaded += _on_popup_loaded


class AppWindow:
    """Thin wrapper around a pywebview window."""

    def __init__(self) -> None:
        self._window = None
        self._api = _WindowAPI(self)
        self._status = "Starting…"
        self._status_lock = threading.Lock()

    def create(self) -> None:
        import webview

        self._window = webview.create_window(
            title="TabAlong",
            url=UG_HOME,
            width=1280,
            height=840,
            min_size=(800, 600),
            text_select=True,
            js_api=self._api,
        )
        self._window.events.loaded += self._on_loaded

    def start(self, on_ready: Optional[callable] = None) -> None:
        import webview

        _STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        webview.start(
            func=on_ready,
            debug=False,
            private_mode=False,          # persist cookies / localStorage
            storage_path=str(_STORAGE_DIR),
            user_agent=_SAFARI_UA,       # bypass OAuth embedded-browser blocks
        )

    # ------------------------------------------------------------------

    # JS that pulls the slimmed result list straight from UG's page state.
    _EXTRACT_JS = """
    (function(){
        try{
            var r = window.UGAPP.store.page.data.results || [];
            var slim = r.map(function(x){
                return {
                    type: x.type || x.marketing_type || '',
                    votes: x.votes || 0,
                    rating: x.rating || 0,
                    tab_url: x.tab_url || '',
                    song_name: x.song_name || '',
                    artist_name: x.artist_name || ''
                };
            });
            return JSON.stringify(slim);
        }catch(e){ return null; }
    })()
    """

    def smart_navigate(
        self,
        search_url: str,
        preference_chain: list,
        min_votes: int,
        artist: str = "",
        title: str = "",
    ) -> None:
        """Pro mode: load UG search page, read its result data via JS, jump to best tab.

        UG serves the page (and its ads) normally; we just automate picking the
        top result — same as a browser extension.  Data lives in the page's
        window.UGAPP.store.page.data.results JS state.
        """
        import json as _json
        import threading as _threading
        from ..resolver import rank_results

        _fired = [False]

        def _on_search_loaded() -> None:
            if _fired[0]:
                return
            _fired[0] = True
            try:
                self._window.events.loaded -= _on_search_loaded
            except Exception:
                pass
            # Run the extraction off the event thread so we can retry with
            # short sleeps if UGAPP isn't populated the instant load fires.
            _threading.Thread(target=_extract_and_go, daemon=True).start()

        def _extract_and_go() -> None:
            import time as _time
            for attempt in range(6):  # ~3s of retries
                try:
                    raw = self._window.evaluate_js(self._EXTRACT_JS)
                except Exception:
                    raw = None
                if raw:
                    try:
                        results = _json.loads(raw)
                    except Exception:
                        results = None
                    if results:
                        tab = rank_results(
                            results, preference_chain, min_votes,
                            artist=artist, title=title,
                        )
                        if tab and tab.url:
                            logger.info("smart_navigate → %s", tab)
                            self._window.load_url(tab.url)
                            return
                        else:
                            logger.info("smart_navigate: no tab matched chain — staying on search")
                            return
                _time.sleep(0.5)
            logger.info("smart_navigate: results never appeared — staying on search page")

        self._window.events.loaded += _on_search_loaded
        self._window.load_url(search_url)

    def navigate(self, url: str) -> None:
        if self._window:
            self._window.load_url(url)

    def set_status(self, message: str) -> None:
        with self._status_lock:
            self._status = message
        if self._window:
            escaped = message.replace("'", "\\'").replace("\n", " ")
            self._window.evaluate_js(
                f"(function(){{"
                f"  var b=document.getElementById('tabalong-bar');"
                f"  if(b){{var s=b.querySelectorAll('span');if(s[1])s[1].textContent='{escaped}';}}"
                f"}})();"
            )
        self._update_title(message)

    # ------------------------------------------------------------------

    def set_is_pro(self, is_pro: bool) -> None:
        self._is_pro = is_pro

    def _upsell_html(self) -> str:
        if getattr(self, "_is_pro", False):
            return ""
        return (
            '<a href="https://pumpkinbreaded.gumroad.com/l/tabalong" '
            'style="margin-left:auto;color:#a78bfa;font-size:10px;'
            'text-decoration:none;white-space:nowrap;opacity:.85;" '
            'target="_blank">Pro: auto-pick the best tab → $9</a>'
        )

    def _on_loaded(self) -> None:
        with self._status_lock:
            status = self._status
        escaped = status.replace("'", "\\'").replace("\n", " ")
        upsell = self._upsell_html()
        js = _STATUS_BAR_JS.format(status=escaped, upsell=upsell) + _POPUP_INTERCEPT_JS
        if self._window:
            self._window.evaluate_js(js)

    def _update_title(self, status: str) -> None:
        if self._window:
            try:
                self._window.title = f"TabAlong — {status}"
            except Exception:
                pass
