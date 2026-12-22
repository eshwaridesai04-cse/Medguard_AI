import json
import logging
import uuid
from datetime import date, datetime, time, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.longitudinal_engine import (
    LONGITUDINAL_MEDICAL_DISCLAIMER,
    LongitudinalChangeAlert,
    ParameterLongitudinalSummary,
    RawLongitudinalMeasurement,
    build_all_parameter_summaries,
)
from app.ai.condition_matching import extract_documented_condition
from app.ai.report_classifier import CATEGORY_DISPLAY_LABELS, SUBTYPE_DISPLAY_LABELS
from app.database.connection import set_rls_user_context
from app.models.consent import ConsentRecord, FamilyAccess
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.report import Report, ReportExtraction
from app.models.user import User
from app.services.audit_service import record_audit_log
from app.services.consent_service import is_consent_active
from app.services.encryption_service import (
    DecryptionIntegrityError,
    EncryptionConfigurationError,
    decrypt_stored_text_payload,
)

logger = logging.getLogger("medguard.longitudinal")


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _fallback_report_condition(report: Report) -> Optional[dict[str, str]]:
    """Derive a dynamic condition/category label from the saved report type when no explicit diagnosis phrase is present."""
    sub = (report.report_subtype or "").strip().lower()
    cat = (report.report_category or "").strip().lower()
    if sub and sub != "unknown":
        label = SUBTYPE_DISPLAY_LABELS.get(sub, sub.replace("_", " ").title())
        return {"condition_key": f"report_type:{sub}", "condition_label": label}
    if cat and cat != "unknown":
        label = CATEGORY_DISPLAY_LABELS.get(cat, cat.replace("_", " ").title())
        return {"condition_key": f"report_type:{cat}", "condition_label": label}
    return None


def _extract_brief_findings(payload: dict) -> Optional[str]:
    sd = payload.get("structured_document")
    if isinstance(sd, dict):
        secs = sd.get("sections")
        if isinstance(secs, dict):
            for key in (
                "impression",
                "findings",
                "detailed_findings",
                "diagnosis",
                "clinical_indication",
                "assessment",
                "medications",
                "procedure_or_hospital_course",
                "recommendations",
                "chief_complaints",
            ):
                val = secs.get(key)
                if isinstance(val, str) and val.strip():
                    txt = " ".join(val.strip().split())
                    return txt[:240] + ("..." if len(txt) > 240 else "")
    return None


def _load_documented_conditions(
    db: Session,
    reports: dict[uuid.UUID, Report],
) -> tuple[dict[uuid.UUID, dict[str, str]], dict[uuid.UUID, Optional[str]]]:
    if not reports:
        return {}, {}

    extraction_rows = db.execute(
        select(ReportExtraction)
        .where(ReportExtraction.report_id.in_(set(reports)))
        .order_by(ReportExtraction.extraction_timestamp.desc())
    ).scalars().all()
    latest_extractions: dict[uuid.UUID, ReportExtraction] = {}
    for extraction in extraction_rows:
        latest_extractions.setdefault(extraction.report_id, extraction)

    conditions: dict[uuid.UUID, dict[str, str]] = {}
    findings_by_report: dict[uuid.UUID, Optional[str]] = {}
    for report_id, report in reports.items():
        extraction = latest_extractions.get(report_id)
        if (
            extraction is None
            or extraction.extraction_status == "failed"
            or extraction.extracted_text_storage_key.startswith("failed_")
        ):
            fallback = _fallback_report_condition(report)
            if fallback:
                conditions[report_id] = fallback
            continue
        try:
            payload_text = decrypt_stored_text_payload(
                storage_key=extraction.extracted_text_storage_key,
                encryption_nonce=extraction.extracted_text_nonce,
                encryption_tag=extraction.extracted_text_tag,
                extraction_id=extraction.id,
                report_id=report.id,
                expected_checksum=extraction.extracted_text_checksum,
            )
        except EncryptionConfigurationError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Encrypted report extraction is unavailable.",
            ) from exc
        except DecryptionIntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Stored report extraction failed integrity validation.",
            ) from exc
        try:
            payload = json.loads(payload_text)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Stored report extraction is not valid JSON.",
            ) from exc

        condition = extract_documented_condition(
            pages=payload.get("pages", []) if isinstance(payload.get("pages"), list) else [],
            structured_document=(
                payload.get("structured_document")
                if isinstance(payload.get("structured_document"), dict)
                else None
            ),
        )
        stored_condition = payload.get("documented_condition")
        if condition is None and (
            isinstance(stored_condition, dict)
            and isinstance(stored_condition.get("condition_key"), str)
            and isinstance(stored_condition.get("condition_label"), str)
        ):
            condition = stored_condition
        if condition is None:
            condition = _fallback_report_condition(report)
        if condition:
            conditions[report_id] = condition
        findings_by_report[report_id] = _extract_brief_findings(payload)
    return conditions, findings_by_report


def _resolve_authorized_target_patient(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
    requested_patient_id: Optional[uuid.UUID],
) -> tuple[uuid.UUID, str, Optional[set[uuid.UUID]]]:
    """
    Strictly derive authorized patient_id from JWT user + active PostgreSQL RLS + consent.
    Never trusts an unverified patient_id from query/request parameters.
    Returns (target_patient_id, access_mode, allowed_report_ids_or_None).
    """
    set_rls_user_context(db, current_user.id)

    if requested_patient_id is None or (
        own_profile is not None and requested_patient_id == own_profile.id
    ):
        if own_profile is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Patient profile not found for authenticated user.",
            )
        return own_profile.id, "owner", None

    # Cross-patient access strictly requires active, non-expired, non-revoked consent
    now_utc = datetime.now(timezone.utc)
    rows = db.execute(
        select(ConsentRecord, FamilyAccess)
        .join(FamilyAccess, FamilyAccess.consent_id == ConsentRecord.id)
        .where(
            ConsentRecord.patient_id == requested_patient_id,
            ConsentRecord.authorized_user_id == current_user.id,
            FamilyAccess.family_user_id == current_user.id,
            FamilyAccess.access_status == "active",
            ConsentRecord.revoked_at.is_(None),
            ConsentRecord.access_scope.in_(("full", "read_measurements")),
        )
    ).all()

    active_consents = [cr for cr, _fa in rows if is_consent_active(cr, now=now_utc)]
    if not active_consents:
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="longitudinal_access_denied",
            resource_type="measurements",
            resource_id=requested_patient_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own or have active measurement-sharing consent for this patient.",
        )

    if any(cr.target_report_id is None for cr in active_consents):
        return requested_patient_id, "consented_reader", None

    allowed_ids = {cr.target_report_id for cr in active_consents if cr.target_report_id is not None}
    return requested_patient_id, "consented_reader", allowed_ids


def fetch_authorized_longitudinal_summaries(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
    requested_patient_id: Optional[uuid.UUID] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    requested_parameters: Optional[list[str]] = None,
    include_unconfirmed: bool = False,
    requested_condition_key: Optional[str] = None,
    include_condition_metadata: bool = False,
) -> dict:
    """
    Query authorized measurements under PostgreSQL RLS, normalize compatible units,
    exclude unconfirmed/low-confidence OCR entries from finalized trends, and compute
    longitudinal comparison metrics and calm non-diagnostic alerts.
    """
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date cannot be after end_date.",
        )

    target_patient_id, access_mode, allowed_report_ids = _resolve_authorized_target_patient(
        db,
        current_user=current_user,
        own_profile=own_profile,
        requested_patient_id=requested_patient_id,
    )

    set_rls_user_context(db, current_user.id)

    # Query measurements enforced by PostgreSQL measurements RLS (owner or read_measurements/full consent)
    meas_stmt = select(Measurement).where(Measurement.patient_id == target_patient_id)
    if allowed_report_ids is not None:
        if not allowed_report_ids:
            meas_rows: list[Measurement] = []
        else:
            meas_stmt = meas_stmt.where(Measurement.report_id.in_(allowed_report_ids))
            meas_rows = list(db.execute(meas_stmt).scalars().all())
    else:
        meas_rows = list(db.execute(meas_stmt).scalars().all())

    # Hydrate all authorized non-deleted reports (including findings-only reports without measurements)
    rep_stmt = select(Report).where(
        Report.patient_id == target_patient_id,
        Report.deleted_at.is_(None),
    )
    if allowed_report_ids is not None:
        if not allowed_report_ids:
            all_rep_rows: list[Report] = []
        else:
            all_rep_rows = list(db.execute(rep_stmt.where(Report.id.in_(allowed_report_ids))).scalars().all())
    else:
        all_rep_rows = list(db.execute(rep_stmt).scalars().all())

    report_map: dict[uuid.UUID, Report] = {rep.id: rep for rep in all_rep_rows}
    soft_deleted_report_ids: set[uuid.UUID] = set()
    missing_report_ids = {m.report_id for m in meas_rows} - set(report_map)
    if missing_report_ids:
        del_rows = list(
            db.execute(
                select(Report).where(
                    Report.patient_id == target_patient_id,
                    Report.id.in_(missing_report_ids),
                )
            )
            .scalars()
            .all()
        )
        for rep in del_rows:
            if rep.deleted_at is not None:
                soft_deleted_report_ids.add(rep.id)
            else:
                report_map[rep.id] = rep

    if include_condition_metadata or requested_condition_key:
        documented_conditions, findings_by_report = _load_documented_conditions(db, report_map)
    else:
        documented_conditions, findings_by_report = {}, {}

    start_bound = datetime.combine(start_date, time.min, tzinfo=timezone.utc) if start_date else None
    end_bound = datetime.combine(end_date, time.max, tzinfo=timezone.utc) if end_date else None

    raw_records: list[RawLongitudinalMeasurement] = []
    considered_report_ids: set[uuid.UUID] = set()

    for m in meas_rows:
        if m.report_id in soft_deleted_report_ids:
            continue
        rep = report_map.get(m.report_id)
        documented_condition = documented_conditions.get(m.report_id)
        if requested_condition_key and (
            documented_condition is None
            or documented_condition["condition_key"] != requested_condition_key
        ):
            continue
        rep_uploaded_at = _to_utc(rep.uploaded_at if rep else m.created_at)
        rep_filename = rep.original_filename if rep else "shared_report"
        effective_dt = _to_utc(m.measured_at or rep_uploaded_at)

        if start_bound is not None and effective_dt < start_bound:
            continue
        if end_bound is not None and effective_dt > end_bound:
            continue

        considered_report_ids.add(m.report_id)
        raw_records.append(
            RawLongitudinalMeasurement(
                measurement_id=m.id,
                report_id=m.report_id,
                report_filename=rep_filename,
                report_uploaded_at=rep_uploaded_at,
                raw_test_name=m.test_name,
                numerical_value=m.numerical_value,
                original_value_text=m.original_value_text,
                unit=m.unit,
                reference_min=m.reference_min,
                reference_max=m.reference_max,
                reference_range_text=m.reference_range_text,
                measured_at=m.measured_at,
                extraction_confidence=m.extraction_confidence,
                needs_manual_confirmation=m.needs_manual_confirmation,
                patient_confirmed=m.patient_confirmed,
                confirmation_notes=m.confirmation_notes,
                condition_key=(
                    documented_condition["condition_key"] if documented_condition else None
                ),
                condition_label=(
                    documented_condition["condition_label"] if documented_condition else None
                ),
            )
        )

    summaries: list[ParameterLongitudinalSummary] = build_all_parameter_summaries(
        raw_records,
        requested_parameters=requested_parameters,
    )

    confirmed_total = sum(s.confirmed_readings_count for s in summaries)
    excluded_total = sum(s.excluded_unconfirmed_count for s in summaries)
    all_alerts: list[LongitudinalChangeAlert] = []
    for s in summaries:
        all_alerts.extend(s.alerts)
        if not include_unconfirmed:
            # Keep pending count accurate while hiding raw unconfirmed point list unless requested
            s.excluded_unconfirmed_points = []

    # Never log medical values or parameter findings
    logger.info(
        "Longitudinal summary built (patient_id=%s, mode=%s, parameters=%d, confirmed=%d, excluded=%d)",
        target_patient_id,
        access_mode,
        len(summaries),
        confirmed_total,
        excluded_total,
    )

    # Build dated report timeline including findings-only reports without measurements
    meas_by_report: dict[uuid.UUID, list[Measurement]] = {}
    for m in meas_rows:
        if m.report_id not in soft_deleted_report_ids:
            meas_by_report.setdefault(m.report_id, []).append(m)

    report_timeline: list[dict] = []
    for rep_id, rep in report_map.items():
        cond = documented_conditions.get(rep_id)
        if requested_condition_key and (cond is None or cond["condition_key"] != requested_condition_key):
            continue
        rep_meas = meas_by_report.get(rep_id, [])
        if rep.report_category == "unknown" and not rep_meas and not findings_by_report.get(rep_id):
            continue
        rep_dt = next((m.measured_at for m in rep_meas if m.measured_at is not None), None)
        eff_rep_dt = _to_utc(rep_dt or rep.uploaded_at)
        if start_bound is not None and eff_rep_dt < start_bound:
            continue
        if end_bound is not None and eff_rep_dt > end_bound:
            continue
        conf_cnt = sum(1 for m in rep_meas if m.patient_confirmed)
        pend_cnt = sum(1 for m in rep_meas if not m.patient_confirmed)
        report_timeline.append(
            {
                "report_id": rep.id,
                "report_filename": rep.original_filename,
                "report_category": rep.report_category or "unknown",
                "report_subtype": rep.report_subtype or "unknown",
                "condition_key": cond["condition_key"] if cond else None,
                "condition_label": cond["condition_label"] if cond else None,
                "date_label": rep.report_date_text or eff_rep_dt.strftime("%Y-%m-%d"),
                "date_source": "measured_at" if rep_dt is not None else "report_uploaded_at_fallback",
                "measurements_count": len(rep_meas),
                "confirmed_measurements_count": conf_cnt,
                "pending_measurements_count": pend_cnt,
                "findings_summary": findings_by_report.get(rep_id),
                "recorded_parameters": [m.test_name for m in rep_meas],
                "_sort_ts": eff_rep_dt,
            }
        )
    report_timeline.sort(key=lambda item: item["_sort_ts"])
    for item in report_timeline:
        item.pop("_sort_ts", None)

    return {
        "patient_id": target_patient_id,
        "access_mode": access_mode,
        "disclaimer": LONGITUDINAL_MEDICAL_DISCLAIMER,
        "total_reports_considered": len(considered_report_ids),
        "confirmed_measurements_count": confirmed_total,
        "excluded_unconfirmed_count": excluded_total,
        "summaries": summaries,
        "alerts": all_alerts,
        "report_timeline": report_timeline,
    }
