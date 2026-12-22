from dataclasses import dataclass
from io import BytesIO
from typing import Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps


class ImagePreprocessingError(ValueError):
    """Raised when an image buffer cannot be decoded or preprocessed."""


@dataclass(frozen=True)
class PreprocessingMetrics:
    width: int
    height: int
    blur_variance: float
    contrast_std: float
    skew_angle_deg: float
    is_low_quality: bool
    orientation_rotated_deg: int = 0
    perspective_corrected: bool = False


def decode_image_bytes(image_bytes: bytes) -> np.ndarray:
    """Decode raw JPG/JPEG/PNG bytes into an OpenCV BGR array, honoring EXIF orientation."""
    if not image_bytes:
        raise ImagePreprocessingError("Empty image buffer.")
    try:
        with Image.open(BytesIO(image_bytes)) as pil_img:
            transposed = ImageOps.exif_transpose(pil_img)
            rgb = transposed.convert("RGB")
            return cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2BGR)
    except Exception:
        # Fallback directly to OpenCV decode
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            raise ImagePreprocessingError("Unreadable or corrupted image bytes.")
        return img


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def try_perspective_correction(image_bgr: np.ndarray) -> Tuple[np.ndarray, bool]:
    """
    Attempt best-effort 4-point perspective warp if a clear document sheet occupies
    between 25% and 95% of the image area. Returns original image if uncertain.
    """
    h, w = image_bgr.shape[:2]
    total_area = float(h * w)
    if total_area <= 0:
        return image_bgr, False

    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if len(image_bgr.shape) == 3 else image_bgr
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edged = cv2.Canny(blurred, 50, 150)
    contours, _ = cv2.findContours(edged, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]

    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < total_area * 0.25 or area > total_area * 0.95:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        if len(approx) == 4:
            rect = _order_quad_points(approx.reshape(4, 2).astype("float32"))
            (tl, tr, br, bl) = rect
            max_w = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
            max_h = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
            if max_w < 200 or max_h < 200:
                continue
            dst = np.array(
                [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
                dtype="float32",
            )
            matrix = cv2.getPerspectiveTransform(rect, dst)
            warped = cv2.warpPerspective(image_bgr, matrix, (max_w, max_h))
            return warped, True

    return image_bgr, False


def rotate_image_by_angle(image: np.ndarray, angle_deg: int) -> np.ndarray:
    """Rotate image clockwise by 90, 180, or 270 degrees."""
    norm = angle_deg % 360
    if norm == 90:
        return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    if norm == 180:
        return cv2.rotate(image, cv2.ROTATE_180)
    if norm == 270:
        return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return image


def estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate document skew angle in degrees using foreground pixel minAreaRect."""
    inv = cv2.bitwise_not(gray)
    _, thresh = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 50:
        return 0.0
    angle = float(cv2.minAreaRect(coords)[-1])
    if angle < -45.0:
        angle = -(90.0 + angle)
    else:
        angle = -angle
    if abs(angle) > 15.0:
        return 0.0
    return round(angle, 2)


def preprocess_image_for_ocr(
    image_bgr: np.ndarray,
    *,
    orientation_rotated_deg: int = 0,
    enable_perspective: bool = True,
) -> Tuple[np.ndarray, PreprocessingMetrics]:
    """
    OpenCV preprocessing pipeline for printed medical reports and mobile captures:
    1. Best-effort 4-point document perspective correction when clear sheet detected.
    2. Upscale low-resolution scans so small lab digits remain clear.
    3. Convert to grayscale and measure sharpness/contrast.
    4. Apply non-local means noise reduction.
    5. Correct document skew when tilt >= 0.4 deg.
    6. Apply CLAHE contrast enhancement and adaptive Gaussian thresholding.
    """
    if image_bgr is None or image_bgr.size == 0:
        raise ImagePreprocessingError("Invalid empty image array.")

    perspective_corrected = False
    if enable_perspective and len(image_bgr.shape) == 3:
        image_bgr, perspective_corrected = try_perspective_correction(image_bgr)

    h, w = image_bgr.shape[:2]
    if max(h, w) < 1400:
        scale = 1400.0 / float(max(h, w))
        image_bgr = cv2.resize(image_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        h, w = image_bgr.shape[:2]

    if len(image_bgr.shape) == 3:
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    else:
        gray = image_bgr

    blur_variance = round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 2)
    contrast_std = round(float(np.std(gray)), 2)

    denoised = cv2.fastNlMeansDenoising(gray, None, h=10, templateWindowSize=7, searchWindowSize=21)

    skew_angle = estimate_skew_angle(denoised)
    if abs(skew_angle) >= 0.4:
        center = (w // 2, h // 2)
        rot_matrix = cv2.getRotationMatrix2D(center, skew_angle, 1.0)
        denoised = cv2.warpAffine(
            denoised,
            rot_matrix,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(denoised)

    thresholded = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )

    metrics = PreprocessingMetrics(
        width=int(w),
        height=int(h),
        blur_variance=blur_variance,
        contrast_std=contrast_std,
        skew_angle_deg=skew_angle,
        is_low_quality=bool(blur_variance < 35.0 or contrast_std < 18.0),
        orientation_rotated_deg=orientation_rotated_deg,
        perspective_corrected=perspective_corrected,
    )
    return thresholded, metrics
