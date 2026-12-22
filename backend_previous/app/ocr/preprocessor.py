from dataclasses import dataclass
from typing import Tuple
import cv2
import numpy as np


@dataclass
class ImageQualityMetrics:
    width: int
    height: int
    blur_score: float
    contrast_std: float
    skew_angle_deg: float
    is_low_quality: bool


def decode_image_bytes(image_bytes: bytes) -> np.ndarray:
    """Decode raw PNG/JPG bytes into an OpenCV BGR image array."""
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Unable to decode image file. Ensure it is a valid JPG or PNG.")
    return img


def estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate document skew angle using minimum-area bounding box on inverted text pixels."""
    inv = cv2.bitwise_not(gray)
    _, thresh = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 50:
        return 0.0
    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle
    # Ignore extreme angles likely caused by graphic borders
    if abs(angle) > 15.0:
        return 0.0
    return float(round(angle, 2))


def preprocess_for_ocr(image_bgr: np.ndarray) -> Tuple[np.ndarray, ImageQualityMetrics]:
    """
    OpenCV preprocessing pipeline for printed medical reports:
    1. Upscale low-resolution scans so small lab digits remain legible.
    2. Convert to grayscale and measure Laplacian sharpness & contrast.
    3. Denoise while preserving edges.
    4. Deskew tilted camera captures.
    5. Apply CLAHE contrast enhancement + Otsu/adaptive binarization.
    """
    h, w = image_bgr.shape[:2]
    if max(h, w) < 1400:
        scale = 1400.0 / max(h, w)
        image_bgr = cv2.resize(image_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        h, w = image_bgr.shape[:2]

    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    blur_score = float(round(cv2.Laplacian(gray, cv2.CV_64F).var(), 2))
    contrast_std = float(round(float(np.std(gray)), 2))

    denoised = cv2.fastNlMeansDenoising(gray, None, h=10, templateWindowSize=7, searchWindowSize=21)

    skew_angle = estimate_skew_angle(denoised)
    if abs(skew_angle) >= 0.4:
        center = (w // 2, h // 2)
        matrix = cv2.getRotationMatrix2D(center, skew_angle, 1.0)
        denoised = cv2.warpAffine(
            denoised, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
        )

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(denoised)

    # Adaptive thresholding handles uneven phone-camera lighting cleanly
    binary = cv2.adaptiveThreshold(
        enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
    )

    metrics = ImageQualityMetrics(
        width=int(w),
        height=int(h),
        blur_score=blur_score,
        contrast_std=contrast_std,
        skew_angle_deg=skew_angle,
        is_low_quality=bool(blur_score < 45.0 or contrast_std < 22.0),
    )
    return binary, metrics
