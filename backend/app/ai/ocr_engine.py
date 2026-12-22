import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import pymupdf
import pytesseract
from PIL import Image

from app.ai.preprocessing import (
    ImagePreprocessingError,
    decode_image_bytes,
    preprocess_image_for_ocr,
    rotate_image_by_angle,
)
from app.core.config import get_settings


class OCRExtractionError(RuntimeError):
    """Raised when document parsing or OCR execution fails."""


class TesseractUnavailableError(OCRExtractionError):
    """Raised when Tesseract OCR executable is required for raster OCR but missing."""


@dataclass(frozen=True)
class OCRPageResult:
    page_number: int
    source_mode: str  # pdf_embedded_text | pdf_scanned_ocr | image_ocr
    text: str
    confidence: Optional[float]
    low_quality_image: bool = False
    blur_variance: Optional[float] = None
    skew_angle_deg: Optional[float] = None
    orientation_rotated_deg: int = 0
    perspective_corrected: bool = False


@dataclass
class OCRDocumentResult:
    ocr_engine: str
    page_count: int
    average_confidence: Optional[float]
    pages: list[OCRPageResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def combined_text(self) -> str:
        return "\n\n".join(
            f"--- Page {p.page_number} ---\n{p.text}" for p in self.pages if p.text.strip()
        ).strip()


def resolve_tesseract_binary() -> Optional[str]:
    """Locate tesseract executable from TESSERACT_CMD env, settings, PATH, or common Windows paths."""
    env_cmd = (os.environ.get("TESSERACT_CMD") or "").strip().strip('"')
    if env_cmd and Path(env_cmd).exists():
        return env_cmd

    settings = get_settings()
    cfg_cmd = (settings.TESSERACT_CMD or "").strip().strip('"')
    if cfg_cmd and Path(cfg_cmd).exists():
        return cfg_cmd

    from_path = shutil.which("tesseract")
    if from_path:
        return from_path

    candidates = [
        r"D:\Applications\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
    ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    return None


def _detect_osd_rotation(image_bgr: np.ndarray, tesseract_cmd: str) -> int:
    """Detect 90/180/270 degree rotation using Tesseract OSD when available; returns 0 on failure."""
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    try:
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if len(image_bgr.shape) == 3 else image_bgr
        osd = pytesseract.image_to_osd(Image.fromarray(gray), output_type=pytesseract.Output.DICT)
        rotate_deg = int(osd.get("rotate", 0) or 0)
        conf = float(osd.get("orientation_conf", 0.0) or 0.0)
        if rotate_deg in {90, 180, 270} and conf >= 1.5:
            return rotate_deg
    except Exception:
        return 0
    return 0


def _run_tesseract_on_gray(processed_img: np.ndarray, tesseract_cmd: str) -> tuple[str, float]:
    """Execute Tesseract OCR on a preprocessed binary/grayscale image and compute mean word confidence."""
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    pil_img = Image.fromarray(processed_img)
    config = "--oem 3 --psm 6"

    try:
        raw_text = pytesseract.image_to_string(pil_img, config=config)
        word_data = pytesseract.image_to_data(
            pil_img, config=config, output_type=pytesseract.Output.DICT
        )
    except pytesseract.TesseractError as exc:
        raise OCRExtractionError("Tesseract OCR engine failed while reading the document.") from exc

    confidences: list[float] = []
    for raw_conf, word in zip(word_data.get("conf", []), word_data.get("text", [])):
        if str(word).strip():
            try:
                val = float(raw_conf)
                if val >= 0.0:
                    confidences.append(val)
            except (TypeError, ValueError):
                continue

    mean_conf = round(sum(confidences) / len(confidences), 2) if confidences else 0.0
    return raw_text.strip(), mean_conf


def extract_document_pages(
    *,
    file_path: Path,
    mime_type: str,
) -> OCRDocumentResult:
    """
    Extract per-page text and OCR confidence from a decrypted temporary file on disk.
    - PDF: extracts embedded text per page via PyMuPDF; renders pages lacking sufficient
      embedded text into raster images and runs OpenCV + Tesseract OCR.
    - JPG / JPEG / PNG: decodes with OpenCV, preprocesses, and runs Tesseract OCR.
    Never invents missing text or values.
    """
    norm_mime = (mime_type or "").lower()
    tesseract_cmd = resolve_tesseract_binary()

    if norm_mime in {"image/jpeg", "image/jpg", "image/png"}:
        try:
            raw_bytes = file_path.read_bytes()
            bgr = decode_image_bytes(raw_bytes)
        except ImagePreprocessingError as exc:
            raise OCRExtractionError(f"Unreadable image file: {exc}") from exc

        if not tesseract_cmd:
            raise TesseractUnavailableError(
                "Tesseract OCR executable (tesseract.exe) is not installed on this machine. "
                "Install Tesseract OCR and set TESSERACT_CMD or PATH to process JPG/PNG reports."
            )

        rotated_deg = _detect_osd_rotation(bgr, tesseract_cmd)
        if rotated_deg:
            bgr = rotate_image_by_angle(bgr, rotated_deg)

        try:
            processed, metrics = preprocess_image_for_ocr(bgr, orientation_rotated_deg=rotated_deg)
        except ImagePreprocessingError as exc:
            raise OCRExtractionError(f"Unreadable image file: {exc}") from exc

        text, conf = _run_tesseract_on_gray(processed, tesseract_cmd)
        warnings: list[str] = []
        if not text:
            warnings.append("OCR produced empty output for the uploaded image. Please upload a clearer photo.")
        if metrics.is_low_quality:
            warnings.append(
                "Low image sharpness or contrast detected. Please upload a brighter, sharper image or verify extracted fields manually."
            )
        if conf < 60.0 and text:
            warnings.append(
                f"Low OCR confidence ({conf:.1f}%). Please review and manually confirm uncertain text and numbers."
            )

        return OCRDocumentResult(
            ocr_engine="opencv+tesseract",
            page_count=1,
            average_confidence=conf,
            pages=[
                OCRPageResult(
                    page_number=1,
                    source_mode="image_ocr",
                    text=text,
                    confidence=conf,
                    low_quality_image=metrics.is_low_quality,
                    blur_variance=metrics.blur_variance,
                    skew_angle_deg=metrics.skew_angle_deg,
                    orientation_rotated_deg=metrics.orientation_rotated_deg,
                    perspective_corrected=metrics.perspective_corrected,
                )
            ],
            warnings=warnings,
        )

    if norm_mime != "application/pdf":
        raise OCRExtractionError(f"Unsupported MIME type for OCR processing: {mime_type}")

    try:
        pdf_bytes = file_path.read_bytes()
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise OCRExtractionError("Unable to open PDF document (corrupted or malformed).") from exc

    try:
        if len(doc) == 0:
            raise OCRExtractionError("PDF document contains zero pages.")

        pages: list[OCRPageResult] = []
        warnings = []
        used_embedded = False
        used_tesseract = False

        for idx, page in enumerate(doc, start=1):
            embedded_text = (page.get_text("text") or "").strip()
            # Prefer any embedded text; short result rows can still be complete digital text.
            if embedded_text:
                used_embedded = True
                pages.append(
                    OCRPageResult(
                        page_number=idx,
                        source_mode="pdf_embedded_text",
                        text=embedded_text,
                        confidence=98.0,
                    )
                )
                continue

            # Scanned PDF page: render to image and run OpenCV + Tesseract
            pix = page.get_pixmap(dpi=220)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            if pix.n == 4:
                bgr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
            elif pix.n == 1:
                bgr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
            else:
                bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)

            processed, metrics = preprocess_image_for_ocr(bgr)
            if not tesseract_cmd:
                raise TesseractUnavailableError(
                    "Scanned PDF page requires Tesseract OCR (tesseract.exe), which is not installed on this machine."
                )

            used_tesseract = True
            ocr_text, ocr_conf = _run_tesseract_on_gray(processed, tesseract_cmd)
            if not ocr_text:
                warnings.append(f"OCR produced empty text on PDF page {idx}.")
            pages.append(
                OCRPageResult(
                    page_number=idx,
                    source_mode="pdf_scanned_ocr",
                    text=ocr_text,
                    confidence=ocr_conf,
                    low_quality_image=metrics.is_low_quality,
                    blur_variance=metrics.blur_variance,
                    skew_angle_deg=metrics.skew_angle_deg,
                )
            )

        confs = [p.confidence for p in pages if p.confidence is not None]
        avg_conf = round(sum(confs) / len(confs), 2) if confs else None

        if used_embedded and used_tesseract:
            engine = "pymupdf+opencv+tesseract"
        elif used_tesseract:
            engine = "pymupdf_render+opencv+tesseract"
        else:
            engine = "pymupdf_embedded_text"

        return OCRDocumentResult(
            ocr_engine=engine,
            page_count=len(pages),
            average_confidence=avg_conf,
            pages=pages,
            warnings=warnings,
        )
    finally:
        doc.close()
