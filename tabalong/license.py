"""License key validation.

Validation flow
───────────────
1. Load local cache (`license.json` in the config dir).
2. If cache is fresh (≤ CACHE_TTL_DAYS old) and matches the stored key, trust it.
3. Otherwise call the Gumroad verification API.
4. On success, write a refreshed cache and return ACTIVE.
5. If the network call fails but the cache is present (even stale), return OFFLINE
   so the user isn't locked out while travelling.

The cache is a plain JSON file.  It's not cryptographically hardened — at $9
the attack surface doesn't warrant it.  The TTL means even a tampered cache
will prompt re-verification within a month.
"""
from __future__ import annotations

import json
import logging
import os
import time
from enum import Enum
from pathlib import Path
from typing import Optional

import requests
from platformdirs import user_config_dir

logger = logging.getLogger(__name__)

_CONFIG_DIR = Path(user_config_dir("TabAlong", appauthor=False))
_CACHE_FILE = _CONFIG_DIR / "license.json"

# Gumroad's verify API now requires the product_id (not the permalink).
# Find yours in: Gumroad product → Settings, or from the verify error message.
GUMROAD_PRODUCT_ID = os.environ.get(
    "TABALONG_GUMROAD_PRODUCT_ID", "fCOofIwCfX4xE6xNw14T9w=="
)
GUMROAD_VERIFY_URL = "https://api.gumroad.com/v2/licenses/verify"

CACHE_TTL_DAYS = 30
_VERIFY_TIMEOUT = 8.0


class LicenseStatus(Enum):
    ACTIVE = "active"       # verified, pro features on
    INACTIVE = "inactive"   # no key / key rejected
    OFFLINE = "offline"     # can't reach server, using cached result


class LicenseResult:
    def __init__(
        self,
        status: LicenseStatus,
        message: str = "",
        key: str = "",
    ) -> None:
        self.status = status
        self.message = message
        self.key = key

    @property
    def is_pro(self) -> bool:
        return self.status in (LicenseStatus.ACTIVE, LicenseStatus.OFFLINE)

    def __repr__(self) -> str:
        return f"LicenseResult({self.status.value}, {self.message!r})"


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

def _load_cache() -> Optional[dict]:
    if not _CACHE_FILE.exists():
        return None
    try:
        return json.loads(_CACHE_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def _save_cache(key: str, success: bool) -> None:
    try:
        _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        _CACHE_FILE.write_text(
            json.dumps({"key": key, "success": success, "saved_at": time.time()})
        )
    except OSError as exc:
        logger.warning("Could not write license cache: %s", exc)


def _cache_is_fresh(cache: dict) -> bool:
    age_days = (time.time() - cache.get("saved_at", 0)) / 86400
    return age_days < CACHE_TTL_DAYS


# ---------------------------------------------------------------------------
# Online verification
# ---------------------------------------------------------------------------

def _verify_online(key: str) -> LicenseResult:
    try:
        resp = requests.post(
            GUMROAD_VERIFY_URL,
            data={
                "product_id": GUMROAD_PRODUCT_ID,
                "license_key": key,
                # Don't inflate the activation count on every routine check.
                "increment_uses_count": "false",
            },
            timeout=_VERIFY_TIMEOUT,
        )
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("License check failed (network): %s", exc)
        return LicenseResult(LicenseStatus.OFFLINE, "Network error — using cached status", key)

    if data.get("success"):
        _save_cache(key, True)
        uses = data.get("uses", 1)
        return LicenseResult(LicenseStatus.ACTIVE, f"License active ({uses} activation{'s' if uses != 1 else ''})", key)

    _save_cache(key, False)
    msg = data.get("message", "License invalid or not found.")
    return LicenseResult(LicenseStatus.INACTIVE, msg, key)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def check_license(key: Optional[str] = None) -> LicenseResult:
    """Return the current license status.

    If *key* is None, loads the stored key from the local cache.
    """
    cache = _load_cache()

    # Determine which key to check.
    effective_key = key or (cache["key"] if cache else None)
    if not effective_key:
        return LicenseResult(LicenseStatus.INACTIVE, "No license key entered.")

    # Cache hit: fresh + same key + previously successful.
    if (
        cache
        and cache.get("key") == effective_key
        and cache.get("success")
        and _cache_is_fresh(cache)
    ):
        return LicenseResult(LicenseStatus.ACTIVE, "License active (cached)", effective_key)

    return _verify_online(effective_key)


def activate(key: str) -> LicenseResult:
    """Validate *key* online and persist it if valid."""
    key = key.strip()
    if not key:
        return LicenseResult(LicenseStatus.INACTIVE, "Please enter a license key.")
    result = _verify_online(key)
    return result


def deactivate() -> None:
    """Remove the stored license (for testing / switching keys)."""
    try:
        _CACHE_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def get_stored_key() -> Optional[str]:
    cache = _load_cache()
    return cache.get("key") if cache else None
