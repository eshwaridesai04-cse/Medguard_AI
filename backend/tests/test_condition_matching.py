from app.ai.condition_matching import extract_documented_condition


def test_extracts_only_explicit_condition_labels():
    condition = extract_documented_condition(
        pages=[
            {
                "text": (
                    "COMPLETE BLOOD COUNT\n"
                    "Diagnosis: Type 2 Diabetes Mellitus\n"
                    "Hemoglobin 13.2 g/dL"
                )
            }
        ]
    )

    assert condition == {
        "condition_key": "known:type_2_diabetes",
        "condition_label": "Type 2 Diabetes Mellitus",
    }


def test_recognizes_exact_known_aliases_without_using_test_names():
    assert extract_documented_condition(
        pages=[{"text": "Diagnosis: T2DM"}]
    ) == {
        "condition_key": "known:type_2_diabetes",
        "condition_label": "T2DM",
    }
    assert extract_documented_condition(
        pages=[{"text": "TSH 7.2 mIU/L; Hemoglobin 10.1 g/dL"}]
    ) is None


def test_ignores_diagnosis_embedded_in_sample_report_banner():
    assert extract_documented_condition(
        pages=[
            {
                "text": (
                    "DIAGNOSIS: HYPOTHYROIDISM | "
                    "SAMPLE CASE REPORT — ACADEMIC USE"
                )
            }
        ]
    ) is None


def test_does_not_force_uncertain_or_multiple_diagnoses_into_one_condition():
    assert extract_documented_condition(
        pages=[{"text": "Diagnosis: Rule out hypothyroidism"}]
    ) is None
    assert extract_documented_condition(
        pages=[{"text": "Diagnosis: Diabetes and hypertension"}]
    ) is None


def test_prefers_structured_documented_diagnosis():
    condition = extract_documented_condition(
        pages=[{"text": "Diagnosis: unrelated fallback"}],
        structured_document={
            "sections": {
                "diagnosis_as_documented": "Hypothyroidism",
                "clinical_indication": "fatigue",
            }
        },
    )

    assert condition == {
        "condition_key": "known:hypothyroidism",
        "condition_label": "Hypothyroidism",
    }


def test_prefers_diagnosis_over_earlier_clinical_indication():
    condition = extract_documented_condition(
        pages=[
            {
                "text": (
                    "Clinical Indication: fatigue\n"
                    "Diagnosis: Type II DM"
                )
            }
        ]
    )

    assert condition == {
        "condition_key": "known:type_2_diabetes",
        "condition_label": "Type II DM",
    }


def test_supports_positive_impressions_but_rejects_negative_findings():
    assert extract_documented_condition(
        pages=[{"text": "Impression: Chronic maxillary sinusitis"}]
    ) == {
        "condition_key": "documented:chronic-maxillary-sinusitis",
        "condition_label": "Chronic maxillary sinusitis",
    }
    assert extract_documented_condition(
        pages=[{"text": "Impression: No acute intracranial abnormality"}]
    ) is None


def test_matches_explicit_followup_condition_without_a_diagnosis_heading():
    condition = extract_documented_condition(
        pages=[{"text": "Follow-up of iron deficiency anaemia"}]
    )

    assert condition == {
        "condition_key": "known:iron_deficiency_anaemia",
        "condition_label": "iron deficiency anaemia",
    }


def test_keeps_iron_deficiency_anaemia_distinct_from_unspecified_anaemia():
    iron_deficiency = extract_documented_condition(
        pages=[{"text": "Diagnosis: Follow-up of iron deficiency anaemia"}]
    )
    unspecified = extract_documented_condition(
        pages=[{"text": "Diagnosis: Anaemia"}]
    )

    assert iron_deficiency is not None
    assert unspecified is not None
    assert iron_deficiency["condition_key"] != unspecified["condition_key"]
