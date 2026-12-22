from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Optional

_HA_KB_PATH = Path(__file__).resolve().parents[1] / "data" / "health_assistant_kb.json"


class HealthKnowledgeUnavailableError(RuntimeError):
    """Raised cleanly when curated health assistant knowledge data cannot be loaded."""


@dataclass(frozen=True)
class HealthKBMetadata:
    version: str
    last_reviewed: str
    sources: list[str]


@lru_cache
def load_health_assistant_kb() -> dict[str, Any]:
    if not _HA_KB_PATH.exists():
        raise HealthKnowledgeUnavailableError("Curated health assistant knowledge base file is unavailable.")
    try:
        data = json.loads(_HA_KB_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "symptoms" not in data or "medicines" not in data:
            raise HealthKnowledgeUnavailableError("Invalid health assistant knowledge base format.")
        return data
    except HealthKnowledgeUnavailableError:
        raise
    except Exception as exc:
        raise HealthKnowledgeUnavailableError(
            f"Unable to load health assistant knowledge base ({type(exc).__name__})."
        ) from exc


def get_health_kb_metadata() -> HealthKBMetadata:
    kb = load_health_assistant_kb()
    return HealthKBMetadata(
        version=str(kb["kb_version"]),
        last_reviewed=str(kb["last_reviewed"]),
        sources=[str(s) for s in kb.get("sources", [])],
    )


def get_health_kb_disclaimer(language: str) -> str:
    kb = load_health_assistant_kb()
    return str(kb["disclaimer"].get(language, kb["disclaimer"]["en"]))


def find_symptom_topic(query_lower: str) -> Optional[tuple[str, dict[str, Any]]]:
    kb = load_health_assistant_kb()
    for topic_key, entry in kb["symptoms"].items():
        for kw in entry.get("keywords", []):
            if kw.lower() in query_lower:
                return topic_key, entry
    return None


def find_medicine_entry(query_lower: str) -> Optional[tuple[str, dict[str, Any]]]:
    kb = load_health_assistant_kb()
    for med_key, entry in kb["medicines"].items():
        for kw in entry.get("keywords", []):
            if kw.lower() in query_lower:
                return med_key, entry
    return None
