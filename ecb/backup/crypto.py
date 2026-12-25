"""Authenticated AES-256-GCM encryption and SHA-256 verification for ECB backups."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC_HEADER = b"ECBBKP1\n"
NONCE_BYTES = 12
KEY_BYTES = 32
BACKUP_FORMAT = "surrealql+aes-256-gcm-v1"


def generate_backup_key_b64() -> str:
    """Generate a cryptographically secure 256-bit key encoded as base64."""
    return base64.b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii")


def decode_backup_key(key_b64: str) -> bytes:
    """Decode and validate a base64-encoded 256-bit encryption key."""
    raw = base64.b64decode(key_b64.strip(), validate=True)
    if len(raw) != KEY_BYTES:
        raise ValueError(f"Backup encryption key must be {KEY_BYTES} bytes (got {len(raw)}).")
    return raw


def load_or_create_key(
    *,
    key_b64: str = "",
    key_file: Path | None = None,
    create_if_missing: bool = False,
) -> bytes:
    """Load an AES-256 key from env base64 string or external key file outside Git/backups."""
    if key_b64 and not key_b64.startswith("CHANGE_ME"):
        return decode_backup_key(key_b64)
    if key_file is None:
        raise ValueError("Configure ECB_BACKUP_KEY_B64 or ECB_BACKUP_KEY_FILE.")
    if key_file.is_file():
        return decode_backup_key(key_file.read_text(encoding="utf-8"))
    if not create_if_missing:
        raise FileNotFoundError(f"Backup key file not found: {key_file}")
    key_file.parent.mkdir(parents=True, exist_ok=True)
    generated = generate_backup_key_b64()
    key_file.write_text(generated + "\n", encoding="utf-8")
    with contextlib.suppress(OSError):
        os.chmod(key_file, 0o600)
    return decode_backup_key(generated)


def compute_file_sha256(path: Path) -> str:
    """Stream SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def encrypt_bytes(plaintext: bytes, key: bytes, *, aad: bytes = b"") -> bytes:
    """Encrypt bytes with AES-256-GCM using a fresh 96-bit nonce and versioned magic header."""
    if len(key) != KEY_BYTES:
        raise ValueError(f"Expected {KEY_BYTES}-byte AES key.")
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad or None)
    return MAGIC_HEADER + nonce + ciphertext


def decrypt_bytes(blob: bytes, key: bytes, *, aad: bytes = b"") -> bytes:
    """Decrypt and authenticate an ECBBKP1 AES-256-GCM payload."""
    if len(key) != KEY_BYTES:
        raise ValueError(f"Expected {KEY_BYTES}-byte AES key.")
    min_len = len(MAGIC_HEADER) + NONCE_BYTES + 16
    if not blob.startswith(MAGIC_HEADER) or len(blob) < min_len:
        raise ValueError("Invalid encrypted backup envelope header or truncated payload.")
    nonce_start = len(MAGIC_HEADER)
    nonce = blob[nonce_start : nonce_start + NONCE_BYTES]
    ciphertext = blob[nonce_start + NONCE_BYTES :]
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, aad or None)
    except InvalidTag as exc:
        raise ValueError("Backup decryption failed: authentication tag mismatch.") from exc


def encrypt_file(src: Path, dst: Path, key: bytes, *, aad: bytes = b"") -> None:
    """Atomically encrypt `src` into `dst` (writes temp file first, then replaces)."""
    encrypted = encrypt_bytes(src.read_bytes(), key, aad=aad)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    tmp.write_bytes(encrypted)
    tmp.replace(dst)


def decrypt_file(src: Path, dst: Path, key: bytes, *, aad: bytes = b"") -> None:
    """Atomically decrypt `src` into `dst` after verifying GCM authentication tag."""
    plaintext = decrypt_bytes(src.read_bytes(), key, aad=aad)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    tmp.write_bytes(plaintext)
    tmp.replace(dst)
