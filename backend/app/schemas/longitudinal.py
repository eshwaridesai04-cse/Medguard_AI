import uuid
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class LongitudinalPointDTO(BaseModel):
    """Graph-ready measurement point (Recharts XAxis: date_label, YAxis: value, RefArea: reference_min/max)."""

    model_config = ConfigDict(from_attributes=True)

    measurement_id: uuid.UUID
    report_id: uuid.UUID
    report_filename: str
    measured_at: datetime
    date_label: str
    date_source: str
    canonical_parameter: str
    original_test_name: str
    value: Optional[float] = None
    unit: Optional[str] = None
    original_value: Optional[float] = None
    original_value_text: str
    original_unit: Optional[str] = None
    reference_min: Optional[float] = None
    reference_max: Optional[float] = None
    reference_range_text: Optional[str] = None
    original_reference_min: Optional[float] = None
    original_reference_max: Optional[float] = None
    is_outside_reference_range: Optional[bool] = None
    reference_status: str
    patient_confirmed: bool
    needs_manual_confirmation: bool
    extraction_confidence: Optional[float] = None
    comparable: bool
    unit_compatibility_status: str
    compatibility_note: Optional[str] = None
    included_in_trend: bool
    exclusion_reason: Optional[str] = None
    condition_key: Optional[str] = None
    condition_label: Optional[str] = None
    is_confirmed: bool = False
    verification_status: str = "awaiting_confirmation"


class LongitudinalAlertDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    alert_id: str
    parameter: str
    alert_type: str
    severity: str
    title: str
    explanation: str
    guidance: str
    report_id: Optional[uuid.UUID] = None
    measured_at: Optional[datetime] = None


class ParameterLongitudinalSeriesDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    parameter: str
    canonical_unit: Optional[str] = None
    confirmed_readings_count: int
    comparable_readings_count: int
    excluded_unconfirmed_count: int
    incompatible_readings_count: int
    missing_historical_measurements: bool
    previous_value: Optional[float] = None
    previous_unit: Optional[str] = None
    previous_date: Optional[datetime] = None
    latest_confirmed_value: Optional[float] = None
    latest_unit: Optional[str] = None
    latest_date: Optional[datetime] = None
    absolute_change: Optional[float] = None
    percentage_change: Optional[float] = None
    direction: str
    latest_reference_status: str
    is_latest_outside_reference_range: Optional[bool] = None
    latest_reference_min: Optional[float] = None
    latest_reference_max: Optional[float] = None
    latest_reference_range_text: Optional[str] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    mean_value: Optional[float] = None
    span_days: Optional[int] = None
    trend_note: str
    clinical_change_assessment: str = "insufficient_data"
    change_insight_text: str = ""
    consultation_recommended: bool = False
    consultation_urgency: str = "none"
    consultation_reason: Optional[str] = None
    data_points: list[LongitudinalPointDTO] = Field(default_factory=list)
    excluded_unconfirmed_points: list[LongitudinalPointDTO] = Field(default_factory=list)
    alerts: list[LongitudinalAlertDTO] = Field(default_factory=list)


class LongitudinalFilterMetadata(BaseModel):
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    requested_parameters: Optional[list[str]] = None
    include_unconfirmed: bool = True
    confirmed_only: bool = False
    condition_key: Optional[str] = None


class ReportTimelineItemDTO(BaseModel):
    report_id: uuid.UUID
    report_filename: str
    report_category: str
    report_subtype: str
    condition_key: Optional[str] = None
    condition_label: Optional[str] = None
    date_label: str
    date_source: str
    measurements_count: int
    confirmed_measurements_count: int
    pending_measurements_count: int
    findings_summary: Optional[str] = None
    recorded_parameters: list[str] = Field(default_factory=list)


class LongitudinalHealthHistoryResponse(BaseModel):
    patient_id: uuid.UUID
    access_mode: str  # owner | consented_reader
    filters: LongitudinalFilterMetadata
    disclaimer: str
    total_reports_considered: int
    confirmed_measurements_count: int
    excluded_unconfirmed_count: int
    parameters: list[ParameterLongitudinalSeriesDTO] = Field(default_factory=list)
    alerts: list[LongitudinalAlertDTO] = Field(default_factory=list)
    report_timeline: list[ReportTimelineItemDTO] = Field(default_factory=list)


class ParameterHealthHistoryResponse(BaseModel):
    patient_id: uuid.UUID
    access_mode: str
    filters: LongitudinalFilterMetadata
    disclaimer: str
    series: ParameterLongitudinalSeriesDTO


class ParameterSummarySnapshotDTO(BaseModel):
    parameter: str
    canonical_unit: Optional[str] = None
    confirmed_readings_count: int
    excluded_unconfirmed_count: int
    missing_historical_measurements: bool
    previous_value: Optional[float] = None
    latest_confirmed_value: Optional[float] = None
    absolute_change: Optional[float] = None
    percentage_change: Optional[float] = None
    direction: str
    latest_date: Optional[datetime] = None
    latest_reference_status: str
    is_latest_outside_reference_range: Optional[bool] = None
    latest_reference_range_text: Optional[str] = None
    trend_note: str


class LongitudinalHealthSummaryResponse(BaseModel):
    patient_id: uuid.UUID
    access_mode: str
    filters: LongitudinalFilterMetadata
    disclaimer: str
    parameters_tracked_count: int
    total_reports_considered: int
    confirmed_measurements_count: int
    excluded_unconfirmed_count: int
    out_of_range_latest_count: int
    alerts_count: int
    snapshots: list[ParameterSummarySnapshotDTO] = Field(default_factory=list)
    alerts: list[LongitudinalAlertDTO] = Field(default_factory=list)


class RechartsTrendPointDTO(BaseModel):
    date: str
    timestamp: datetime
    value: Optional[float] = None
    unit: Optional[str] = None
    original_value: Optional[float] = None
    original_unit: Optional[str] = None
    reference_min: Optional[float] = None
    reference_max: Optional[float] = None
    reference_range_text: Optional[str] = None
    is_outside_reference_range: Optional[bool] = None
    reference_status: str = "reference_range_not_supplied"
    report_id: uuid.UUID
    patient_confirmed: bool
    is_confirmed: bool = False
    verification_status: str = "awaiting_confirmation"
    condition_key: Optional[str] = None
    condition_label: Optional[str] = None


class ParameterTrendGraphDTO(BaseModel):
    parameter: str
    unit: Optional[str] = None
    confirmed_readings_count: int
    excluded_unconfirmed_count: int
    missing_historical_measurements: bool
    previous_value: Optional[float] = None
    latest_confirmed_value: Optional[float] = None
    absolute_change: Optional[float] = None
    percentage_change: Optional[float] = None
    direction: str
    latest_reference_status: str
    is_latest_outside_reference_range: Optional[bool] = None
    trend_note: str
    chart_points: list[RechartsTrendPointDTO] = Field(default_factory=list)
    alerts: list[LongitudinalAlertDTO] = Field(default_factory=list)


class LongitudinalTrendsResponse(BaseModel):
    patient_id: uuid.UUID
    access_mode: str
    filters: LongitudinalFilterMetadata
    disclaimer: str
    total_reports_considered: int
    confirmed_measurements_count: int
    excluded_unconfirmed_count: int
    trends: list[ParameterTrendGraphDTO] = Field(default_factory=list)
    alerts: list[LongitudinalAlertDTO] = Field(default_factory=list)
