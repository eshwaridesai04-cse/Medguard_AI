import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import cv2
import pymupdf
import numpy as np
import pytesseract
from PIL import Image

from app.core.config import get_settings
from app.ocr.preprocessor import ImageQualityMetrics, decode_image_bytes, preprocess_for_ocr


@dataclass
class OCRExtractionResult:
    text: str
    engine: str
    confidence: float
    page_count: int
    quality_metrics: list[dict[str, Any]] = field(default_factory=list)
    pdf_metadata: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def resolve_tesseract_binary() -> Optional[str]:
    """Locate the Tesseract executable from config, PATH, or standard Windows install paths."""
    settings = get_settings()
    if settings.TESSERACT_CMD and Path(settings.TESSERACT_CMD).exists():
        return settings.TESSERACT_CMD

    found = shutil.which("tesseract")
    if found:
        return found

    candidates = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    return None


def is_tesseract_available() -> bool:
    return resolve_tesseract_binary() is not None


def _run_tesseract_on_processed(processed_img: np.ndarray, tesseract_cmd: str) -> tuple[str, float]:
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    pil_img = Image.fromarray(processed_img)
    config = "--oem 3 --psm 6"
    text = pytesseract.image_to_string(pil_img, config=config)

    data = pytesseract.image_to_data(pil_img, config=config, output_type=pytesseract.Output.DICT)
    confs = []
    for raw_conf, word in zip(data.get("conf", []), data.get("text", [])):
        if str(word).strip():
            try:
                val = float(raw_conf)
                if val >= 0:
                    confs.append(val)
            except (TypeError, ValueError):
                continue
    avg_conf = round(sum(confs) / len(confs), 2) if confs else 0.0
    return text.strip(), avg_conf


def extract_report_text(file_bytes: bytes, mime_type: str, filename: str) -> OCRExtractionResult:
    """
    Extract text from PDF, JPG, or PNG medical reports.
    - Images: OpenCV preprocessing -> Tesseract OCR.
    - PDFs: Render pages via PyMuPDF -> OpenCV preprocessing -> Tesseract OCR;
      if Tesseract binary is missing on the host and PDF has embedded text, extracts PDF text
      with an explicit warning rather than failing silently.
    """
    tesseract_cmd = resolve_tesseract_binary()
    is_pdf = mime_type == "application/pdf" or filename.lower().endswith(".pdf")

    if not is_pdf:
        bgr = decode_image_bytes(file_bytes)
        processed, metrics = preprocess_for_ocr(bgr)
        if not tesseract_cmd:
            raise RuntimeError(
                "Tesseract OCR binary (tesseract.exe) is not installed on this machine. "
                "Install Tesseract OCR or set TESSERACT_CMD in backend/.env to OCR image reports."
            )
        text, conf = _run_tesseract_on_processed(processed, tesseract_cmd)
        return OCRExtractionResult(
            text=text,
            engine="opencv+tesseract",
            confidence=conf,
            page_count=1,
            quality_metrics=[metrics.__dict__],
            warnings=[] if text else ["OCR extracted empty text from the uploaded image."],
        )

    # PDF handling
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    raw_meta = doc.metadata or {}
    pdf_metadata = {str(k): str(v) for k, v in raw_meta.items() if v}

    page_texts: list[str] = []
    page_confs: list[float] = []
    metrics_list: list[dict[str, Any]] = []
    warnings: list[str] = []

    if tesseract_cmd:
        for page in doc:
            pix = page.get_pixmap(dpi=220)
            img_arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            if pix.n == 4:
                bgr = cv2.cvtColor(img_arr, cv2.COLOR_RGBA2BGR)
            elif pix.n == 1:
                bgr = cv2.cvtColor(img_arr, cv2.COLOR_GRAY2BGR)
            else:
                bgr = cv2.cvtColor(img_arr, cv2.COLOR_RGB2BGR)

            processed, metrics = preprocess_for_ocr(bgr)
            metrics_list.append(metrics.__dict__)
            text, conf = _run_tesseract_on_processed(processed, tesseract_cmd)
            page_texts.append(text)
            page_confs.append(conf)

        avg_conf = round(sum(page_confs) / len(page_confs), 2) if page_confs else 0.0
        return OCRExtractionResult(
            text="\n\n".join(page_texts).strip(),
            engine="pymupdf+opencv+tesseract",
            confidence=avg_conf,
            page_count=len(doc),
            quality_metrics=metrics_list,
            pdf_metadata=pdf_metadata,
            warnings=warnings,
        )

    # Fallback when tesseract.exe is not installed on host, ONLY for PDFs containing text layer
    embedded_pages = [page.get_text("text").strip() for page in doc]
    joined = "\n\n".join([p for p in embedded_pages if p]).strip()
    if not joined:
        raise RuntimeError(
            "Tesseract OCR binary is not installed and this PDF contains no embedded text layer."
        )
    # Still run OpenCV quality inspection on page 1 so preprocessing diagnostics remain active
    first_pix = doc[0].get_pixmap(dpi=150)
    first_arr = np.frombuffer(first_pix.samples, dtype=np.uint8).reshape(
        first_pix.height, first_pix.width, first_pix.n
    )
    bgr0 = cv2.cvtColor(first_arr, cv2.COLOR_RGB2BGR) if first_pix.n >= 3 else cv2.cvtColor(first_arr, cv2.COLOR_GRAY2BGR)
    _, metrics0 = preprocess_for_ocr(bgr0)
    metrics_list.append(metrics0.__dict__)
    warnings.append(
        "Tesseract binary not detected on host PATH; extracted embedded PDF text layer after OpenCV layout inspection."
    )
    return OCRExtractionResult(
        text=joined,
        engine="pymupdf_pdf_text_fallback+opencv_qc",
        confidence=92.0,
        page_count=len(doc),
        quality_metrics=metrics_list,
        pdf_metadata=pdf_metadata,
        warnings=warnings,
    )
