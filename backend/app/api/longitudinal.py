import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database.connection import get_db, set_rls_user_context
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.longitudinal import (
    LongitudinalAlertDTO,
    LongitudinalFilterMetadata,
    LongitudinalHealthHistoryResponse,
    LongitudinalHealthSummaryResponse,
    LongitudinalPointDTO,
    LongitudinalTrendsResponse,
    ParameterHealthHistoryResponse,
    ParameterLongitudinalSeriesDTO,
    ParameterSummarySnapshotDTO,
    ParameterTrendGraphDTO,
    RechartsTrendPointDTO,
    ReportTimelineItemDTO,
)
from app.services.audit_service import record_audit_log
from app.services.longitudinal_service import fetch_authorized_longitudinal_summaries

router = APIRouter(prefix="/api/patients", tags=["Longitudinal Patient Health Tracking"])


def _get_optional_patient_profile(db: Session, user: User) -> PatientProfile | None:
    set_rls_user_context(db, user.id)
    return db.execute(
        select(PatientProfile).where(PatientProfile.user_id == user.id)
    ).scalar_one_or_none()


def _to_series_dto(summary) -> ParameterLongitudinalSeriesDTO:
    return ParameterLongitudinalSeriesDTO(
        parameter=summary.parameter,
        canonical_unit=summary.canonical_unit,
        confirmed_readings_count=summary.confirmed_readings_count,
        comparable_readings_count=summary.comparable_readings_count,
        excluded_unconfirmed_count=summary.excluded_unconfirmed_count,
        incompatible_readings_count=summary.incompatible_readings_count,
        missing_historical_measurements=summary.missing_historical_measurements,
        previous_value=summary.previous_value,
        previous_unit=summary.previous_unit,
        previous_date=summary.previous_date,
        latest_confirmed_value=summary.latest_confirmed_value,
        latest_unit=summary.latest_unit,
        latest_date=summary.latest_date,
        absolute_change=summary.absolute_change,
        percentage_change=summary.percentage_change,
        direction=summary.direction,
        latest_reference_status=summary.latest_reference_status,
        is_latest_outside_reference_range=summary.is_latest_outside_reference_range,
        latest_reference_min=summary.latest_reference_min,
        latest_reference_max=summary.latest_reference_max,
        latest_reference_range_text=summary.latest_reference_range_text,
        min_value=summary.min_value,
        max_value=summary.max_value,
        mean_value=summary.mean_value,
        span_days=summary.span_days,
        trend_note=summary.trend_note,
        clinical_change_assessment=summary.clinical_change_assessment,
        change_insight_text=summary.change_insight_text,
        consultation_recommended=summary.consultation_recommended,
        consultation_urgency=summary.consultation_urgency,
        consultation_reason=summary.consultation_reason,
        data_points=[LongitudinalPointDTO.model_validate(pt) for pt in summary.data_points],
        excluded_unconfirmed_points=[
            LongitudinalPointDTO.model_validate(pt) for pt in summary.excluded_unconfirmed_points
        ],
        alerts=[LongitudinalAlertDTO.model_validate(a) for a in summary.alerts],
    )


@router.get("/me/health-history", response_model=LongitudinalHealthHistoryResponse)
def get_longitudinal_health_history(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    from_date: Optional[date] = Query(default=None),
    to_date: Optional[date] = Query(default=None),
    parameters: Optional[list[str]] = Query(default=None),
    include_unconfirmed: bool = Query(default=True),
    confirmed_only: bool = Query(default=False),
    condition_key: Optional[str] = Query(default=None, max_length=160),
    condition: Optional[str] = Query(default=None, max_length=160),
    disease: Optional[str] = Query(default=None, max_length=160),
    patient_id: Optional[uuid.UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LongitudinalHealthHistoryResponse:
    """
    Return chronological, unit-normalized longitudinal measurements and alerts.
    Includes both confirmed and awaiting-confirmation measurements by default; pass confirmed_only=true to restrict.
    Defaults strictly to the authenticated patient; cross-patient access requires active consent.
    """
    eff_start = start_date or from_date
    eff_end = end_date or to_date
    eff_cond = condition_key or condition or disease
    eff_include_unconf = False if confirmed_only else include_unconfirmed
    own_profile = _get_optional_patient_profile(db, current_user)
    res = fetch_authorized_longitudinal_summaries(
        db,
        current_user=current_user,
        own_profile=own_profile,
        requested_patient_id=patient_id,
        start_date=eff_start,
        end_date=eff_end,
        requested_parameters=parameters,
        include_unconfirmed=eff_include_unconf,
        requested_condition_key=eff_cond,
        include_condition_metadata=True,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="longitudinal_history_viewed",
        resource_type="measurements",
        resource_id=res["patient_id"],
        outcome="success",
    )
    return LongitudinalHealthHistoryResponse(
        patient_id=res["patient_id"],
        access_mode=res["access_mode"],
        filters=LongitudinalFilterMetadata(
            start_date=eff_start,
            end_date=eff_end,
            requested_parameters=parameters,
            include_unconfirmed=eff_include_unconf,
            confirmed_only=confirmed_only,
            condition_key=eff_cond,
        ),
        disclaimer=res["disclaimer"],
        total_reports_considered=res["total_reports_considered"],
        confirmed_measurements_count=res["confirmed_measurements_count"],
        excluded_unconfirmed_count=res["excluded_unconfirmed_count"],
        parameters=[_to_series_dto(s) for s in res["summaries"]],
        alerts=[LongitudinalAlertDTO.model_validate(a) for a in res["alerts"]],
        report_timeline=[ReportTimelineItemDTO.model_validate(rt) for rt in res.get("report_timeline", [])],
    )


@router.get("/me/health-history/{parameter}", response_model=ParameterHealthHistoryResponse)
def get_longitudinal_parameter_history(
    parameter: str,
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    include_unconfirmed: bool = Query(default=False),
    patient_id: Optional[uuid.UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ParameterHealthHistoryResponse:
    """Return longitudinal series, deltas, and alerts for a single clinical parameter."""
    own_profile = _get_optional_patient_profile(db, current_user)
    res = fetch_authorized_longitudinal_summaries(
        db,
        current_user=current_user,
        own_profile=own_profile,
        requested_patient_id=patient_id,
        start_date=start_date,
        end_date=end_date,
        requested_parameters=[parameter],
        include_unconfirmed=include_unconfirmed,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="longitudinal_parameter_viewed",
        resource_type="measurements",
        resource_id=res["patient_id"],
        outcome="success",
    )
    return ParameterHealthHistoryResponse(
        patient_id=res["patient_id"],
        access_mode=res["access_mode"],
        filters=LongitudinalFilterMetadata(
            start_date=start_date,
            end_date=end_date,
            requested_parameters=[parameter],
            include_unconfirmed=include_unconfirmed,
        ),
        disclaimer=res["disclaimer"],
        series=_to_series_dto(res["summaries"][0]),
    )


@router.get("/me/health-summary", response_model=LongitudinalHealthSummaryResponse)
def get_longitudinal_health_summary(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    from_date: Optional[date] = Query(default=None),
    to_date: Optional[date] = Query(default=None),
    parameters: Optional[list[str]] = Query(default=None),
    confirmed_only: bool = Query(default=False),
    condition_key: Optional[str] = Query(default=None, max_length=160),
    condition: Optional[str] = Query(default=None, max_length=160),
    disease: Optional[str] = Query(default=None, max_length=160),
    patient_id: Optional[uuid.UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LongitudinalHealthSummaryResponse:
    """Return concise latest vs previous snapshots and active non-diagnostic notices."""
    eff_start = start_date or from_date
    eff_end = end_date or to_date
    eff_cond = condition_key or condition or disease
    eff_include_unconf = not confirmed_only
    own_profile = _get_optional_patient_profile(db, current_user)
    res = fetch_authorized_longitudinal_summaries(
        db,
        current_user=current_user,
        own_profile=own_profile,
        requested_patient_id=patient_id,
        start_date=eff_start,
        end_date=eff_end,
        requested_parameters=parameters,
        include_unconfirmed=eff_include_unconf,
        requested_condition_key=eff_cond,
        include_condition_metadata=True,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="longitudinal_summary_viewed",
        resource_type="measurements",
        resource_id=res["patient_id"],
        outcome="success",
    )
    summaries = res["summaries"]
    snapshots = [
        ParameterSummarySnapshotDTO(
            parameter=s.parameter,
            canonical_unit=s.canonical_unit,
            confirmed_readings_count=s.confirmed_readings_count,
            excluded_unconfirmed_count=s.excluded_unconfirmed_count,
            missing_historical_measurements=s.missing_historical_measurements,
            previous_value=s.previous_value,
            latest_confirmed_value=s.latest_confirmed_value,
            absolute_change=s.absolute_change,
            percentage_change=s.percentage_change,
            direction=s.direction,
            latest_date=s.latest_date,
            latest_reference_status=s.latest_reference_status,
            is_latest_outside_reference_range=s.is_latest_outside_reference_range,
            latest_reference_range_text=s.latest_reference_range_text,
            trend_note=s.trend_note,
        )
        for s in summaries
    ]
    out_of_range_count = sum(1 for s in summaries if s.is_latest_outside_reference_range is True)
    alerts = [LongitudinalAlertDTO.model_validate(a) for a in res["alerts"]]
    return LongitudinalHealthSummaryResponse(
        patient_id=res["patient_id"],
        access_mode=res["access_mode"],
        filters=LongitudinalFilterMetadata(
            start_date=eff_start,
            end_date=eff_end,
            requested_parameters=parameters,
            include_unconfirmed=eff_include_unconf,
            confirmed_only=confirmed_only,
            condition_key=eff_cond,
        ),
        disclaimer=res["disclaimer"],
        parameters_tracked_count=len(summaries),
        total_reports_considered=res["total_reports_considered"],
        confirmed_measurements_count=res["confirmed_measurements_count"],
        excluded_unconfirmed_count=res["excluded_unconfirmed_count"],
        out_of_range_latest_count=out_of_range_count,
        alerts_count=len(alerts),
        snapshots=snapshots,
        alerts=alerts,
    )


@router.get("/me/health-trends", response_model=LongitudinalTrendsResponse)
def get_longitudinal_health_trends(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    from_date: Optional[date] = Query(default=None),
    to_date: Optional[date] = Query(default=None),
    parameters: Optional[list[str]] = Query(default=None),
    confirmed_only: bool = Query(default=False),
    condition_key: Optional[str] = Query(default=None, max_length=160),
    condition: Optional[str] = Query(default=None, max_length=160),
    disease: Optional[str] = Query(default=None, max_length=160),
    patient_id: Optional[uuid.UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LongitudinalTrendsResponse:
    """Return Recharts-ready longitudinal chart series (`date`, `value`, `reference_min`, `reference_max`)."""
    eff_start = start_date or from_date
    eff_end = end_date or to_date
    eff_cond = condition_key or condition or disease
    eff_include_unconf = not confirmed_only
    own_profile = _get_optional_patient_profile(db, current_user)
    res = fetch_authorized_longitudinal_summaries(
        db,
        current_user=current_user,
        own_profile=own_profile,
        requested_patient_id=patient_id,
        start_date=eff_start,
        end_date=eff_end,
        requested_parameters=parameters,
        include_unconfirmed=eff_include_unconf,
        requested_condition_key=eff_cond,
        include_condition_metadata=True,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="longitudinal_trends_viewed",
        resource_type="measurements",
        resource_id=res["patient_id"],
        outcome="success",
    )

    trends: list[ParameterTrendGraphDTO] = []
    for s in res["summaries"]:
        confirmed_pts = [
            RechartsTrendPointDTO(
                date=pt.date_label,
                timestamp=pt.measured_at,
                value=pt.value,
                unit=pt.unit,
                original_value=pt.original_value,
                original_unit=pt.original_unit,
                reference_min=pt.reference_min,
                reference_max=pt.reference_max,
                reference_range_text=pt.reference_range_text,
                is_outside_reference_range=pt.is_outside_reference_range,
                reference_status=pt.reference_status,
                report_id=pt.report_id,
                patient_confirmed=pt.patient_confirmed,
                is_confirmed=pt.is_confirmed,
                verification_status=pt.verification_status,
                condition_key=pt.condition_key,
                condition_label=pt.condition_label,
            )
            for pt in s.data_points
            if pt.comparable
        ]
        provisional_pts = []
        if not confirmed_only:
            base_unit = s.canonical_unit
            for pt in s.excluded_unconfirmed_points:
                if pt.value is None:
                    continue
                if base_unit is not None and pt.unit is not None and pt.unit != base_unit:
                    continue
                provisional_pts.append(
                    RechartsTrendPointDTO(
                        date=pt.date_label,
                        timestamp=pt.measured_at,
                        value=pt.value,
                        unit=pt.unit or pt.original_unit,
                        original_value=pt.original_value,
                        original_unit=pt.original_unit,
                        reference_min=pt.reference_min,
                        reference_max=pt.reference_max,
                        reference_range_text=pt.reference_range_text,
                        is_outside_reference_range=pt.is_outside_reference_range,
                        reference_status=pt.reference_status,
                        report_id=pt.report_id,
                        patient_confirmed=False,
                        is_confirmed=False,
                        verification_status="awaiting_confirmation",
                        condition_key=pt.condition_key,
                        condition_label=pt.condition_label,
                    )
                )
        chart_points = sorted(confirmed_pts + provisional_pts, key=lambda p: p.timestamp)
        trends.append(
            ParameterTrendGraphDTO(
                parameter=s.parameter,
                unit=s.canonical_unit or (chart_points[0].unit if chart_points else None),
                confirmed_readings_count=s.confirmed_readings_count,
                excluded_unconfirmed_count=s.excluded_unconfirmed_count,
                missing_historical_measurements=s.missing_historical_measurements,
                previous_value=s.previous_value,
                latest_confirmed_value=s.latest_confirmed_value,
                absolute_change=s.absolute_change,
                percentage_change=s.percentage_change,
                direction=s.direction,
                latest_reference_status=s.latest_reference_status,
                is_latest_outside_reference_range=s.is_latest_outside_reference_range,
                trend_note=s.trend_note,
                chart_points=chart_points,
                alerts=[LongitudinalAlertDTO.model_validate(a) for a in s.alerts],
            )
        )

    return LongitudinalTrendsResponse(
        patient_id=res["patient_id"],
        access_mode=res["access_mode"],
        filters=LongitudinalFilterMetadata(
            start_date=eff_start,
            end_date=eff_end,
            requested_parameters=parameters,
            include_unconfirmed=eff_include_unconf,
            confirmed_only=confirmed_only,
            condition_key=eff_cond,
        ),
        disclaimer=res["disclaimer"],
        total_reports_considered=res["total_reports_considered"],
        confirmed_measurements_count=res["confirmed_measurements_count"],
        excluded_unconfirmed_count=res["excluded_unconfirmed_count"],
        trends=trends,
        alerts=[LongitudinalAlertDTO.model_validate(a) for a in res["alerts"]],
    )
