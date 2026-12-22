import base64
import hashlib
import os
import uuid
from pathlib import Path
from typing import Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


def sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    """Return normalized SHA-256 digest of extracted text for near-duplicate checks."""
    normalized = " ".join(text.lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _wrap_dek(dek: bytes, patient_id: int) -> str:
    """Encrypt a per-report Data Encryption Key (DEK) using the system AES-256-GCM master key."""
    master_key = get_settings().get_master_key_bytes()
    aesgcm = AESGCM(master_key)
    nonce = os.urandom(12)
    aad = f"patient:{patient_id}".encode("utf-8")
    wrapped = aesgcm.encrypt(nonce, dek, aad)
    return base64.urlsafe_b64encode(nonce + wrapped).decode("utf-8")


def _unwrap_dek(wrapped_b64: str, patient_id: int) -> bytes:
    """Decrypt a per-report DEK using the system AES-256-GCM master key."""
    master_key = get_settings().get_master_key_bytes()
    raw = base64.urlsafe_b64decode(wrapped_b64.encode("utf-8"))
    nonce, ciphertext = raw[:12], raw[12:]
    aad = f"patient:{patient_id}".encode("utf-8")
    return AESGCM(master_key).decrypt(nonce, ciphertext, aad)


def encrypt_report_artifacts(
    file_bytes: bytes,
    ocr_text: str,
    patient_id: int,
) -> dict:
    """
    Encrypt uploaded report file and OCR text with a unique 256-bit DEK using AES-256-GCM.
    Returns paths, nonces, and wrapped DEK.
    """
    settings = get_settings()
    storage_dir = Path(settings.UPLOAD_DIR) / f"patient_{patient_id}"
    storage_dir.mkdir(parents=True, exist_ok=True)

    dek = AESGCM.generate_key(bit_length=256)
    aesgcm = AESGCM(dek)

    file_nonce = os.urandom(12)
    aad = f"medguard:report:patient:{patient_id}".encode("utf-8")
    encrypted_file = aesgcm.encrypt(file_nonce, file_bytes, aad)

    blob_name = f"{uuid.uuid4().hex}.enc"
    blob_path = storage_dir / blob_name
    blob_path.write_bytes(encrypted_file)

    ocr_nonce = os.urandom(12)
    encrypted_ocr = aesgcm.encrypt(ocr_nonce, ocr_text.encode("utf-8"), aad)

    return {
        "encrypted_blob_path": str(blob_path),
        "encrypted_dek": _wrap_dek(dek, patient_id),
        "file_nonce": base64.urlsafe_b64encode(file_nonce).decode("utf-8"),
        "encrypted_ocr_text": base64.urlsafe_b64encode(encrypted_ocr).decode("utf-8"),
        "ocr_nonce": base64.urlsafe_b64encode(ocr_nonce).decode("utf-8"),
    }


def decrypt_report_file(
    encrypted_blob_path: str,
    encrypted_dek: str,
    file_nonce_b64: str,
    patient_id: int,
) -> bytes:
    """Decrypt the original uploaded report bytes for an authorized caller."""
    dek = _unwrap_dek(encrypted_dek, patient_id)
    nonce = base64.urlsafe_b64decode(file_nonce_b64.encode("utf-8"))
    aad = f"medguard:report:patient:{patient_id}".encode("utf-8")
    ciphertext = Path(encrypted_blob_path).read_bytes()
    return AESGCM(dek).decrypt(nonce, ciphertext, aad)


def decrypt_ocr_text(
    encrypted_ocr_b64: str,
    encrypted_dek: str,
    ocr_nonce_b64: str,
    patient_id: int,
) -> str:
    """Decrypt stored OCR text for an authorized caller."""
    dek = _unwrap_dek(encrypted_dek, patient_id)
    nonce = base64.urlsafe_b64decode(ocr_nonce_b64.encode("utf-8"))
    aad = f"medguard:report:patient:{patient_id}".encode("utf-8")
    ciphertext = base64.urlsafe_b64decode(encrypted_ocr_b64.encode("utf-8"))
    return AESGCM(dek).decrypt(nonce, ciphertext, aad).decode("utf-8")


def delete_encrypted_blob(encrypted_blob_path: str) -> None:
    """Securely remove encrypted report blob from disk when patient deletes a record."""
    p = Path(encrypted_blob_path)
    if p.exists() and p.is_file():
        p.unlink()
