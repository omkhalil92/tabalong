.PHONY: run test build-macos build-windows release-macos clean

# Run in development mode (FakeReader on unsupported platforms)
run:
	python3 -m tabalong

# Run the test suite
test:
	python3 -m pytest tests/ -v

# Build macOS .app bundle
build-macos:
	pyinstaller build/tabalong-macos.spec --noconfirm --clean
	@echo ""
	@echo "Built: dist/TabAlong.app"
	@echo "To test: open dist/TabAlong.app"
	@echo "Note: Gatekeeper will block unsigned apps — right-click → Open on first launch."

# Build + sign + notarize + staple, producing a distributable zip.
# Requires TABALONG_SIGN_ID / TEAM_ID / APPLE_ID / APP_PW env vars (see script).
release-macos: build-macos
	./build/sign_and_notarize.sh

# Build Windows .exe (run this on Windows)
build-windows:
	pyinstaller build\tabalong-windows.spec --noconfirm --clean

# Issue a new offline license key (requires keys/private.pem)
issue-key:
	python3 tools/keygen.py issue --private-key keys/private.pem

# Generate a fresh Ed25519 keypair into keys/
genkeys:
	python3 tools/keygen.py genkeys --out keys/
	@echo "Remember to embed keys/public.pem into tabalong/license.py"

clean:
	rm -rf dist/ build/__pycache__ .pytest_cache __pycache__
