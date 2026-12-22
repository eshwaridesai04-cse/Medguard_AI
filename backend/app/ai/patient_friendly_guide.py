import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

_KB_PATH = Path(__file__).resolve().parents[1] / "data" / "patient_friendly_conditions_kb.json"


@lru_cache
def load_patient_friendly_kb() -> dict[str, Any]:
    return json.loads(_KB_PATH.read_text(encoding="utf-8"))


@dataclass
class GuideTestRow:
    test_name: str
    patient_value: str
    normal_range: str
    status: str  # normal | borderline | abnormal | unknown
    status_label: str  # Normal | Borderline | Abnormal | Range Not Provided
    explanation: str


@dataclass
class PatientFriendlyGuideResult:
    detected_condition_key: Optional[str]
    condition_label: str
    is_confirmed_diagnosis: bool
    illustration_key: str
    body_system: str
    confidence_note: str
    urgent_notice: Optional[str]
    disclaimer: str
    # 8 exact patient-friendly sections
    section_1_condition: dict[str, Any]
    section_2_symptoms: list[dict[str, str]]
    section_3_test_results: list[GuideTestRow]
    section_4_treatment: list[str]
    section_5_food_lifestyle: list[dict[str, str]]
    section_6_follow_up: str
    section_7_outlook: str
    section_8_final_message: str
    knowledge_base_version: str
    sources: list[str] = field(default_factory=list)


def _parse_range_bounds(range_text: str) -> tuple[Optional[float], Optional[float]]:
    if not range_text:
        return None, None
    s = range_text.strip()
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(-?\d+(?:\.\d+)?)", s, re.IGNORECASE)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        return (lo, hi) if lo <= hi else (hi, lo)
    m_lt = re.search(r"^(?:<|<=|below|under|up\s+to)\s*(-?\d+(?:\.\d+)?)", s, re.IGNORECASE)
    if m_lt:
        return None, float(m_lt.group(1))
    m_gt = re.search(r"^(?:>|>=|above|over)\s*(-?\d+(?:\.\d+)?)", s, re.IGNORECASE)
    if m_gt:
        return float(m_gt.group(1)), None
    return None, None


def _classify_value(
    val: Optional[float],
    ref_min: Optional[float],
    ref_max: Optional[float],
) -> tuple[str, str, str]:
    """
    Classify strictly against provided lab reference range.
    Never invents reference ranges when missing.
    """
    if val is None or (ref_min is None and ref_max is None):
        return (
            "unknown",
            "Range Not Provided",
            "Your laboratory's normal range was not included here, so we cannot label this value without guessing. Please ask your doctor to review it.",
        )

    if ref_min is not None and ref_max is not None:
        span = max(ref_max - ref_min, 0.001)
        margin = span * 0.1
        if val < ref_min:
            if ref_min - val <= margin:
                return (
                    "borderline",
                    "Borderline",
                    "This reading is just slightly below the printed range. Small dips can be temporary — your doctor can help decide if it matters for you.",
                )
            return (
                "abnormal",
                "Abnormal",
                "This reading is below the laboratory's printed range. It does not diagnose a disease by itself, so review it calmly with your doctor.",
            )
        if val > ref_max:
            if val - ref_max <= margin:
                return (
                    "borderline",
                    "Borderline",
                    "This reading is just slightly above the printed range. Factors like meals, stress, or timing can nudge numbers gently.",
                )
            return (
                "abnormal",
                "Abnormal",
                "This reading is above the laboratory's printed range. One high reading does not automatically mean a serious problem — your doctor will interpret it with your full history.",
            )
        return (
            "normal",
            "Normal",
            "This reading sits comfortably inside the laboratory's printed range. That is a reassuring sign for this specific check.",
        )

    if ref_max is not None:
        if val > ref_max:
            if val - ref_max <= max(ref_max * 0.1, 0.2):
                return (
                    "borderline",
                    "Borderline",
                    "This reading is just slightly above the suggested upper limit. Review it with your doctor alongside your habits and history.",
                )
            return (
                "abnormal",
                "Abnormal",
                "This reading is above the printed upper limit. Your doctor can explain what it means for you personally.",
            )
        return (
            "normal",
            "Normal",
            "This reading is within the laboratory's printed upper limit.",
        )

    assert ref_min is not None
    if val < ref_min:
        if ref_min - val <= max(ref_min * 0.1, 0.2):
            return (
                "borderline",
                "Borderline",
                "This reading is just slightly below the lower limit. Check in with your doctor for context.",
            )
        return (
            "abnormal",
            "Abnormal",
            "This reading is below the printed lower limit. Your doctor can help investigate the reason safely.",
        )
    return (
        "normal",
        "Normal",
        "This reading is at or above the printed lower limit.",
    )


def _detect_condition(
    kb: dict[str, Any],
    *,
    requested_condition: Optional[str],
    tests: list[dict[str, Any]],
    classified_statuses: dict[str, tuple[str, Optional[float], Optional[float], Optional[float]]],
) -> Optional[str]:
    conditions = kb["conditions"]
    if requested_condition:
        req = requested_condition.strip().lower()
        if req in conditions:
            return req
        for key, entry in conditions.items():
            if any(kw in req for kw in entry.get("match_keywords", [])):
                return key

    # Score based strictly on out-of-range test triggers first, then any matching test
    best_key: Optional[str] = None
    best_score = 0
    for key, entry in conditions.items():
        score = 0
        for t in tests:
            name_l = str(t.get("test_name", "")).lower()
            stat_info = classified_statuses.get(name_l)
            if not stat_info:
                continue
            status, val, ref_min, ref_max = stat_info
            if status in ("abnormal", "borderline") and val is not None:
                if ref_max is not None and val > ref_max:
                    if any(ht in name_l for ht in entry.get("high_triggers", [])):
                        score += 4
                if ref_min is not None and val < ref_min:
                    if any(lt in name_l for lt in entry.get("low_triggers", [])):
                        score += 4
            if any(trig in name_l for trig in entry.get("test_triggers", [])):
                score += 1
        if score > best_score:
            best_score = score
            best_key = key

    return best_key if best_score >= 4 else None


def build_patient_friendly_guide(
    *,
    test_items: list[dict[str, Any]],
    reported_condition: Optional[str] = None,
    reported_symptoms: Optional[list[str]] = None,
) -> PatientFriendlyGuideResult:
    """
    Build a calm, doctor-to-patient 8-section educational explanation from
    real report measurements or manually entered values.
    Never invents test values or reference ranges, and never diagnoses or prescribes.
    """
    kb = load_patient_friendly_kb()
    rows: list[GuideTestRow] = []
    classified_map: dict[str, tuple[str, Optional[float], Optional[float], Optional[float]]] = {}
    has_urgent = False

    for item in test_items:
        t_name = str(item.get("test_name") or "").strip()
        if not t_name:
            continue
        raw_val = item.get("value")
        num_val: Optional[float] = None
        if raw_val is not None and str(raw_val).strip() != "":
            try:
                num_val = float(raw_val)
            except (TypeError, ValueError):
                num_val = None
        unit = str(item.get("unit") or "").strip()
        ref_min = item.get("reference_min")
        ref_max = item.get("reference_max")
        ref_text = str(item.get("reference_range_text") or "").strip()

        if ref_min is None and ref_max is None and ref_text:
            ref_min, ref_max = _parse_range_bounds(ref_text)
        if not ref_text:
            if ref_min is not None and ref_max is not None:
                ref_text = f"{ref_min} - {ref_max}"
            elif ref_max is not None:
                ref_text = f"< {ref_max}"
            elif ref_min is not None:
                ref_text = f"> {ref_min}"
            else:
                ref_text = "Not provided"

        status, label, explanation = _classify_value(num_val, ref_min, ref_max)
        classified_map[t_name.lower()] = (status, num_val, ref_min, ref_max)

        # Conservative urgent-attention cue for extreme deviations (never diagnoses)
        if status == "abnormal" and num_val is not None:
            if (ref_max is not None and ref_max > 0 and num_val >= ref_max * 2.5) or (
                ref_min is not None and ref_min > 0 and num_val <= ref_min * 0.45
            ):
                has_urgent = True

        val_display = f"{item.get('value_text') if item.get('value_text') else (num_val if num_val is not None else 'Not provided')}"
        if unit:
            val_display = f"{val_display} {unit}"

        rows.append(
            GuideTestRow(
                test_name=t_name,
                patient_value=val_display,
                normal_range=f"{ref_text} {unit}".strip() if ref_text != "Not provided" else "Not provided",
                status=status,
                status_label=label,
                explanation=explanation,
            )
        )

    matched_key = _detect_condition(
        kb,
        requested_condition=reported_condition,
        tests=test_items,
        classified_statuses=classified_map,
    )

    urgent_notice = (
        "One or more readings appear far outside the printed range. Please contact a qualified doctor promptly — or call emergency services (112 in India) if you feel unwell."
        if has_urgent
        else None
    )

    disclaimer = (
        "This is a friendly educational explanation based only on the values you shared — "
        "not a confirmed medical diagnosis, prescription, or dosage advice. "
        "Please make all medical decisions with a qualified doctor."
    )

    if matched_key and matched_key in kb["conditions"]:
        c = kb["conditions"][matched_key]
        symptom_list: list[dict[str, str]] = []
        if reported_symptoms:
            extra = [
                {
                    "symptom": s.strip(),
                    "explanation": "You noted this symptom. Symptoms can have many everyday causes — share it with your doctor so they can look at the full picture.",
                }
                for s in reported_symptoms
                if s.strip()
            ]
            symptom_list = extra + symptom_list

        return PatientFriendlyGuideResult(
            detected_condition_key=matched_key,
            condition_label=c["label"],
            is_confirmed_diagnosis=False,
            illustration_key=c["illustration_key"],
            body_system=c["body_system"],
            confidence_note=(
                "Possible educational match based on the condition or lab pattern provided — "
                "not a confirmed diagnosis until reviewed by your doctor."
            ),
            urgent_notice=urgent_notice,
            disclaimer=disclaimer,
            section_1_condition={
                "title": c["label"],
                "body_system": c["body_system"],
                "simple_overview": c["simple_overview"],
                "how_it_affects_body": c["how_it_affects_body"],
                "illustration_key": c["illustration_key"],
            },
            section_2_symptoms=symptom_list,
            section_3_test_results=rows,
            section_4_treatment=list(c.get("treatment_info", [])),
            section_5_food_lifestyle=list(c.get("food_lifestyle", [])),
            section_6_follow_up=c["follow_up"],
            section_7_outlook=c["outlook"],
            section_8_final_message=c["final_message"],
            knowledge_base_version=kb["kb_version"],
            sources=list(kb.get("sources", [])),
        )

    # Neutral fallback when no specific disease pattern stands out
    patient_syms = [
        {
            "symptom": s.strip(),
            "explanation": "Symptoms can have many everyday causes and cannot be matched to one condition without a doctor's exam.",
        }
        for s in (reported_symptoms or [])
        if s.strip()
    ]
    return PatientFriendlyGuideResult(
        detected_condition_key=None,
        condition_label="General Health Report Review",
        is_confirmed_diagnosis=False,
        illustration_key="general",
        body_system="Overall body health",
        confidence_note=(
            "No single specific condition stood out clearly from the entered values alone. "
            "Your doctor can interpret these results with your full medical history."
        ),
        urgent_notice=urgent_notice,
        disclaimer=disclaimer,
        section_1_condition={
            "title": "Your General Health Report",
            "body_system": "Multiple body systems",
            "simple_overview": (
                "Lab reports are like quick snapshots of how your body is doing on the day of your test. "
                "Even if one number sits slightly outside the printed range, it does not automatically mean a serious illness."
            ),
            "how_it_affects_body": (
                "Your doctor combines these numbers with how you feel, your age, and past reports to understand what is truly happening."
            ),
            "illustration_key": "general",
        },
        section_2_symptoms=patient_syms,
        section_3_test_results=rows,
        section_4_treatment=[
            "No specific treatment is recommended from these results alone.",
            "Please avoid starting, stopping, or changing any medicine without speaking with your doctor or pharmacist.",
        ],
        section_5_food_lifestyle=[
            {"category": "Balanced Meals", "tip": "Eat fresh fruits, vegetables, whole grains, and regular protein."},
            {"category": "Hydration", "tip": "Drink clean water throughout the day."},
            {"category": "Movement & Sleep", "tip": "Gentle daily activity and steady sleep support long-term wellness."},
        ],
        section_6_follow_up=(
            "Regular check-ups help track your numbers over time. Follow your doctor's guidance on whether any tests should be repeated."
        ),
        section_7_outlook=(
            "Reviewing your lab results calmly and tracking trends over time puts you in a strong position to care for your health with your doctor."
        ),
        section_8_final_message=(
            "Take things one step at a time. Bring this clear summary to your next doctor visit and ask any questions on your mind."
        ),
        knowledge_base_version=kb["kb_version"],
        sources=list(kb.get("sources", [])),
    )
