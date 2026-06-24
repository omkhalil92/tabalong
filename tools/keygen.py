#!/usr/bin/env python3
"""License key generator (developer tool — not shipped in the app bundle).

Uses Ed25519 to sign license records so the app can verify keys without
phoning home.  Only useful if you want to distribute offline-verifiable keys
in addition to (or instead of) Gumroad's built-in key system.

Usage
─────
# Generate a keypair once and save it somewhere safe:
  python tools/keygen.py genkeys --out keys/

# Issue a new Pro key:
  python tools/keygen.py issue --private-key keys/private.pem --tier pro

# Verify a key (app-side simulation):
  python tools/keygen.py verify --public-key keys/public.pem --key TA-XXXXX...

Key format
──────────
  TA-<base32(uuid_bytes + signature_bytes)>
  • uuid_bytes   : 16 bytes — unique per key
  • signature    : 64 bytes (Ed25519 over b"tabalong:pro:<uuid_hex>")
  Total payload  : 80 bytes → 128 base32 chars split into 8-char groups
  Full key       : TA-XXXXXXXX-XXXXXXXX-... (17 groups of 8 = 137 chars with dashes)

This is longer than Gumroad-style keys but fully offline-verifiable with zero servers.
For short keys, use Gumroad and cache the validation (see tabalong/license.py).
"""
from __future__ import annotations

import argparse
import base64
import sys
import uuid
from pathlib import Path


def _require_cryptography() -> None:
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (  # noqa: F401
            Ed25519PrivateKey,
        )
    except ImportError:
        print("Install cryptography first:  pip install cryptography", file=sys.stderr)
        sys.exit(1)


def cmd_genkeys(args: argparse.Namespace) -> None:
    _require_cryptography()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
        PublicFormat,
    )

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()

    priv_path = out / "private.pem"
    pub_path = out / "public.pem"

    priv_path.write_bytes(priv.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    pub_path.write_bytes(pub.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))

    priv_path.chmod(0o600)

    print(f"Private key → {priv_path}  (keep secret, never ship)")
    print(f"Public key  → {pub_path}   (embed in app)")
    print()
    print("Paste the public key PEM into tabalong/license.py as _EMBEDDED_PUBLIC_KEY_PEM")


def _sign_key(private_pem: bytes, tier: str) -> str:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    priv: Ed25519PrivateKey = load_pem_private_key(private_pem, password=None)  # type: ignore
    license_id = uuid.uuid4()
    message = f"tabalong:{tier}:{license_id.hex}".encode()
    sig = priv.sign(message)

    payload = license_id.bytes + sig  # 16 + 64 = 80 bytes
    encoded = base64.b32encode(payload).decode().rstrip("=")
    # Split into 8-char groups
    groups = [encoded[i : i + 8] for i in range(0, len(encoded), 8)]
    return "TA-" + "-".join(groups)


def cmd_issue(args: argparse.Namespace) -> None:
    _require_cryptography()
    private_pem = Path(args.private_key).read_bytes()
    key = _sign_key(private_pem, args.tier)
    print(key)


def cmd_verify(args: argparse.Namespace) -> None:
    _require_cryptography()
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    raw = args.key.strip()
    if not raw.startswith("TA-"):
        print("Not a TabAlong offline key (expected TA- prefix)")
        sys.exit(1)

    b32 = raw[3:].replace("-", "")
    # Pad to multiple of 8
    padding = (8 - len(b32) % 8) % 8
    try:
        payload = base64.b32decode(b32 + "=" * padding)
    except Exception as exc:
        print(f"Invalid key encoding: {exc}")
        sys.exit(1)

    if len(payload) != 80:
        print(f"Wrong payload length: {len(payload)} (expected 80)")
        sys.exit(1)

    license_id_bytes, sig = payload[:16], payload[16:]
    license_id = uuid.UUID(bytes=license_id_bytes)

    pub_pem = Path(args.public_key).read_bytes()
    pub: Ed25519PublicKey = load_pem_public_key(pub_pem)  # type: ignore

    # Try both tiers
    for tier in ("pro", "basic"):
        message = f"tabalong:{tier}:{license_id.hex}".encode()
        try:
            pub.verify(sig, message)
            print(f"✓ Valid {tier} key — license ID: {license_id}")
            return
        except InvalidSignature:
            continue

    print("✗ Signature invalid — key was not issued by this keypair")
    sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="TabAlong license key tools")
    sub = parser.add_subparsers(dest="cmd", required=True)

    gk = sub.add_parser("genkeys", help="Generate an Ed25519 keypair")
    gk.add_argument("--out", default="keys", help="Output directory (default: keys/)")

    iss = sub.add_parser("issue", help="Issue a new signed license key")
    iss.add_argument("--private-key", required=True, help="Path to private.pem")
    iss.add_argument("--tier", default="pro", choices=["pro", "basic"])

    ver = sub.add_parser("verify", help="Verify a license key (app-side simulation)")
    ver.add_argument("--public-key", required=True, help="Path to public.pem")
    ver.add_argument("--key", required=True, help="The TA-... key to verify")

    args = parser.parse_args()
    {"genkeys": cmd_genkeys, "issue": cmd_issue, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    main()
