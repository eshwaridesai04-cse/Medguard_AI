import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from app.ai.data_validation import normalize_parameter_name

_KB_PATH = Path(__file__).resolve().parents[1] / "data" / "medical_knowledge_base.json"


@dataclass(frozen=True)
class KnowledgeBaseMetadata:
    version: str
    last_reviewed: str
    sources: list[str]


@lru_cache
def _load_raw_knowledge_base() -> dict[str, Any]:
    return json.loads(_KB_PATH.read_text(encoding="utf-8"))


def get_knowledge_base_metadata() -> KnowledgeBaseMetadata:
    kb = _load_raw_knowledge_base()
    return KnowledgeBaseMetadata(
        version=str(kb["knowledge_base_version"]),
        last_reviewed=str(kb["last_reviewed"]),
        sources=[str(s) for s in kb.get("sources", [])],
    )


def get_kb_disclaimer(language: str) -> str:
    kb = _load_raw_knowledge_base()
    disclaimers: dict[str, str] = kb.get("disclaimer", {})
    if language in disclaimers:
        return disclaimers[language]
    return disclaimers["en"]


def list_kb_parameters() -> list[dict[str, Any]]:
    kb = _load_raw_knowledge_base()
    params: dict[str, dict[str, Any]] = kb.get("parameters", {})
    return [dict(v) for v in params.values()]


def get_kb_parameter(parameter_name_or_alias: str) -> Optional[dict[str, Any]]:
    """
    Resolve a canonical name or common abbreviation/alias (e.g. 'hb', 'blood glucose', 'creatinine')
    to its curated medical terminology entry.
    """
    if not parameter_name_or_alias or not parameter_name_or_alias.strip():
        return None

    kb = _load_raw_knowledge_base()
    params: dict[str, dict[str, Any]] = kb.get("parameters", {})

    cleaned = " ".join(parameter_name_or_alias.strip().split())
    if cleaned in params:
        return dict(params[cleaned])

    normalized = normalize_parameter_name(cleaned)
    if normalized and normalized in params:
        return dict(params[normalized])

    low = cleaned.lower()
    for _key, entry in params.items():
        if entry["standard_name"].lower() == low:
            return dict(entry)
        if any(str(ab).lower() == low for ab in entry.get("abbreviations", [])):
            return dict(entry)
    return None
