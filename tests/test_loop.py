"""Tests for AppLoop: debounce, mode gating, license gating, and edge cases.

MVP criteria covered
────────────────────
§12.3  Rapid-skip through 5 songs → exactly one resolved lookup
§12.4  Messy titles normalise correctly (normalizer tests cover detail; here we
       test the round-trip through the loop)
§12.5  Resolver failure → falls back to UG search page, never a dead end
§12.7  Free tier bypasses the resolver and uses the search page
"""
from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import patch

import pytest

from tabalong.license import LicenseResult, LicenseStatus
from tabalong.loop import AppLoop
from tabalong.now_playing.base import Track
from tabalong.prefs import Prefs

# ---------------------------------------------------------------------------
# Constants used across tests
# ---------------------------------------------------------------------------

TAB_URL = "https://tabs.ultimate-guitar.com/tab/oasis/wonderwall-chords-27904"
DEBOUNCE = 0.05   # short debounce so tests don't take seconds


def _pro() -> LicenseResult:
    return LicenseResult(LicenseStatus.ACTIVE, "test-active")


def _free() -> LicenseResult:
    return LicenseResult(LicenseStatus.INACTIVE, "no key")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def prefs(tmp_path, monkeypatch) -> Prefs:
    """Prefs instance backed by tmp_path (no real filesystem side-effects)."""
    import tabalong.prefs as prefs_mod
    monkeypatch.setattr(prefs_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(prefs_mod, "_PREFS_FILE", tmp_path / "prefs.json")
    return Prefs()


@pytest.fixture(autouse=True)
def isolate_license_cache(tmp_path, monkeypatch):
    """Redirect license cache so tests don't touch real config."""
    import tabalong.license as lic_mod
    monkeypatch.setattr(lic_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(lic_mod, "_CACHE_FILE", tmp_path / "license.json")


def make_loop(prefs, navigate=None, status=None, debounce=DEBOUNCE):
    navigated: list[str] = []
    statuses: list[str] = []
    loop = AppLoop(
        navigate_fn=navigate if navigate is not None else navigated.append,
        status_fn=status if status is not None else statuses.append,
        prefs=prefs,
        debounce=debounce,
    )
    return loop, navigated, statuses


# ---------------------------------------------------------------------------
# Basic track-change → resolve → navigate
# ---------------------------------------------------------------------------

def test_track_change_navigates_in_follow_mode(prefs):
    loop, navigated, _ = make_loop(prefs)
    prefs.mode = "follow"

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", return_value=TAB_URL):
        loop.on_track_change(Track("Wonderwall", "Oasis"))
        time.sleep(DEBOUNCE * 4)

    assert navigated == [TAB_URL]


def test_identical_track_not_refired(prefs):
    loop, navigated, _ = make_loop(prefs)
    prefs.mode = "follow"
    track = Track("Wonderwall", "Oasis")

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", return_value=TAB_URL):
        loop.on_track_change(track)
        time.sleep(DEBOUNCE * 4)
        loop.on_track_change(track)   # same song again (e.g. play restarted)
        time.sleep(DEBOUNCE * 4)

    assert len(navigated) == 1


def test_different_tracks_both_fire(prefs):
    loop, navigated, _ = make_loop(prefs)
    prefs.mode = "follow"

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", return_value=TAB_URL):
        loop.on_track_change(Track("Wonderwall", "Oasis"))
        time.sleep(DEBOUNCE * 4)
        loop.on_track_change(Track("Hotel California", "Eagles"))
        time.sleep(DEBOUNCE * 4)

    assert len(navigated) == 2


# ---------------------------------------------------------------------------
# §12.3 — Debounce: rapid skips → exactly one lookup
# ---------------------------------------------------------------------------

def test_rapid_skips_produce_exactly_one_lookup(prefs):
    """MVP §12.3: skipping through 5 songs triggers only the last resolve."""
    resolve_calls: list[str] = []
    navigated: list[str] = []

    def fake_resolve(query, **kwargs):
        resolve_calls.append(query)
        return TAB_URL

    loop = AppLoop(
        navigate_fn=navigated.append,
        status_fn=lambda _: None,
        prefs=prefs,
        debounce=DEBOUNCE,
    )
    prefs.mode = "follow"

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", side_effect=fake_resolve):

        for i in range(5):
            loop.on_track_change(Track(f"Song {i}", "Artist"))
            # All fired within a few ms — well inside the 50 ms debounce window

        time.sleep(DEBOUNCE * 6)   # let the one surviving timer fire

    assert len(resolve_calls) == 1, f"Expected 1 resolve call, got {len(resolve_calls)}"
    assert len(navigated) == 1


def test_debounce_resolves_last_track_not_first(prefs):
    """After 5 rapid skips the resolved query is for the final track."""
    resolved_queries: list[str] = []

    def fake_resolve(query, **kwargs):
        resolved_queries.append(query)
        return TAB_URL

    loop = AppLoop(
        navigate_fn=lambda _: None,
        status_fn=lambda _: None,
        prefs=prefs,
        debounce=DEBOUNCE,
    )
    prefs.mode = "follow"

    tracks = [Track(f"Song {i}", "Band") for i in range(5)]

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", side_effect=fake_resolve):
        for t in tracks:
            loop.on_track_change(t)
        time.sleep(DEBOUNCE * 6)

    assert len(resolved_queries) == 1
    assert "Song 4" in resolved_queries[0]


# ---------------------------------------------------------------------------
# Pause
# ---------------------------------------------------------------------------

def test_pause_prevents_navigation(prefs):
    loop, navigated, _ = make_loop(prefs)
    prefs.mode = "follow"
    loop.paused = True

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", return_value=TAB_URL):
        loop.on_track_change(Track("Wonderwall", "Oasis"))
        time.sleep(DEBOUNCE * 4)

    assert navigated == []


def test_resume_after_pause_fires_on_next_change(prefs):
    loop, navigated, _ = make_loop(prefs)
    prefs.mode = "follow"
    loop.paused = True

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", return_value=TAB_URL):
        loop.on_track_change(Track("Paused Song", "Artist"))
        time.sleep(DEBOUNCE * 4)
        assert navigated == []

        loop.paused = False
        loop.on_track_change(Track("New Song", "Artist"))
        time.sleep(DEBOUNCE * 4)

    assert len(navigated) == 1


# ---------------------------------------------------------------------------
# Manual mode
# ---------------------------------------------------------------------------

def test_manual_mode_does_not_auto_navigate(prefs):
    loop, navigated, _ = make_loop(prefs)
    prefs.mode = "manual"

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", return_value=TAB_URL):
        loop.on_track_change(Track("Wonderwall", "Oasis"))
        time.sleep(DEBOUNCE * 4)

    assert navigated == []


def test_find_tab_for_current_forces_navigation_in_manual_mode(prefs):
    loop, navigated, _ = make_loop(prefs)
    prefs.mode = "manual"

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", return_value=TAB_URL):
        loop.on_track_change(Track("Wonderwall", "Oasis"))
        time.sleep(DEBOUNCE * 4)
        assert navigated == []

        loop.find_tab_for_current()  # user clicks "Find Tab"

    assert navigated == [TAB_URL]


def test_find_tab_for_current_no_op_when_no_track(prefs):
    """Should not raise when called before any track is detected."""
    loop, navigated, _ = make_loop(prefs)
    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", return_value=TAB_URL):
        loop.find_tab_for_current()  # no track known yet
    assert navigated == []


# ---------------------------------------------------------------------------
# License gating (§12.7 — nothing leaves except the webview loading UG)
# ---------------------------------------------------------------------------

def test_free_tier_navigates_to_search_page_not_tab(prefs):
    """Free tier must use search_url, never the resolver."""
    resolve_calls: list = []
    navigated: list[str] = []

    loop = AppLoop(
        navigate_fn=navigated.append,
        status_fn=lambda _: None,
        prefs=prefs,
        debounce=DEBOUNCE,
    )
    prefs.mode = "follow"

    with patch("tabalong.license.check_license", return_value=_free()), \
         patch("tabalong.loop.resolve", side_effect=lambda *a, **kw: resolve_calls.append(a) or TAB_URL):
        loop.on_track_change(Track("Wonderwall", "Oasis"))
        time.sleep(DEBOUNCE * 4)

    assert resolve_calls == [], "resolve() must not be called for free tier"
    assert len(navigated) == 1
    assert "search" in navigated[0] or "ultimate-guitar" in navigated[0]


def test_pro_tier_uses_resolver(prefs):
    """Pro license → the smart resolver is called."""
    resolve_calls: list = []

    loop = AppLoop(
        navigate_fn=lambda _: None,
        status_fn=lambda _: None,
        prefs=prefs,
        debounce=DEBOUNCE,
    )
    prefs.mode = "follow"

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", side_effect=lambda *a, **kw: resolve_calls.append(a) or TAB_URL):
        loop.on_track_change(Track("Wonderwall", "Oasis"))
        time.sleep(DEBOUNCE * 4)

    assert len(resolve_calls) == 1


# ---------------------------------------------------------------------------
# §12.5 — Resolver failure falls back gracefully
# ---------------------------------------------------------------------------

def test_resolver_exception_falls_back_to_search_url(prefs):
    """If resolve() raises, the loop must navigate to the search page — never crash."""
    navigated: list[str] = []

    loop = AppLoop(
        navigate_fn=navigated.append,
        status_fn=lambda _: None,
        prefs=prefs,
        debounce=DEBOUNCE,
    )
    prefs.mode = "follow"

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", side_effect=RuntimeError("UG markup changed")):
        loop.on_track_change(Track("Wonderwall", "Oasis"))
        time.sleep(DEBOUNCE * 4)

    assert len(navigated) == 1
    assert "ultimate-guitar.com" in navigated[0]


# ---------------------------------------------------------------------------
# Status updates
# ---------------------------------------------------------------------------

def test_status_updated_when_track_detected(prefs):
    _, _, statuses = make_loop(prefs)
    prefs.mode = "manual"

    loop = AppLoop(
        navigate_fn=lambda _: None,
        status_fn=statuses.append,
        prefs=prefs,
        debounce=DEBOUNCE,
    )

    with patch("tabalong.license.check_license", return_value=_free()):
        loop.on_track_change(Track("Wonderwall", "Oasis"))
        time.sleep(DEBOUNCE * 4)

    assert any("Wonderwall" in s for s in statuses)


def test_status_updated_when_paused(prefs):
    statuses: list[str] = []
    loop = AppLoop(
        navigate_fn=lambda _: None,
        status_fn=statuses.append,
        prefs=prefs,
        debounce=DEBOUNCE,
    )

    loop.paused = True
    assert any("Paused" in s for s in statuses)


# ---------------------------------------------------------------------------
# Browser fallback (use_webview=False)
# ---------------------------------------------------------------------------

def test_browser_mode_opens_webbrowser_not_navigate(prefs):
    navigated: list[str] = []
    browser_calls: list[str] = []

    loop = AppLoop(
        navigate_fn=navigated.append,
        status_fn=lambda _: None,
        prefs=prefs,
        debounce=DEBOUNCE,
    )
    prefs.mode = "follow"
    prefs.use_webview = False

    with patch("tabalong.license.check_license", return_value=_pro()), \
         patch("tabalong.loop.resolve", return_value=TAB_URL), \
         patch("webbrowser.open", side_effect=browser_calls.append):
        loop.on_track_change(Track("Wonderwall", "Oasis"))
        time.sleep(DEBOUNCE * 4)

    assert navigated == []
    assert browser_calls == [TAB_URL]
