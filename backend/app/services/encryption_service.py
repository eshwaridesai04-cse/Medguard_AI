import base64
import binascii
import hashlib
import hmac
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


class EncryptionConfigurationError(RuntimeError):
    """Raised when the AES-256-GCM encryption key is missing or invalid."""


class DecryptionIntegrityError(RuntimeError):
    """Raised when ciphertext tampering, wrong key, or AAD mismatch fails GCM authentication."""


@dataclass(frozen=True)
class EncryptedBlobMetadata:
    storage_key: str
    encryption_algorithm: str
    encryption_nonce: str
    encryption_tag: str


def _load_aes256_key() -> bytes:
    """
    Load the 32-byte AES-256-GCM key strictly from environment configuration.
    Supports 64-character hex or standard/urlsafe base64 encoding of 32 raw bytes.
    """
    raw_setting = (get_settings().REPORT_ENCRYPTION_KEY or "").strip()
    if not raw_setting or raw_setting.startswith("replace-with"):
        raise EncryptionConfigurationError(
            "REPORT_ENCRYPTION_KEY is not configured in environment variables."
        )

    decoded: bytes | None = None
    if len(raw_setting) == 64:
        try:
            decoded = bytes.fromhex(raw_setting)
        except ValueError:
            decoded = None

    if decoded is None:
        try:
            decoded = base64.urlsafe_b64decode(raw_setting.encode("ascii"))
        except (binascii.Error, UnicodeEncodeError):
            decoded = None

    if decoded is None or len(decoded) != 32:
        raise EncryptionConfigurationError(
            "REPORT_ENCRYPTION_KEY must decode to exactly 32 bytes (256 bits) for AES-256-GCM."
        )
    return decoded


def _resolve_private_storage_path(storage_key: str) -> Path:
    """
    Resolve an opaque random storage key strictly inside PRIVATE_STORAGE_DIR,
    preventing any path traversal or filesystem path exposure.
    """
    safe_key = Path(storage_key).name
    if not safe_key or safe_key != storage_key or "/" in storage_key or "\\" in storage_key:
        raise ValueError("Invalid storage key format.")

    storage_root = Path(get_settings().PRIVATE_STORAGE_DIR).resolve()
    storage_root.mkdir(parents=True, exist_ok=True)
    target = (storage_root / safe_key).resolve()
    if target.parent != storage_root:
        raise ValueError("Storage key escaped private storage root.")
    return target


def _build_aad(report_id: uuid.UUID, patient_id: uuid.UUID, file_checksum: str) -> bytes:
    return f"medguard:report:{report_id}:{patient_id}:{file_checksum}".encode("utf-8")


def encrypt_and_store_report(
    plaintext: bytes,
    *,
    report_id: uuid.UUID,
    patient_id: uuid.UUID,
    file_checksum: str,
) -> EncryptedBlobMetadata:
    """
    Encrypt report bytes with AES-256-GCM using a unique 96-bit nonce per operation
    and bind report/patient/checksum metadata via AAD. Stores ciphertext outside public directories.
    """
    key = _load_aes256_key()
    nonce = os.urandom(12)  # 96-bit unique nonce per encryption operation
    aad = _build_aad(report_id, patient_id, file_checksum)

    aesgcm = AESGCM(key)
    combined = aesgcm.encrypt(nonce, plaintext, aad)  # ciphertext || 16-byte GCM auth tag
    tag = combined[-16:]

    storage_key = f"{uuid.uuid4().hex}.enc"
    target_path = _resolve_private_storage_path(storage_key)
    target_path.write_bytes(combined)

    return EncryptedBlobMetadata(
        storage_key=storage_key,
        encryption_algorithm="AES-256-GCM",
        encryption_nonce=base64.b64encode(nonce).decode("ascii"),
        encryption_tag=base64.b64encode(tag).decode("ascii"),
    )


def decrypt_stored_report(
    *,
    storage_key: str,
    encryption_nonce: str,
    encryption_tag: str,
    report_id: uuid.UUID,
    patient_id: uuid.UUID,
    expected_checksum: str,
) -> bytes:
    """
    Decrypt stored report ciphertext using AES-256-GCM and verify both the GCM
    authentication tag and the SHA-256 plaintext checksum.
    """
    key = _load_aes256_key()
    target_path = _resolve_private_storage_path(storage_key)
    if not target_path.exists() or not target_path.is_file():
        raise DecryptionIntegrityError("Encrypted report payload not found in private storage.")

    try:
        nonce = base64.b64decode(encryption_nonce.encode("ascii"), validate=True)
        tag = base64.b64decode(encryption_tag.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError) as exc:
        raise DecryptionIntegrityError("Invalid encryption metadata encoding.") from exc

    if len(nonce) != 12 or len(tag) != 16:
        raise DecryptionIntegrityError("Corrupted encryption nonce or authentication tag.")

    stored_payload = target_path.read_bytes()
    if len(stored_payload) < 16 or not hmac.compare_digest(stored_payload[-16:], tag):
        raise DecryptionIntegrityError(
            "Encrypted file authentication tag verification failed."
        )

    aad = _build_aad(report_id, patient_id, expected_checksum)

    try:
        plaintext = AESGCM(key).decrypt(nonce, stored_payload, aad)
    except InvalidTag as exc:
        raise DecryptionIntegrityError(
            "Report integrity verification failed (modified ciphertext or invalid key)."
        ) from exc

    actual_checksum = hashlib.sha256(plaintext).hexdigest()
    if actual_checksum != expected_checksum:
        raise DecryptionIntegrityError("Decrypted report checksum mismatch.")
    return plaintext


def delete_stored_report_blob(storage_key: str) -> None:
    """Remove encrypted report blob from private storage."""
    target_path = _resolve_private_storage_path(storage_key)
    if target_path.exists() and target_path.is_file():
        target_path.unlink()


def encrypt_and_store_text_payload(
    text_content: str,
    *,
    extraction_id: uuid.UUID,
    report_id: uuid.UUID,
) -> tuple[EncryptedBlobMetadata, str]:
    """
    Encrypt extracted OCR JSON/text payload using AES-256-GCM before storing
    under PRIVATE_STORAGE_DIR. Returns (EncryptedBlobMetadata, sha256_checksum).
    """
    raw_bytes = text_content.encode("utf-8")
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    key = _load_aes256_key()
    nonce = os.urandom(12)
    aad = f"medguard:extraction:{extraction_id}:{report_id}:{checksum}".encode("utf-8")

    combined = AESGCM(key).encrypt(nonce, raw_bytes, aad)
    tag = combined[-16:]

    storage_key = f"ext_{uuid.uuid4().hex}.enc"
    target_path = _resolve_private_storage_path(storage_key)
    target_path.write_bytes(combined)

    meta = EncryptedBlobMetadata(
        storage_key=storage_key,
        encryption_algorithm="AES-256-GCM",
        encryption_nonce=base64.b64encode(nonce).decode("ascii"),
        encryption_tag=base64.b64encode(tag).decode("ascii"),
    )
    return meta, checksum


def decrypt_stored_text_payload(
    *,
    storage_key: str,
    encryption_nonce: str,
    encryption_tag: str,
    extraction_id: uuid.UUID,
    report_id: uuid.UUID,
    expected_checksum: str,
) -> str:
    """Decrypt and verify integrity of an encrypted OCR extraction payload."""
    key = _load_aes256_key()
    target_path = _resolve_private_storage_path(storage_key)
    if not target_path.exists() or not target_path.is_file():
        raise DecryptionIntegrityError("Encrypted extraction payload not found.")

    try:
        nonce = base64.b64decode(encryption_nonce.encode("ascii"), validate=True)
        tag = base64.b64decode(encryption_tag.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError) as exc:
        raise DecryptionIntegrityError("Invalid extraction encryption metadata.") from exc

    stored_payload = target_path.read_bytes()
    if len(stored_payload) < 16 or not hmac.compare_digest(stored_payload[-16:], tag):
        raise DecryptionIntegrityError("Extraction authentication tag verification failed.")

    aad = f"medguard:extraction:{extraction_id}:{report_id}:{expected_checksum}".encode("utf-8")
    try:
        plaintext = AESGCM(key).decrypt(nonce, stored_payload, aad)
    except InvalidTag as exc:
        raise DecryptionIntegrityError("Extraction ciphertext integrity check failed.") from exc

    if hashlib.sha256(plaintext).hexdigest() != expected_checksum:
        raise DecryptionIntegrityError("Extraction payload checksum mismatch.")
    return plaintext.decode("utf-8")


def encrypt_and_store_chat_message(
    text_content: str,
    *,
    message_id: uuid.UUID,
    conversation_id: uuid.UUID,
    patient_id: uuid.UUID,
) -> tuple[EncryptedBlobMetadata, str]:
    """
    Encrypt health assistant chat message content using AES-256-GCM before storing
    under PRIVATE_STORAGE_DIR so plaintext symptoms never reside in database rows.
    """
    raw_bytes = text_content.encode("utf-8")
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    key = _load_aes256_key()
    nonce = os.urandom(12)
    aad = f"medguard:chat:{message_id}:{conversation_id}:{patient_id}:{checksum}".encode("utf-8")

    combined = AESGCM(key).encrypt(nonce, raw_bytes, aad)
    tag = combined[-16:]

    storage_key = f"msg_{uuid.uuid4().hex}.enc"
    target_path = _resolve_private_storage_path(storage_key)
    target_path.write_bytes(combined)

    meta = EncryptedBlobMetadata(
        storage_key=storage_key,
        encryption_algorithm="AES-256-GCM",
        encryption_nonce=base64.b64encode(nonce).decode("ascii"),
        encryption_tag=base64.b64encode(tag).decode("ascii"),
    )
    return meta, checksum


def decrypt_stored_chat_message(
    *,
    storage_key: str,
    encryption_nonce: str,
    encryption_tag: str,
    message_id: uuid.UUID,
    conversation_id: uuid.UUID,
    patient_id: uuid.UUID,
    expected_checksum: str,
) -> str:
    """Decrypt and verify integrity of an encrypted health assistant chat message."""
    key = _load_aes256_key()
    target_path = _resolve_private_storage_path(storage_key)
    if not target_path.exists() or not target_path.is_file():
        raise DecryptionIntegrityError("Encrypted chat payload not found.")

    try:
        nonce = base64.b64decode(encryption_nonce.encode("ascii"), validate=True)
        tag = base64.b64decode(encryption_tag.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError) as exc:
        raise DecryptionIntegrityError("Invalid chat encryption metadata.") from exc

    stored_payload = target_path.read_bytes()
    if len(stored_payload) < 16 or not hmac.compare_digest(stored_payload[-16:], tag):
        raise DecryptionIntegrityError("Chat message authentication tag verification failed.")

    aad = f"medguard:chat:{message_id}:{conversation_id}:{patient_id}:{expected_checksum}".encode("utf-8")
    try:
        plaintext = AESGCM(key).decrypt(nonce, stored_payload, aad)
    except InvalidTag as exc:
        raise DecryptionIntegrityError("Chat message ciphertext integrity check failed.") from exc

    if hashlib.sha256(plaintext).hexdigest() != expected_checksum:
        raise DecryptionIntegrityError("Chat message checksum mismatch.")
    return plaintext.decode("utf-8")
