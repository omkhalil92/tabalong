"""Unit tests for the license module.

All tests are offline — no real Gumroad calls.  Network behaviour is tested
by monkeypatching `tabalong.license.requests`.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from tabalong.license import (
    CACHE_TTL_DAYS,
    LicenseStatus,
    _cache_is_fresh,
    _load_cache,
    _save_cache,
    activate,
    check_license,
    deactivate,
    get_stored_key,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    """Redirect the cache file to a temp directory so tests don't touch real prefs."""
    import tabalong.license as lic_mod
    monkeypatch.setattr(lic_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(lic_mod, "_CACHE_FILE", tmp_path / "license.json")
    yield


def _gumroad_ok(uses: int = 1) -> MagicMock:
    resp = MagicMock()
    resp.json.return_value = {"success": True, "uses": uses}
    return resp


def _gumroad_fail(message: str = "License not found.") -> MagicMock:
    resp = MagicMock()
    resp.json.return_value = {"success": False, "message": message}
    return resp


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

def test_cache_is_fresh_within_ttl():
    cache = {"saved_at": time.time() - 86400}  # 1 day old
    assert _cache_is_fresh(cache)


def test_cache_is_stale_beyond_ttl():
    cache = {"saved_at": time.time() - (CACHE_TTL_DAYS + 1) * 86400}
    assert not _cache_is_fresh(cache)


def test_save_and_load_cache(tmp_path, monkeypatch):
    import tabalong.license as lic_mod
    monkeypatch.setattr(lic_mod, "_CACHE_FILE", tmp_path / "license.json")
    monkeypatch.setattr(lic_mod, "_CONFIG_DIR", tmp_path)

    _save_cache("TEST-KEY", True)
    cache = _load_cache()
    assert cache is not None
    assert cache["key"] == "TEST-KEY"
    assert cache["success"] is True
    assert "saved_at" in cache


def test_load_cache_returns_none_when_missing():
    assert _load_cache() is None


# ---------------------------------------------------------------------------
# check_license — no key stored
# ---------------------------------------------------------------------------

def test_check_license_no_key_returns_inactive():
    result = check_license()
    assert result.status == LicenseStatus.INACTIVE
    assert not result.is_pro


# ---------------------------------------------------------------------------
# check_license — fresh cache hit (no network call)
# ---------------------------------------------------------------------------

def test_check_license_uses_fresh_cache():
    _save_cache("CACHED-KEY", True)
    with patch("tabalong.license.requests.post") as mock_post:
        result = check_license("CACHED-KEY")
    mock_post.assert_not_called()
    assert result.status == LicenseStatus.ACTIVE
    assert result.is_pro


# ---------------------------------------------------------------------------
# check_license — stale cache triggers network
# ---------------------------------------------------------------------------

def test_check_license_stale_cache_goes_online():
    import tabalong.license as lic_mod

    stale_cache = {"key": "OLD-KEY", "success": True, "saved_at": 0.0}
    with patch.object(lic_mod, "_load_cache", return_value=stale_cache), \
         patch("tabalong.license.requests.post", return_value=_gumroad_ok()) as mock_post:
        result = check_license("OLD-KEY")

    mock_post.assert_called_once()
    assert result.status == LicenseStatus.ACTIVE


# ---------------------------------------------------------------------------
# activate — online success
# ---------------------------------------------------------------------------

def test_activate_valid_key():
    with patch("tabalong.license.requests.post", return_value=_gumroad_ok(uses=3)):
        result = activate("GOOD-KEY")

    assert result.status == LicenseStatus.ACTIVE
    assert result.is_pro
    assert "3" in result.message  # uses count in message


def test_activate_invalid_key():
    with patch("tabalong.license.requests.post", return_value=_gumroad_fail("That license does not exist.")):
        result = activate("BAD-KEY")

    assert result.status == LicenseStatus.INACTIVE
    assert not result.is_pro
    assert "does not exist" in result.message


def test_activate_empty_key_returns_inactive_immediately():
    with patch("tabalong.license.requests.post") as mock_post:
        result = activate("")
    mock_post.assert_not_called()
    assert result.status == LicenseStatus.INACTIVE


# ---------------------------------------------------------------------------
# activate — network failure → OFFLINE
# ---------------------------------------------------------------------------

def test_activate_network_error_returns_offline():
    import requests as req
    with patch("tabalong.license.requests.post", side_effect=req.ConnectionError("no network")):
        result = activate("ANY-KEY")
    assert result.status == LicenseStatus.OFFLINE
    # OFFLINE counts as pro (cached trust)
    assert result.is_pro


# ---------------------------------------------------------------------------
# deactivate
# ---------------------------------------------------------------------------

def test_deactivate_removes_cache():
    _save_cache("TO-REMOVE", True)
    assert _load_cache() is not None
    deactivate()
    assert _load_cache() is None


def test_deactivate_idempotent():
    deactivate()  # no cache present — should not raise
    deactivate()


# ---------------------------------------------------------------------------
# get_stored_key
# ---------------------------------------------------------------------------

def test_get_stored_key_returns_key():
    _save_cache("STORED-KEY", True)
    assert get_stored_key() == "STORED-KEY"


def test_get_stored_key_returns_none_when_no_cache():
    assert get_stored_key() is None


# ---------------------------------------------------------------------------
# check_license with explicit key overrides cache
# ---------------------------------------------------------------------------

def test_explicit_key_overrides_cached_key():
    _save_cache("OLD-KEY", True)
    with patch("tabalong.license.requests.post", return_value=_gumroad_ok()) as mock_post:
        result = check_license("NEW-KEY")
    mock_post.assert_called_once()
    call_data = mock_post.call_args[1]["data"]
    assert call_data["license_key"] == "NEW-KEY"
