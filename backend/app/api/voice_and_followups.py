import re
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.explanations import _hydrate_non_lab_context
from app.core.security import get_current_patient_profile, get_current_user
from app.database.connection import get_db, set_rls_user_context
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.reminder import ReminderResponse, ReportFollowUpSummaryResponse
from app.services.audit_service import record_audit_log
from app.services.explanation_service import build_and_persist_report_explanation
from app.services.extraction_service import get_authorized_extraction_detail
from app.services.followup_reminder_service import (
    build_followup_notification_message,
    list_report_followup_reminders,
    sync_auto_followup_reminders_for_report,
)
from app.services.report_service import get_authorized_report
from app.services.translation_service import normalize_explanation_language

router = APIRouter(prefix="/api/reports", tags=["Voice Assistant & Auto Follow-Up Reminders"])

_SPEECH_LANG_MAP: dict[str, str] = {
    "en": "en-IN",
    "kn": "kn-IN",
    "hi": "hi-IN",
}

_SECTION_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "disclaimer": "Important notice: I am an explanatory assistant, not a doctor.",
        "summary_intro": "Here is your report summary.",
        "out_of_range_intro": "Values outside the printed laboratory reference range.",
        "out_of_range_none": "No confirmed values fell outside the printed laboratory reference range.",
        "params_intro": "Key medical parameters explained in simple language.",
        "history_intro": "Changes compared with your previous reports.",
        "observations_intro": "Important observations and consultation guidance.",
        "followup_intro": "Follow-up instructions documented in your report.",
        "followup_none": "No explicit follow-up instruction was found in this report.",
    },
    "kn": {
        "disclaimer": "ಪ್ರಮುಖ ಸೂಚನೆ: ನಾನು ವಿವರಿಸುವ ಸಹಾಯಕನಷ್ಟೇ, ವೈದ್ಯರಲ್ಲ.",
        "summary_intro": "ಇದು ನಿಮ್ಮ ವೈದ್ಯಕೀಯ ವರದಿಯ ಸಾರಾಂಶ.",
        "out_of_range_intro": "ಮುದ್ರಿತ ಪ್ರಯೋಗಾಲಯದ ಮಿತಿಯಿಂದ ಹೊರಗಿರುವ ಮೌಲ್ಯಗಳು.",
        "out_of_range_none": "ದೃಢೀಕೃತ ಮೌಲ್ಯಗಳಲ್ಲಿ ಯಾವುದೂ ಮುದ್ರಿತ ಮಿತಿಯಿಂದ ಹೊರಗಿಲ್ಲ.",
        "params_intro": "ಪ್ರಮುಖ ವೈದ್ಯಕೀಯ ಪರೀಕ್ಷೆಗಳ ಸರಳ ವಿವರಣೆ.",
        "history_intro": "ಹಿಂದಿನ ವರದಿಗಳೊಂದಿಗೆ ಹೋಲಿಸಿದ ಬದಲಾವಣೆಗಳು.",
        "observations_intro": "ಪ್ರಮುಖ ಗಮನಿಸಬೇಕಾದ ಅಂಶಗಳು ಮತ್ತು ವೈದ್ಯರ ಸಲಹೆ.",
        "followup_intro": "ನಿಮ್ಮ ವರದಿಯಲ್ಲಿ ಉಲ್ಲೇಖಿಸಿರುವ ಮುಂದಿನ ಭೇಟಿಯ ಸೂಚನೆಗಳು.",
        "followup_none": "ಈ ವರದಿಯಲ್ಲಿ ಯಾವುದೇ ಸ್ಪಷ್ಟ ಮುಂದಿನ ಭೇಟಿಯ ಸೂಚನೆ ಕಂಡುಬಂದಿಲ್ಲ.",
    },
    "hi": {
        "disclaimer": "महत्वपूर्ण सूचना: मैं एक व्याख्या सहायक हूं, डॉक्टर नहीं।",
        "summary_intro": "यहाँ आपकी मेडिकल रिपोर्ट का सारांश है।",
        "out_of_range_intro": "प्रिंटेड लैब संदर्भ सीमा से बाहर के मान।",
        "out_of_range_none": "कोई भी पुष्ट मान प्रिंटेड संदर्भ सीमा से बाहर नहीं है।",
        "params_intro": "प्रमुख मेडिकल पैरामीटर की सरल भाषा में व्याख्या।",
        "history_intro": "पिछली रिपोर्टों की तुलना में बदलाव।",
        "observations_intro": "महत्वपूर्ण अवलोकन और डॉक्टर से परामर्श मार्गदर्शन।",
        "followup_intro": "आपकी रिपोर्ट में लिखे फॉलो-अप निर्देश।",
        "followup_none": "इस रिपोर्ट में कोई स्पष्ट फॉलो-अप निर्देश नहीं मिला।",
    },
}


class VoiceSentenceDTO(BaseModel):
    id: str
    section: str
    text: str


class VoiceSummaryResponse(BaseModel):
    report_id: uuid.UUID
    language: str
    speech_lang: str
    disclaimer: str
    summary_text: str
    explanation_text: str
    sentences: list[VoiceSentenceDTO] = Field(default_factory=list)
    explanation_sentences: list[VoiceSentenceDTO] = Field(default_factory=list)
    follow_up_reminders: list[ReminderResponse] = Field(default_factory=list)
    notification_message: Optional[str] = None


def _get_optional_patient_profile(db: Session, user: User) -> Optional[PatientProfile]:
    set_rls_user_context(db, user.id)
    return db.execute(
        select(PatientProfile).where(PatientProfile.user_id == user.id)
    ).scalar_one_or_none()


def _resolve_lang(raw_lang: Optional[str], profile: Optional[PatientProfile]) -> str:
    if raw_lang and raw_lang.strip():
        try:
            return normalize_explanation_language(raw_lang)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
    if profile and profile.preferred_language:
        try:
            return normalize_explanation_language(profile.preferred_language)
        except ValueError:
            return "en"
    return "en"


def _split_sentences(text: str) -> list[str]:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?।])\s+", cleaned)
    return [p.strip() for p in parts if p.strip()]


@router.get("/{report_id}/voice-summary", response_model=VoiceSummaryResponse)
def get_voice_summary(
    report_id: uuid.UUID,
    language: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VoiceSummaryResponse:
    """
    Build a structured, sentence-by-sentence voice narration script for the
    MedGuard AI Voice Assistant strictly from verified report explanations
    and extracted follow-up instructions.
    """
    own_profile = _get_optional_patient_profile(db, current_user)
    resolved_lang = _resolve_lang(language, own_profile)
    labels = _SECTION_LABELS[resolved_lang]

    generated, _rec, report = build_and_persist_report_explanation(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
        language=resolved_lang,
        persist_metadata=False,
    )

    followup_items = list_report_followup_reminders(
        db,
        current_user=current_user,
        patient_id=report.patient_id,
        report_id=report.id,
    )
    reminder_dtos = [ReminderResponse.from_orm_with_display(r) for r in followup_items]

    # Build concise Summary narration script
    summary_sentences: list[VoiceSentenceDTO] = []
    idx = 0

    def _add(target: list[VoiceSentenceDTO], section: str, text: str) -> None:
        nonlocal idx
        for s in _split_sentences(text):
            target.append(VoiceSentenceDTO(id=f"{section}-{idx}", section=section, text=s))
            idx += 1

    _add(summary_sentences, "disclaimer", labels["disclaimer"])
    _add(summary_sentences, "summary", labels["summary_intro"])

    cat, _sub, _rep_date, structured_doc, rad_summary = _hydrate_non_lab_context(
        db, report, language=resolved_lang
    )

    if cat == "radiology" and rad_summary:
        _add(summary_sentences, "summary", rad_summary["overview"])
        if rad_summary.get("impression_simple"):
            _add(summary_sentences, "impression", f"Main impression: {rad_summary['impression_simple']}")
        if rad_summary.get("findings_simple"):
            _add(summary_sentences, "findings", f"Key findings: {rad_summary['findings_simple']}")
        if rad_summary.get("recommendations"):
            _add(summary_sentences, "recommendations", f"Recommendations: {rad_summary['recommendations']}")
        if rad_summary.get("follow_up_date"):
            _add(summary_sentences, "follow_up", f"Follow-up date mentioned: {rad_summary['follow_up_date']}.")
    elif cat != "laboratory" and structured_doc:
        secs = structured_doc.get("sections") or {}
        if cat == "cardiology":
            if secs.get("interpretation"):
                _add(summary_sentences, "summary", f"Interpretation: {secs['interpretation']}")
            elif secs.get("observations"):
                _add(summary_sentences, "summary", f"Observations: {secs['observations']}")
        elif cat == "pathology":
            if secs.get("diagnosis_impression"):
                _add(summary_sentences, "summary", f"Pathology impression: {secs['diagnosis_impression']}")
            elif secs.get("histopathological_findings"):
                _add(summary_sentences, "summary", f"Findings: {secs['histopathological_findings']}")
        elif cat == "discharge_summary" or cat == "consultation_note":
            if secs.get("diagnosis_as_documented"):
                _add(summary_sentences, "summary", f"Documented diagnosis: {secs['diagnosis_as_documented']}")
            if secs.get("follow_up_recommendations"):
                _add(summary_sentences, "follow_up", f"Follow-up: {secs['follow_up_recommendations']}")
        elif cat == "prescription":
            _add(summary_sentences, "summary", "This is a printed prescription. Please confirm all medicines and schedules directly with your doctor or pharmacist.")
        else:
            _add(summary_sentences, "summary", "This document could not be confirmed as a supported medical report. Please review it carefully or upload a clearer copy.")
    else:
        _add(summary_sentences, "summary", generated.overall_overview)
        if generated.outside_reference_items:
            _add(summary_sentences, "out_of_range", labels["out_of_range_intro"])
            for item in generated.outside_reference_items[:8]:
                _add(summary_sentences, "out_of_range", item)
        elif generated.terminology_explanations:
            _add(summary_sentences, "out_of_range", labels["out_of_range_none"])

        if generated.doctor_consultation_guidance:
            _add(summary_sentences, "observations", labels["observations_intro"])
            _add(summary_sentences, "observations", generated.doctor_consultation_guidance)

    if reminder_dtos and not (cat == "radiology" and rad_summary and rad_summary.get("follow_up_date")):
        _add(summary_sentences, "follow_up", labels["followup_intro"])
        for rem in reminder_dtos[:5]:
            due_str = rem.scheduled_at.strftime("%Y-%m-%d")
            note = (
                f"{rem.title}. Due date needs confirmation."
                if rem.needs_confirmation
                else f"{rem.title}. Scheduled for {due_str}."
            )
            _add(summary_sentences, "follow_up", note)

    # Full explanation script equals patient-friendly summary plus simple lab terms (for labs only)
    explain_sentences: list[VoiceSentenceDTO] = list(summary_sentences)
    if cat == "laboratory" and generated.terminology_explanations:
        _add(explain_sentences, "parameters", labels["params_intro"])
        for p in generated.terminology_explanations[:12]:
            _add(
                explain_sentences,
                "parameters",
                f"{p.localized_name}: {p.recorded_value_text} {p.recorded_unit or ''}. {p.what_it_measures} {p.general_significance}",
            )

    active_auto = [r for r in reminder_dtos if r.source_type == "ai_generated" and not r.needs_confirmation]
    needs_conf = [r for r in reminder_dtos if r.needs_confirmation]
    notif_msg = build_followup_notification_message(len(active_auto), len(needs_conf))

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_voice_summary_viewed",
        resource_type="reports",
        resource_id=report.id,
        outcome="success",
    )

    return VoiceSummaryResponse(
        report_id=report.id,
        language=resolved_lang,
        speech_lang=_SPEECH_LANG_MAP[resolved_lang],
        disclaimer=generated.disclaimer,
        summary_text=" ".join(s.text for s in summary_sentences),
        explanation_text=" ".join(s.text for s in explain_sentences),
        sentences=summary_sentences,
        explanation_sentences=explain_sentences,
        follow_up_reminders=reminder_dtos,
        notification_message=notif_msg,
    )


@router.get("/{report_id}/follow-up-instructions", response_model=ReportFollowUpSummaryResponse)
def get_report_follow_up_instructions(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportFollowUpSummaryResponse:
    """List reminders automatically extracted from (or linked to) a specific authorized report."""
    own_profile = _get_optional_patient_profile(db, current_user)
    report, access_type = get_authorized_report(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
    )
    if report is None:
        if access_type == "deleted":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="reminder_access_denied",
            resource_type="reports",
            resource_id=report_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you are not authorized to view follow-up instructions for this report.",
        )

    items = list_report_followup_reminders(
        db,
        current_user=current_user,
        patient_id=report.patient_id,
        report_id=report.id,
    )
    dtos = [ReminderResponse.from_orm_with_display(r) for r in items]
    active_auto = sum(1 for r in dtos if r.source_type == "ai_generated" and not r.needs_confirmation)
    needs_conf = sum(1 for r in dtos if r.needs_confirmation)
    return ReportFollowUpSummaryResponse(
        report_id=report.id,
        notification_message=build_followup_notification_message(active_auto, needs_conf),
        auto_reminders_created=0,
        auto_reminders_reconciled=len(dtos),
        reminders=dtos,
    )


@router.post("/{report_id}/extract-follow-ups", response_model=ReportFollowUpSummaryResponse)
def trigger_follow_up_extraction(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ReportFollowUpSummaryResponse:
    """
    Re-run deterministic follow-up extraction on an already-processed owned report
    and safely reconcile reminders without creating duplicates.
    """
    report, access_type = get_authorized_report(
        db,
        current_user=current_user,
        own_profile=patient_profile,
        report_id=report_id,
        require_owner=True,
    )
    if report is None:
        if access_type == "deleted":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only the owning patient can extract follow-up reminders.",
        )

    detail = get_authorized_extraction_detail(
        db,
        current_user=current_user,
        own_profile=patient_profile,
        report_id=report_id,
    )
    combined_text = "\n\n".join(p.text for p in detail.pages if p.text.strip())
    created, reconciled, _instructions = sync_auto_followup_reminders_for_report(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        report=report,
        extracted_text=combined_text,
    )
    all_linked = list_report_followup_reminders(
        db,
        current_user=current_user,
        patient_id=patient_profile.id,
        report_id=report.id,
    )
    dtos = [ReminderResponse.from_orm_with_display(r) for r in all_linked]
    needs_conf = sum(1 for r in created if r.needs_confirmation)
    confirmed_new = len(created) - needs_conf
    return ReportFollowUpSummaryResponse(
        report_id=report.id,
        notification_message=build_followup_notification_message(confirmed_new, needs_conf)
        or build_followup_notification_message(
            sum(1 for r in dtos if r.source_type == "ai_generated" and not r.needs_confirmation),
            sum(1 for r in dtos if r.needs_confirmation),
        ),
        auto_reminders_created=len(created),
        auto_reminders_reconciled=len(reconciled),
        reminders=dtos,
    )
