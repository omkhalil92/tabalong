#!/usr/bin/env bash
#
# Sign, notarize, and staple TabAlong.app so it opens cleanly on customers' Macs.
#
# One-time setup (see comments below for how to get each value):
#   export TABALONG_SIGN_ID="Developer ID Application: Your Name (TEAMID)"
#   export TABALONG_TEAM_ID="TEAMID"
#   export TABALONG_APPLE_ID="you@example.com"
#   export TABALONG_APP_PW="xxxx-xxxx-xxxx-xxxx"   # app-specific password
#
# Then just:  ./build/sign_and_notarize.sh
#
set -euo pipefail

APP="dist/TabAlong.app"
ZIP="dist/TabAlong-mac.zip"
ENTITLEMENTS="build/entitlements.plist"

# ── Validate environment ──────────────────────────────────────────────────────
: "${TABALONG_SIGN_ID:?Set TABALONG_SIGN_ID (Developer ID Application: Name (TEAMID))}"
: "${TABALONG_TEAM_ID:?Set TABALONG_TEAM_ID}"
: "${TABALONG_APPLE_ID:?Set TABALONG_APPLE_ID (your Apple ID email)}"
: "${TABALONG_APP_PW:?Set TABALONG_APP_PW (app-specific password)}"

if [ ! -d "$APP" ]; then
  echo "ERROR: $APP not found. Run 'make build-macos' first." >&2
  exit 1
fi

echo "──> Signing nested binaries (dylibs, .so, perl helper) first…"
# Sign every Mach-O inside the bundle from the inside out. Hardened runtime on all.
find "$APP" -type f \( -name "*.dylib" -o -name "*.so" \) -print0 \
  | while IFS= read -r -d '' f; do
      codesign --force --timestamp --options runtime \
        --sign "$TABALONG_SIGN_ID" "$f"
    done

echo "──> Signing the app bundle (with entitlements + hardened runtime)…"
codesign --force --timestamp --options runtime \
  --entitlements "$ENTITLEMENTS" \
  --sign "$TABALONG_SIGN_ID" \
  "$APP"

echo "──> Verifying signature…"
codesign --verify --deep --strict --verbose=2 "$APP"

echo "──> Zipping for notarization…"
rm -f "$ZIP"
ditto -c -k --keepParent "$APP" "$ZIP"

echo "──> Submitting to Apple notary service (this can take a few minutes)…"
xcrun notarytool submit "$ZIP" \
  --apple-id "$TABALONG_APPLE_ID" \
  --team-id "$TABALONG_TEAM_ID" \
  --password "$TABALONG_APP_PW" \
  --wait

echo "──> Stapling the notarization ticket to the app…"
xcrun stapler staple "$APP"

echo "──> Re-zipping the stapled app for distribution…"
rm -f "$ZIP"
ditto -c -k --keepParent "$APP" "$ZIP"

echo ""
echo "✅ Done. Upload dist/TabAlong-mac.zip to Gumroad."
echo "   It will now open on customers' Macs with a single click."
