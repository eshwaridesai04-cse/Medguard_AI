import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np
import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import set_rls_user_context
from app.models.report import Report
from app.models.verification import DocumentFingerprint


@dataclass(frozen=True)
class SimilarReportMatch:
    matched_report_id: uuid.UUID
    similarity_score: float
    hamming_distance: int


@dataclass
class DuplicateDetectionResult:
    sha256_hash: str
    perceptual_hash: Optional[str]
    page_hashes: list[str] = field(default_factory=list)
    exact_duplicate_report_ids: list[uuid.UUID] = field(default_factory=list)
    similar_matches: list[SimilarReportMatch] = field(default_factory=list)

    @property
    def exact_duplicate_detected(self) -> bool:
        return len(self.exact_duplicate_report_ids) > 0

    @property
    def possible_similar_detected(self) -> bool:
        return len(self.similar_matches) > 0


def compute_dhash_from_bgr(image_bgr: np.ndarray, hash_size: int = 8) -> str:
    """
    Compute a 64-bit difference perceptual hash (dHash) resilient to image resolution scaling.
    """
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if len(image_bgr.shape) == 3 else image_bgr
    resized = cv2.resize(gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    bits = 0
    for bit in diff.flatten():
        bits = (bits << 1) | int(bool(bit))
    return f"{bits:0{hash_size * hash_size // 4}x}"


def compute_document_fingerprints(file_bytes: bytes, mime_type: str) -> tuple[str, Optional[str], list[str]]:
    """
    Compute SHA-256 hash and resolution-invariant dHash fingerprints for images or PDF pages.
    """
    sha256_hex = hashlib.sha256(file_bytes).hexdigest()
    norm_mime = (mime_type or "").lower()
    page_hashes: list[str] = []

    if norm_mime in {"image/jpeg", "image/jpg", "image/png"}:
        arr = np.frombuffer(file_bytes, dtype=np.uint8)
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if bgr is not None and bgr.size > 0:
            page_hashes.append(compute_dhash_from_bgr(bgr))
    elif norm_mime == "application/pdf":
        try:
            doc = pymupdf.open(stream=file_bytes, filetype="pdf")
            try:
                for page in doc:
                    pix = page.get_pixmap(dpi=120)
                    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                    if pix.n == 4:
                        bgr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
                    elif pix.n == 1:
                        bgr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
                    else:
                        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
                    page_hashes.append(compute_dhash_from_bgr(bgr))
            finally:
                doc.close()
        except Exception:
            page_hashes = []

    primary_phash = page_hashes[0] if page_hashes else None
    return sha256_hex, primary_phash, page_hashes


def hamming_similarity(hash_a: str, hash_b: str) -> tuple[float, int]:
    """Compute normalized similarity [0.0, 1.0] and bit Hamming distance between two hex dHashes."""
    if not hash_a or not hash_b or len(hash_a) != len(hash_b):
        return 0.0, 64
    xor_val = int(hash_a, 16) ^ int(hash_b, 16)
    dist = xor_val.bit_count()
    total_bits = len(hash_a) * 4
    sim = round(1.0 - (dist / float(total_bits)), 4)
    return sim, dist


def detect_patient_duplicates(
    db: Session,
    *,
    current_user_id: uuid.UUID,
    patient_id: uuid.UUID,
    report_id: uuid.UUID,
    file_bytes: bytes,
    mime_type: str,
) -> DuplicateDetectionResult:
    """
    Detect exact SHA-256 duplicates and visually similar documents strictly within
    the owning patient's non-deleted reports (never exposes another patient's records).
    """
    sha256_hex, primary_phash, page_hashes = compute_document_fingerprints(file_bytes, mime_type)
    similarity_threshold = get_settings().SIMILAR_DOCUMENT_THRESHOLD

    set_rls_user_context(db, current_user_id)

    # A. Exact SHA-256 duplicate check among patient's other active reports
    exact_ids = list(
        db.execute(
            select(Report.id).where(
                Report.patient_id == patient_id,
                Report.id != report_id,
                Report.deleted_at.is_(None),
                Report.file_checksum == sha256_hex,
            )
        )
        .scalars()
        .all()
    )

    # B. Perceptual similarity check against patient's other stored fingerprints
    similar_matches: list[SimilarReportMatch] = []
    if page_hashes:
        other_fps = (
            db.execute(
                select(DocumentFingerprint)
                .join(Report, Report.id == DocumentFingerprint.report_id)
                .where(
                    DocumentFingerprint.patient_id == patient_id,
                    DocumentFingerprint.report_id != report_id,
                    Report.deleted_at.is_(None),
                )
            )
            .scalars()
            .all()
        )
        exact_set = set(exact_ids)
        for fp in other_fps:
            if fp.report_id in exact_set:
                continue
            other_hashes = fp.page_hashes_json or ([fp.perceptual_hash] if fp.perceptual_hash else [])
            if not other_hashes:
                continue
            best_sim = 0.0
            best_dist = 64
            for h1 in page_hashes:
                for h2 in other_hashes:
                    sim, dist = hamming_similarity(h1, h2)
                    if sim > best_sim:
                        best_sim = sim
                        best_dist = dist
            if best_sim >= similarity_threshold:
                similar_matches.append(
                    SimilarReportMatch(
                        matched_report_id=fp.report_id,
                        similarity_score=best_sim,
                        hamming_distance=best_dist,
                    )
                )

    return DuplicateDetectionResult(
        sha256_hash=sha256_hex,
        perceptual_hash=primary_phash,
        page_hashes=page_hashes,
        exact_duplicate_report_ids=exact_ids,
        similar_matches=similar_matches,
    )
