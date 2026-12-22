import hashlib
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath, PureWindowsPath

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.config import get_settings

ALLOWED_EXTENSION_MIME_MAP: dict[str, tuple[str, set[str]]] = {
    ".pdf": ("application/pdf", {"application/pdf"}),
    ".jpg": ("image/jpeg", {"image/jpeg", "image/jpg"}),
    ".jpeg": ("image/jpeg", {"image/jpeg", "image/jpg"}),
    ".png": ("image/png", {"image/png"}),
}

_SAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._ -]+")


class FileValidationError(ValueError):
    """Raised when an uploaded file fails extension, MIME, size, signature, or integrity checks."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class ValidatedUpload:
    sanitized_filename: str
    canonical_mime_type: str
    file_size: int
    sha256_checksum: str
    content: bytes


def sanitize_filename(raw_filename: str | None) -> str:
    """Reject path traversal attempts and return a safe basename."""
    if not raw_filename or "\x00" in raw_filename:
        raise FileValidationError("Invalid filename.")

    if ".." in raw_filename or "/" in raw_filename or "\\" in raw_filename:
        raise FileValidationError("Filename must not contain directory paths or traversal sequences.")

    # Extra defense: extract leaf name for both POSIX and Windows conventions
    leaf = PureWindowsPath(PurePosixPath(raw_filename).name).name.strip()
    if not leaf or leaf in {".", ".."}:
        raise FileValidationError("Invalid filename.")

    cleaned = _SAFE_FILENAME_CHARS.sub("_", leaf).strip(" .")
    if not cleaned or "." not in cleaned:
        raise FileValidationError("Filename must include a valid file extension (.pdf, .jpg, .jpeg, .png).")
    return cleaned[:255]


def _detect_signature(data: bytes) -> str | None:
    """Identify true file format from leading magic bytes, ignoring client headers."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def _verify_pdf_integrity(data: bytes) -> None:
    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if len(reader.pages) < 1:
            raise FileValidationError("PDF document contains no pages.")
        # Touch first page object to catch truncated streams
        _ = reader.pages[0]
    except FileValidationError:
        raise
    except (PdfReadError, Exception) as exc:
        raise FileValidationError("Uploaded PDF file is malformed or corrupted.") from exc


def _verify_image_integrity(data: bytes, expected_pil_format: str) -> None:
    try:
        with Image.open(BytesIO(data)) as img:
            if (img.format or "").upper() != expected_pil_format:
                raise FileValidationError("Image file content does not match its declared format.")
            img.verify()
        # Second pass fully decodes pixel data to reject truncated image files
        with Image.open(BytesIO(data)) as img2:
            img2.load()
    except FileValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Exception) as exc:
        raise FileValidationError("Uploaded image file is malformed or corrupted.") from exc


def validate_uploaded_report(
    *,
    raw_filename: str | None,
    declared_mime_type: str | None,
    content: bytes,
) -> ValidatedUpload:
    """
    Validate an uploaded medical report against extension, MIME type, size limit,
    magic-byte file signature, filename safety, and structural integrity.
    """
    settings = get_settings()
    max_bytes = settings.MAX_REPORT_UPLOAD_BYTES

    safe_name = sanitize_filename(raw_filename)
    ext = "." + safe_name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXTENSION_MIME_MAP:
        raise FileValidationError(
            "Unsupported file extension. Allowed formats: PDF, JPG, JPEG, PNG.",
            status_code=400,
        )

    canonical_mime, allowed_declared_mimes = ALLOWED_EXTENSION_MIME_MAP[ext]

    if declared_mime_type:
        norm_declared = declared_mime_type.split(";", 1)[0].strip().lower()
        if norm_declared and norm_declared not in allowed_declared_mimes:
            raise FileValidationError(
                "Declared MIME type does not match the allowed type for this file extension.",
                status_code=400,
            )

    file_size = len(content)
    if file_size == 0:
        raise FileValidationError("Uploaded file is empty.", status_code=400)
    if file_size > max_bytes:
        raise FileValidationError(
            f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
            status_code=413,
        )

    detected_mime = _detect_signature(content)
    if detected_mime != canonical_mime:
        raise FileValidationError(
            "File signature does not match the expected PDF/JPG/PNG format.",
            status_code=400,
        )

    if canonical_mime == "application/pdf":
        _verify_pdf_integrity(content)
    elif canonical_mime == "image/png":
        _verify_image_integrity(content, "PNG")
    elif canonical_mime == "image/jpeg":
        _verify_image_integrity(content, "JPEG")

    checksum = hashlib.sha256(content).hexdigest()
    return ValidatedUpload(
        sanitized_filename=safe_name,
        canonical_mime_type=canonical_mime,
        file_size=file_size,
        sha256_checksum=checksum,
        content=content,
    )
