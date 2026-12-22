from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.ai.medical_knowledge_base import (
    get_kb_disclaimer,
    get_kb_parameter,
    get_knowledge_base_metadata,
    list_kb_parameters,
)
from app.core.security import get_current_user
from app.models.user import User
from app.schemas.explanation import (
    MedicalKnowledgeListResponse,
    MedicalKnowledgeParameterDTO,
)
from app.services.translation_service import normalize_explanation_language

router = APIRouter(prefix="/api/medical-knowledge", tags=["Medical Terminology Knowledge Base"])


def _resolve_lang(raw_language: Optional[str]) -> str:
    try:
        return normalize_explanation_language(raw_language)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


def _to_param_dto(entry: dict, lang: str) -> MedicalKnowledgeParameterDTO:
    tr = entry["translations"][lang]
    return MedicalKnowledgeParameterDTO(
        standard_name=entry["standard_name"],
        abbreviations=list(entry.get("abbreviations", [])),
        category=entry["category"],
        language=lang,
        localized_name=tr["localized_name"],
        what_it_measures=tr["what_it_measures"],
        meaning=tr["meaning"],
        general_interpretation=dict(tr["general_interpretation"]),
        single_abnormal_note=tr["single_abnormal_note"],
        precautions_and_consultation=tr["precautions_and_consultation"],
    )


@router.get("/parameters", response_model=MedicalKnowledgeListResponse)
def list_medical_knowledge_parameters(
    language: Optional[str] = Query(default="en"),
    current_user: User = Depends(get_current_user),
) -> MedicalKnowledgeListResponse:
    """List curated multilingual medical terminology entries from the educational KB."""
    lang = _resolve_lang(language)
    meta = get_knowledge_base_metadata()
    entries = list_kb_parameters()
    return MedicalKnowledgeListResponse(
        knowledge_base_version=meta.version,
        last_reviewed=meta.last_reviewed,
        sources=meta.sources,
        language=lang,
        disclaimer=get_kb_disclaimer(lang),
        parameters=[_to_param_dto(e, lang) for e in entries],
    )


@router.get("/parameters/{parameter}", response_model=MedicalKnowledgeParameterDTO)
def get_medical_knowledge_parameter(
    parameter: str,
    language: Optional[str] = Query(default="en"),
    current_user: User = Depends(get_current_user),
) -> MedicalKnowledgeParameterDTO:
    """Retrieve curated English, Kannada, or Hindi educational terminology for a parameter or alias."""
    lang = _resolve_lang(language)
    entry = get_kb_parameter(parameter)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Medical knowledge entry not found for parameter '{parameter}'.",
        )
    return _to_param_dto(entry, lang)
