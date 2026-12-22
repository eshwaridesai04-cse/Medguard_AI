import uuid
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.translation_service import normalize_explanation_language


class ExplanationGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Optional[str] = Field(default=None, max_length=16)
    allow_external_translation: bool = False

    @field_validator("language")
    @classmethod
    def validate_lang(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return normalize_explanation_language(v)


class ParameterExplanationDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    measurement_id: uuid.UUID
    standard_name: str
    english_name: str
    localized_name: str
    recorded_value_text: str
    recorded_unit: Optional[str] = None
    printed_reference_range: Optional[str] = None
    test_date: Optional[str] = None
    range_status: str
    is_uncertain_ocr: bool
    patient_confirmed: bool
    what_it_measures: str
    parameter_meaning: str
    recorded_value_explanation: str
    reference_range_explanation: str
    range_status_explanation: str
    general_significance: str
    single_abnormal_precaution: str
    consultation_guidance: str
    historical_context: Optional[str] = None
    translation_fallback_used: bool = False


class FullReportSymptomFindings(BaseModel):
    summary: str
    items: list[dict[str, str]] = Field(default_factory=list)


class FullReportLabResult(BaseModel):
    test_name: str
    value: str
    unit: str
    reference_range: str
    status: str
    status_key: str
    explanation: str


class FullReportWrittenFindings(BaseModel):
    findings_simple: str
    impression_simple: str
    important_observations: list[str] = Field(default_factory=list)
    terminology_glossary: list[dict[str, str]] = Field(default_factory=list)


class FullReportTreatmentRecommendations(BaseModel):
    treatment: str
    lifestyle: str
    recommendations: str
    note: str


class FullReportFollowup(BaseModel):
    instruction: str
    explicit_date: Optional[str] = None
    is_confirmed_appointment: bool = False


class FullReportExplanation(BaseModel):
    report_heading: str
    report_date: Optional[str] = None
    is_laboratory: bool
    section_titles: dict[str, str]
    section_1_summary: str
    section_2_symptoms_findings: FullReportSymptomFindings
    section_3_lab_results: list[FullReportLabResult] = Field(default_factory=list)
    section_3_not_mentioned: str
    section_4_written_findings: FullReportWrittenFindings
    section_5_treatment_recommendations: FullReportTreatmentRecommendations
    section_6_followup: FullReportFollowup
    section_7_conclusion: str
    simple_takeaway: str = ""


class ReportExplanationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    explanation_record_id: Optional[uuid.UUID] = None
    report_id: uuid.UUID
    patient_id: uuid.UUID
    language: str
    explanation_version: str
    knowledge_base_version: str
    knowledge_base_sources: list[str] = Field(default_factory=list)
    generated_at: datetime
    source_measurement_ids: list[uuid.UUID] = Field(default_factory=list)
    disclaimer: str
    overall_overview: str
    important_measurements: list[str] = Field(default_factory=list)
    values_outside_reference_range: list[str] = Field(default_factory=list)
    terminology_explanations: list[ParameterExplanationDTO] = Field(default_factory=list)
    possible_general_significance: list[str] = Field(default_factory=list)
    historical_changes_summary: list[str] = Field(default_factory=list)
    suggested_next_steps: list[str] = Field(default_factory=list)
    doctor_consultation_guidance: str
    urgent_care_notice: Optional[str] = None
    translation_provider_used: str
    translation_fallback_used: bool
    safety_check_passed: bool
    report_category: str = "laboratory"
    report_subtype: str = "unknown"
    report_category_label: Optional[str] = None
    report_subtype_label: Optional[str] = None
    report_date_text: Optional[str] = None
    structured_document: Optional[dict[str, Any]] = None
    radiology_summary: Optional[dict[str, Any]] = None
    full_explanation: Optional[FullReportExplanation] = None
    is_supported_medical_report: bool = True
    document_status: str = "supported"  # supported | non_medical | uncertain
    rejection_message: Optional[str] = None


class MedicalKnowledgeParameterDTO(BaseModel):
    standard_name: str
    abbreviations: list[str]
    category: str
    language: str
    localized_name: str
    what_it_measures: str
    meaning: str
    general_interpretation: dict[str, str]
    single_abnormal_note: str
    precautions_and_consultation: str


class MedicalKnowledgeListResponse(BaseModel):
    knowledge_base_version: str
    last_reviewed: str
    sources: list[str]
    language: str
    disclaimer: str
    parameters: list[MedicalKnowledgeParameterDTO]
