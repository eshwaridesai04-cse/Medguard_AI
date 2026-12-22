from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
import uuid

from app.ai.data_validation import (
    _UNIT_CONVERSIONS,
    _UNIT_SYNONYMS,
    normalize_parameter_name,
)
from app.core.config import get_settings

LONGITUDINAL_MEDICAL_DISCLAIMER = (
    "Longitudinal tracking is for informational organization only and does not constitute a medical diagnosis, "
    "prescription, or treatment recommendation. Laboratory reference ranges and clinical significance depend on "
    "individual circumstances; please discuss results or persistent changes with a qualified healthcare professional."
)


@dataclass(frozen=True)
class RawLongitudinalMeasurement:
    """Input record hydrated from PostgreSQL Measurement + Report rows."""

    measurement_id: uuid.UUID
    report_id: uuid.UUID
    report_filename: str
    report_uploaded_at: datetime
    raw_test_name: str
    numerical_value: Optional[float]
    original_value_text: str
    unit: Optional[str]
    reference_min: Optional[float]
    reference_max: Optional[float]
    reference_range_text: Optional[str]
    measured_at: Optional[datetime]
    extraction_confidence: Optional[float]
    needs_manual_confirmation: bool
    patient_confirmed: bool
    confirmation_notes: Optional[str]
    condition_key: Optional[str] = None
    condition_label: Optional[str] = None


@dataclass(frozen=True)
class NormalizedLongitudinalPoint:
    measurement_id: uuid.UUID
    report_id: uuid.UUID
    report_filename: str
    measured_at: datetime
    date_label: str
    date_source: str  # measured_at | report_uploaded_at_fallback
    canonical_parameter: str
    original_test_name: str
    value: Optional[float]
    unit: Optional[str]
    original_value: Optional[float]
    original_value_text: str
    original_unit: Optional[str]
    reference_min: Optional[float]
    reference_max: Optional[float]
    reference_range_text: Optional[str]
    original_reference_min: Optional[float]
    original_reference_max: Optional[float]
    is_outside_reference_range: Optional[bool]
    reference_status: str  # within_reference_range | below_reference_range | above_reference_range | reference_range_not_supplied
    patient_confirmed: bool
    needs_manual_confirmation: bool
    extraction_confidence: Optional[float]
    comparable: bool
    unit_compatibility_status: str  # compatible | missing_unit | incompatible_unit | non_numeric
    compatibility_note: Optional[str] = None
    included_in_trend: bool = True
    exclusion_reason: Optional[str] = None
    condition_key: Optional[str] = None
    condition_label: Optional[str] = None
    is_confirmed: bool = False
    verification_status: str = "awaiting_confirmation"


@dataclass(frozen=True)
class LongitudinalChangeAlert:
    alert_id: str
    parameter: str
    alert_type: str  # outside_reference_range | significant_change | repeated_trend | incompatible_units
    severity: str  # info | attention
    title: str
    explanation: str
    guidance: str
    report_id: Optional[uuid.UUID] = None
    measured_at: Optional[datetime] = None


@dataclass
class ParameterLongitudinalSummary:
    parameter: str
    canonical_unit: Optional[str]
    confirmed_readings_count: int
    comparable_readings_count: int
    excluded_unconfirmed_count: int
    incompatible_readings_count: int
    missing_historical_measurements: bool
    previous_value: Optional[float]
    previous_unit: Optional[str]
    previous_date: Optional[datetime]
    latest_confirmed_value: Optional[float]
    latest_unit: Optional[str]
    latest_date: Optional[datetime]
    absolute_change: Optional[float]
    percentage_change: Optional[float]
    direction: str  # increased | decreased | unchanged | single_reading_only | no_confirmed_readings | incomparable
    latest_reference_status: str
    is_latest_outside_reference_range: Optional[bool]
    latest_reference_min: Optional[float]
    latest_reference_max: Optional[float]
    latest_reference_range_text: Optional[str]
    min_value: Optional[float]
    max_value: Optional[float]
    mean_value: Optional[float]
    span_days: Optional[int]
    trend_note: str
    clinical_change_assessment: str = "insufficient_data"  # favorable | unfavorable | clinically_uncertain | insufficient_data
    change_insight_text: str = ""
    consultation_recommended: bool = False
    consultation_urgency: str = "none"  # none | routine | urgent
    consultation_reason: Optional[str] = None
    data_points: list[NormalizedLongitudinalPoint] = field(default_factory=list)
    excluded_unconfirmed_points: list[NormalizedLongitudinalPoint] = field(default_factory=list)
    alerts: list[LongitudinalChangeAlert] = field(default_factory=list)


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def normalize_unit_for_parameter(
    canonical_param: str,
    raw_unit: Optional[str],
    value: Optional[float],
    ref_min: Optional[float],
    ref_max: Optional[float],
) -> tuple[Optional[str], Optional[float], Optional[float], Optional[float], bool]:
    """
    Normalize known compatible units via verified conversion factors.
    Returns (target_unit, converted_value, converted_ref_min, converted_ref_max, recognized_unit).
    Never invents conversion factors or replaces original fields.
    """
    if not raw_unit or not raw_unit.strip():
        return None, value, ref_min, ref_max, False

    raw_key = raw_unit.strip().lower().replace(" ", "")
    synonym_unit = _UNIT_SYNONYMS.get(raw_key)
    syn_key = synonym_unit.lower().replace(" ", "") if synonym_unit else raw_key

    conv = _UNIT_CONVERSIONS.get((canonical_param, raw_key)) or _UNIT_CONVERSIONS.get(
        (canonical_param, syn_key)
    )
    if conv is not None:
        target_unit, factor = conv
        c_val = round(value * factor, 4) if value is not None else None
        c_min = round(ref_min * factor, 4) if ref_min is not None else None
        c_max = round(ref_max * factor, 4) if ref_max is not None else None
        return target_unit, c_val, c_min, c_max, True

    if synonym_unit is not None:
        c_val = round(value, 4) if value is not None else None
        c_min = round(ref_min, 4) if ref_min is not None else None
        c_max = round(ref_max, 4) if ref_max is not None else None
        return synonym_unit, c_val, c_min, c_max, True

    return raw_unit.strip(), (round(value, 4) if value is not None else None), ref_min, ref_max, False


def evaluate_reference_range(
    value: Optional[float],
    ref_min: Optional[float],
    ref_max: Optional[float],
) -> tuple[str, Optional[bool]]:
    """Evaluate value strictly against the laboratory-supplied reference range."""
    if value is None or (ref_min is None and ref_max is None):
        return "reference_range_not_supplied", None
    if ref_min is not None and value < ref_min:
        return "below_reference_range", True
    if ref_max is not None and value > ref_max:
        return "above_reference_range", True
    return "within_reference_range", False


def _is_eligible_for_finalized_trend(rec: RawLongitudinalMeasurement, low_conf_threshold: float) -> tuple[bool, Optional[str]]:
    """
    Requirement 3: Exclude unconfirmed or low-confidence OCR values from finalized
    trends until manually confirmed (`patient_confirmed=True`).
    """
    if rec.numerical_value is None:
        return False, "non_numeric_measurement_value"
    if not rec.patient_confirmed:
        if rec.needs_manual_confirmation or (
            rec.extraction_confidence is not None and rec.extraction_confidence < low_conf_threshold
        ):
            return False, "low_ocr_confidence_pending_confirmation"
        return False, "unconfirmed_ocr_measurement"
    if rec.needs_manual_confirmation:
        return False, "pending_manual_confirmation"
    return True, None


def _pick_baseline_unit(candidates: list[Optional[str]]) -> Optional[str]:
    non_empty = [u for u in candidates if u]
    if not non_empty:
        return None
    counts: dict[str, int] = {}
    for u in non_empty:
        counts[u] = counts.get(u, 0) + 1
    # Prefer highest frequency, breaking ties by earliest unit seen
    best_unit = non_empty[0]
    best_count = counts[best_unit]
    for u in non_empty:
        if counts[u] > best_count:
            best_unit = u
            best_count = counts[u]
    return best_unit


def build_parameter_longitudinal_summary(
    canonical_param: str,
    records: list[RawLongitudinalMeasurement],
) -> ParameterLongitudinalSummary:
    """
    Compute unit normalization, chronological comparison, reference evaluation,
    and calm non-diagnostic alerts for a single clinical parameter.
    """
    settings = get_settings()
    low_conf_threshold = settings.OCR_LOW_CONFIDENCE_THRESHOLD

    # Chronological order strictly ascending by test date (with uploaded_at fallback)
    ordered = sorted(
        records,
        key=lambda r: (
            _to_utc(r.measured_at or r.report_uploaded_at),
            _to_utc(r.report_uploaded_at),
            str(r.measurement_id),
        ),
    )

    confirmed_raw: list[RawLongitudinalMeasurement] = []
    excluded_points: list[NormalizedLongitudinalPoint] = []

    for rec in ordered:
        eligible, excl_reason = _is_eligible_for_finalized_trend(rec, low_conf_threshold)
        eff_dt = _to_utc(rec.measured_at or rec.report_uploaded_at)
        d_source = "measured_at" if rec.measured_at is not None else "report_uploaded_at_fallback"
        norm_unit, norm_val, norm_rmin, norm_rmax, _ = normalize_unit_for_parameter(
            canonical_param, rec.unit, rec.numerical_value, rec.reference_min, rec.reference_max
        )
        ref_status, outside_flag = evaluate_reference_range(
            rec.numerical_value, rec.reference_min, rec.reference_max
        )
        if not eligible:
            excluded_points.append(
                NormalizedLongitudinalPoint(
                    measurement_id=rec.measurement_id,
                    report_id=rec.report_id,
                    report_filename=rec.report_filename,
                    measured_at=eff_dt,
                    date_label=eff_dt.strftime("%Y-%m-%d"),
                    date_source=d_source,
                    canonical_parameter=canonical_param,
                    original_test_name=rec.raw_test_name,
                    value=norm_val,
                    unit=norm_unit,
                    original_value=rec.numerical_value,
                    original_value_text=rec.original_value_text,
                    original_unit=rec.unit,
                    reference_min=norm_rmin,
                    reference_max=norm_rmax,
                    reference_range_text=rec.reference_range_text,
                    original_reference_min=rec.reference_min,
                    original_reference_max=rec.reference_max,
                    is_outside_reference_range=outside_flag,
                    reference_status=ref_status,
                    patient_confirmed=rec.patient_confirmed,
                    needs_manual_confirmation=rec.needs_manual_confirmation,
                    extraction_confidence=rec.extraction_confidence,
                    comparable=False,
                    unit_compatibility_status="pending_confirmation",
                    compatibility_note="Excluded from finalized longitudinal trends until manually confirmed.",
                    included_in_trend=False,
                    exclusion_reason=excl_reason,
                    condition_key=rec.condition_key,
                    condition_label=rec.condition_label,
                    is_confirmed=False,
                    verification_status="awaiting_confirmation",
                )
            )
        else:
            confirmed_raw.append(rec)

    pre_normalized = [
        (
            rec,
            normalize_unit_for_parameter(
                canonical_param, rec.unit, rec.numerical_value, rec.reference_min, rec.reference_max
            ),
        )
        for rec in confirmed_raw
    ]
    baseline_unit = _pick_baseline_unit([n[0] for _, n in pre_normalized])

    final_points: list[NormalizedLongitudinalPoint] = []
    comparable_points: list[NormalizedLongitudinalPoint] = []
    incompatible_count = 0

    for rec, (norm_unit, norm_val, norm_rmin, norm_rmax, _recognized) in pre_normalized:
        eff_dt = _to_utc(rec.measured_at or rec.report_uploaded_at)
        d_source = "measured_at" if rec.measured_at is not None else "report_uploaded_at_fallback"

        if baseline_unit is None:
            comparable = norm_val is not None and norm_unit is None
            compat_status = "missing_unit" if norm_unit is None else "compatible"
            compat_note = "Measurement unit not specified on laboratory printout." if norm_unit is None else None
        elif norm_unit is None:
            comparable = False
            compat_status = "missing_unit"
            compat_note = f"Missing unit; cannot verify compatibility against baseline unit '{baseline_unit}'."
            incompatible_count += 1
        elif norm_unit != baseline_unit:
            comparable = False
            compat_status = "incompatible_unit"
            compat_note = (
                f"Unit '{rec.unit}' could not be reliably converted to baseline unit '{baseline_unit}'; "
                "excluded from numeric delta comparison while preserving original reading."
            )
            incompatible_count += 1
        else:
            comparable = norm_val is not None
            compat_status = "compatible"
            compat_note = (
                f"Converted from '{rec.unit}' to '{norm_unit}'."
                if rec.unit and rec.unit.strip() != norm_unit
                else None
            )

        # Evaluate reference range using converted bounds if unit converted, else original bounds
        eval_val = norm_val if comparable else rec.numerical_value
        eval_rmin = norm_rmin if comparable else rec.reference_min
        eval_rmax = norm_rmax if comparable else rec.reference_max
        ref_status, outside_flag = evaluate_reference_range(eval_val, eval_rmin, eval_rmax)

        pt = NormalizedLongitudinalPoint(
            measurement_id=rec.measurement_id,
            report_id=rec.report_id,
            report_filename=rec.report_filename,
            measured_at=eff_dt,
            date_label=eff_dt.strftime("%Y-%m-%d"),
            date_source=d_source,
            canonical_parameter=canonical_param,
            original_test_name=rec.raw_test_name,
            value=norm_val if comparable else rec.numerical_value,
            unit=norm_unit,
            original_value=rec.numerical_value,
            original_value_text=rec.original_value_text,
            original_unit=rec.unit,
            reference_min=norm_rmin,
            reference_max=norm_rmax,
            reference_range_text=rec.reference_range_text,
            original_reference_min=rec.reference_min,
            original_reference_max=rec.reference_max,
            is_outside_reference_range=outside_flag,
            reference_status=ref_status,
            patient_confirmed=rec.patient_confirmed,
            needs_manual_confirmation=rec.needs_manual_confirmation,
            extraction_confidence=rec.extraction_confidence,
            comparable=comparable,
            unit_compatibility_status=compat_status,
            compatibility_note=compat_note,
            included_in_trend=comparable,
            exclusion_reason=None if comparable else compat_status,
            condition_key=rec.condition_key,
            condition_label=rec.condition_label,
            is_confirmed=bool(rec.patient_confirmed),
            verification_status="confirmed" if rec.patient_confirmed else "awaiting_confirmation",
        )
        final_points.append(pt)
        if comparable:
            comparable_points.append(pt)

    alerts: list[LongitudinalChangeAlert] = []
    if incompatible_count > 0:
        alerts.append(
            LongitudinalChangeAlert(
                alert_id=f"{canonical_param.upper().replace(' ', '_')}_INCOMPATIBLE_UNIT",
                parameter=canonical_param,
                alert_type="incompatible_units",
                severity="info",
                title=f"Incompatible unit detected in {canonical_param}",
                explanation=(
                    f"{incompatible_count} confirmed reading(s) used a unit that could not be converted to "
                    f"'{baseline_unit}' and were excluded from numeric change calculation."
                ),
                guidance="Confirm the printed laboratory unit on the source report before comparing values manually.",
            )
        )

    if len(comparable_points) == 0:
        return ParameterLongitudinalSummary(
            parameter=canonical_param,
            canonical_unit=baseline_unit,
            confirmed_readings_count=len(confirmed_raw),
            comparable_readings_count=0,
            excluded_unconfirmed_count=len(excluded_points),
            incompatible_readings_count=incompatible_count,
            missing_historical_measurements=True,
            previous_value=None,
            previous_unit=None,
            previous_date=None,
            latest_confirmed_value=None,
            latest_unit=None,
            latest_date=None,
            absolute_change=None,
            percentage_change=None,
            direction="no_confirmed_readings" if not confirmed_raw else "incomparable",
            latest_reference_status="reference_range_not_supplied",
            is_latest_outside_reference_range=None,
            latest_reference_min=None,
            latest_reference_max=None,
            latest_reference_range_text=None,
            min_value=None,
            max_value=None,
            mean_value=None,
            span_days=None,
            trend_note=(
                "No confirmed comparable measurements are available for finalized trend calculation. "
                "Pending OCR values must be confirmed before appearing in finalized trends."
            ),
            data_points=final_points,
            excluded_unconfirmed_points=excluded_points,
            alerts=alerts,
        )

    latest = comparable_points[-1]
    vals = [p.value for p in comparable_points if p.value is not None]
    min_v = round(min(vals), 4)
    max_v = round(max(vals), 4)
    mean_v = round(sum(vals) / len(vals), 4)
    span_days = (comparable_points[-1].measured_at - comparable_points[0].measured_at).days if len(comparable_points) > 1 else 0

    if len(comparable_points) == 1:
        previous_value = None
        previous_unit = None
        previous_date = None
        abs_change = None
        pct_change = None
        direction = "single_reading_only"
        missing_history = True
        trend_note = (
            f"Only 1 confirmed measurement is available for {canonical_param} ({latest.value} {latest.unit or ''}). "
            "At least 2 confirmed historical measurements are required to compute longitudinal change."
        )
    else:
        prev = comparable_points[-2]
        previous_value = prev.value
        previous_unit = prev.unit
        previous_date = prev.measured_at
        assert latest.value is not None and prev.value is not None
        abs_change = round(latest.value - prev.value, 4)
        if prev.value != 0:
            pct_change = round(((latest.value - prev.value) / abs(prev.value)) * 100.0, 2)
        else:
            pct_change = None

        if abs(abs_change) <= 1e-9:
            direction = "unchanged"
        elif abs_change > 0:
            direction = "increased"
        else:
            direction = "decreased"
        missing_history = False
        pct_str = f" ({pct_change:+.2f}%)" if pct_change is not None else ""
        trend_note = (
            f"{canonical_param} {direction} from {prev.value} to {latest.value} {latest.unit or ''} "
            f"(change {abs_change:+.4g}{pct_str}) between {prev.date_label} and {latest.date_label}. "
            "Directional changes are numerical observations and do not independently indicate clinical improvement or worsening."
        )

    # Alert 1: Outside laboratory-supplied reference range
    if latest.is_outside_reference_range is True:
        if latest.original_unit and latest.unit and latest.original_unit.strip() != latest.unit and latest.reference_min is not None and latest.reference_max is not None:
            range_label = f"{latest.reference_min} - {latest.reference_max} {latest.unit} (printed: {latest.reference_range_text or ''} {latest.original_unit})"
        else:
            range_label = latest.reference_range_text or (
                f"{latest.reference_min} - {latest.reference_max}"
                if latest.reference_min is not None and latest.reference_max is not None
                else str(latest.reference_min if latest.reference_min is not None else latest.reference_max)
            )
        alerts.append(
            LongitudinalChangeAlert(
                alert_id=f"{canonical_param.upper().replace(' ', '_')}_OUT_OF_RANGE",
                parameter=canonical_param,
                alert_type="outside_reference_range",
                severity="attention",
                title=f"{canonical_param} is outside the laboratory reference range",
                explanation=(
                    f"Your latest confirmed reading ({latest.value} {latest.unit or ''}) on {latest.date_label} "
                    f"is {latest.reference_status.replace('_', ' ')} compared with the laboratory's printed range ({range_label}). "
                    "A single reading outside a reference range does not by itself diagnose a medical condition."
                ),
                guidance="Consider reviewing this measurement with a qualified healthcare professional alongside your clinical history.",
                report_id=latest.report_id,
                measured_at=latest.measured_at,
            )
        )

    # Alert 2: Significant numeric change vs previous confirmed reading
    if pct_change is not None and abs(pct_change) >= settings.TREND_SIGNIFICANT_PCT_CHANGE:
        alerts.append(
            LongitudinalChangeAlert(
                alert_id=f"{canonical_param.upper().replace(' ', '_')}_SIGNIFICANT_CHANGE",
                parameter=canonical_param,
                alert_type="significant_change",
                severity="attention",
                title=f"Notable change observed in {canonical_param}",
                explanation=(
                    f"{canonical_param} {direction} by {abs(pct_change):.1f}% compared with your previous confirmed measurement "
                    f"on {previous_date.strftime('%Y-%m-%d') if previous_date else 'earlier date'} "
                    f"(exceeding the {settings.TREND_SIGNIFICANT_PCT_CHANGE:.0f}% change notice threshold). "
                    "Test variations can occur due to hydration, fasting status, timing, or laboratory differences."
                ),
                guidance="Share recent and past reports with a qualified doctor if you have questions about this change.",
                report_id=latest.report_id,
                measured_at=latest.measured_at,
            )
        )

    # Alert 3: Repeated consecutive out-of-range readings (or repeated same-direction out-of-range trend)
    min_streak = max(2, settings.TREND_CONSECUTIVE_ALERT_COUNT)
    if len(comparable_points) >= min_streak:
        tail = comparable_points[-min_streak:]
        if all(p.is_outside_reference_range is True for p in tail):
            alerts.append(
                LongitudinalChangeAlert(
                    alert_id=f"{canonical_param.upper().replace(' ', '_')}_REPEATED_OUT_OF_RANGE",
                    parameter=canonical_param,
                    alert_type="repeated_trend",
                    severity="attention",
                    title=f"Repeated out-of-range readings for {canonical_param}",
                    explanation=(
                        f"The last {min_streak} consecutive confirmed readings for {canonical_param} fell outside "
                        "the supplied laboratory reference ranges."
                    ),
                    guidance="Discuss persistent multi-report patterns with a qualified healthcare professional.",
                    report_id=latest.report_id,
                    measured_at=latest.measured_at,
                )
            )

    # Clinical change assessment (favorable | unfavorable | clinically_uncertain | insufficient_data)
    # Never claim clinical improvement from measurements < 2 days apart or without printed ranges.
    if len(comparable_points) < 2 or previous_value is None or latest.value is None:
        clinical_assessment = "insufficient_data"
        change_insight = (
            f"Only 1 confirmed {canonical_param} reading ({latest.value} {latest.unit or ''}) is recorded. "
            "Upload and confirm another report on a different date to compare changes."
        )
    else:
        prev_pt = comparable_points[-2]
        days_between = (latest.measured_at - prev_pt.measured_at).days
        if abs(days_between) < 2:
            clinical_assessment = "clinically_uncertain"
            change_insight = (
                f"{canonical_param} changed from {previous_value} to {latest.value} {latest.unit or ''} "
                f"over {abs(days_between)} day(s). Measurements taken just 1 day apart reflect normal short-term "
                "or testing variation and cannot be interpreted as a real clinical improvement or worsening."
            )
        elif latest.reference_min is None and latest.reference_max is None:
            clinical_assessment = "clinically_uncertain"
            change_insight = (
                f"{canonical_param} moved from {previous_value} to {latest.value} {latest.unit or ''}, "
                "but no printed reference range was supplied to judge whether this shift is favorable."
            )
        elif prev_pt.is_outside_reference_range and not latest.is_outside_reference_range:
            clinical_assessment = "favorable"
            change_insight = (
                f"{canonical_param} moved from {previous_value} (outside range) to {latest.value} {latest.unit or ''}, "
                "now within the laboratory's printed range. Discuss this progress with your doctor."
            )
        elif not prev_pt.is_outside_reference_range and latest.is_outside_reference_range:
            clinical_assessment = "unfavorable"
            change_insight = (
                f"{canonical_param} moved from {previous_value} (within range) to {latest.value} {latest.unit or ''}, "
                "which is now outside the printed reference range. A clinician review is recommended."
            )
        elif latest.is_outside_reference_range:
            # Both outside range: check if moving closer to the range midpoint
            mid = (
                ((latest.reference_min or 0.0) + (latest.reference_max or 0.0)) / 2.0
                if (latest.reference_min is not None and latest.reference_max is not None)
                else (latest.reference_max or latest.reference_min or 0.0)
            )
            if abs(latest.value - mid) < abs(previous_value - mid):
                clinical_assessment = "clinically_uncertain"
                change_insight = (
                    f"{canonical_param} moved slightly closer to the printed range ({previous_value} → {latest.value} {latest.unit or ''}), "
                    "though it remains outside the reference limits. Your doctor will interpret this over a longer interval."
                )
            else:
                clinical_assessment = "unfavorable"
                change_insight = (
                    f"{canonical_param} moved further outside the printed range ({previous_value} → {latest.value} {latest.unit or ''}). "
                    "Please review this with your doctor."
                )
        else:
            clinical_assessment = "favorable"
            change_insight = (
                f"{canonical_param} remained within the printed reference range ({previous_value} → {latest.value} {latest.unit or ''})."
            )

        # Clinical safeguard for slow-changing markers like HbA1c (~2-3 month window)
        if canonical_param == "HbA1c" and 2 <= abs(days_between) < 84:
            if clinical_assessment == "favorable":
                clinical_assessment = "clinically_uncertain"
            change_insight += (
                f" Note: HbA1c reflects ~2-3 months of average blood sugar, so readings {abs(days_between)} days apart "
                "do not prove definitive long-term control."
            )

    # Doctor consultation recommendation & urgency (never prescribes or claims safety)
    consult_rec = False
    consult_urgency = "none"
    consult_reason: Optional[str] = None
    if latest.is_outside_reference_range is True:
        consult_rec = True
        is_extreme = False
        if latest.value is not None:
            if latest.reference_max is not None and latest.reference_max > 0 and latest.value >= latest.reference_max * 2.5:
                is_extreme = True
            if latest.reference_min is not None and latest.reference_min > 0 and latest.value <= latest.reference_min * 0.45:
                is_extreme = True
        consult_urgency = "urgent" if is_extreme else "routine"
        consult_reason = (
            f"Latest {canonical_param} ({latest.value} {latest.unit or ''}) is {latest.reference_status.replace('_', ' ')} "
            f"(printed range: {latest.reference_range_text or 'per lab report'})."
        )
    elif any(a.alert_type == "significant_change" for a in alerts):
        consult_rec = True
        consult_urgency = "routine"
        consult_reason = f"Notable change observed in {canonical_param} between reports."

    return ParameterLongitudinalSummary(
        parameter=canonical_param,
        canonical_unit=baseline_unit,
        confirmed_readings_count=len(confirmed_raw),
        comparable_readings_count=len(comparable_points),
        excluded_unconfirmed_count=len(excluded_points),
        incompatible_readings_count=incompatible_count,
        missing_historical_measurements=missing_history,
        previous_value=previous_value,
        previous_unit=previous_unit,
        previous_date=previous_date,
        latest_confirmed_value=latest.value,
        latest_unit=latest.unit,
        latest_date=latest.measured_at,
        absolute_change=abs_change,
        percentage_change=pct_change,
        direction=direction,
        latest_reference_status=latest.reference_status,
        is_latest_outside_reference_range=latest.is_outside_reference_range,
        latest_reference_min=latest.reference_min,
        latest_reference_max=latest.reference_max,
        latest_reference_range_text=latest.reference_range_text,
        min_value=min_v,
        max_value=max_v,
        mean_value=mean_v,
        span_days=span_days,
        trend_note=trend_note,
        clinical_change_assessment=clinical_assessment,
        change_insight_text=change_insight,
        consultation_recommended=consult_rec,
        consultation_urgency=consult_urgency,
        consultation_reason=consult_reason,
        data_points=final_points,
        excluded_unconfirmed_points=excluded_points,
        alerts=alerts,
    )


def build_all_parameter_summaries(
    records: list[RawLongitudinalMeasurement],
    *,
    requested_parameters: Optional[list[str]] = None,
) -> list[ParameterLongitudinalSummary]:
    """Group raw records by canonical medical parameter and summarize each longitudinally."""
    grouped: dict[str, list[RawLongitudinalMeasurement]] = {}
    for rec in records:
        canon = normalize_parameter_name(rec.raw_test_name) or rec.raw_test_name.strip()
        grouped.setdefault(canon, []).append(rec)

    if requested_parameters:
        normalized_requested: list[str] = []
        seen_req: set[str] = set()
        for raw_p in requested_parameters:
            for part in raw_p.split(","):
                cleaned = part.strip()
                if cleaned:
                    c_name = normalize_parameter_name(cleaned) or cleaned
                    if c_name not in seen_req:
                        seen_req.add(c_name)
                        normalized_requested.append(c_name)
        target_names = normalized_requested
    else:
        target_names = sorted(grouped.keys())

    return [
        build_parameter_longitudinal_summary(param_name, grouped.get(param_name, []))
        for param_name in target_names
    ]
