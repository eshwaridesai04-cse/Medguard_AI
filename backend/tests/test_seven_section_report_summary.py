from app.ai.seven_section_report_summary import build_seven_section_report_summary


def _result() -> dict:
    return {
        "standard_name": "Hemoglobin",
        "recorded_value_text": "9.0",
        "recorded_unit": "g/dL",
        "printed_reference_range": "12.0 - 16.0",
        "range_status": "below_reference_range",
        "is_uncertain_ocr": False,
        "patient_confirmed": True,
        "what_it_measures": "Hemoglobin carries oxygen in red blood cells.",
        "recorded_value_explanation": "The report records 9.0 g/dL.",
        "reference_range_explanation": "The printed range is 12.0 - 16.0 g/dL.",
        "range_status_explanation": "This value is below the printed range.",
        "general_significance": "This finding needs review in its clinical context.",
    }


def test_all_seven_sections_include_saved_values_and_explicit_missing_information():
    summary = build_seven_section_report_summary(
        raw_text=(
            "Diagnosis: Follow-up of iron deficiency anaemia\n"
            "Date of Examination: 20 November 2026"
        ),
        category="laboratory",
        subtype_label="CBC",
        language="en",
        lab_results=[_result()],
        report_date="2026-11-20",
        possible_general_significance=["This finding needs review in its clinical context."],
        suggested_next_steps=["Discuss the result with your clinician."],
        doctor_consultation_guidance="Contact your clinician for interpretation.",
    )

    assert set(summary) >= {
        "section_1_summary",
        "section_2_symptoms_findings",
        "section_3_lab_results",
        "section_3_not_mentioned",
        "section_4_written_findings",
        "section_5_treatment_recommendations",
        "section_6_followup",
        "section_7_conclusion",
    }
    assert "Follow-up of iron deficiency anaemia" in summary["section_1_summary"]
    assert summary["section_titles"]["s4"] == "What These Findings Mean & Medical Words Made Simple"
    assert summary["section_titles"]["s5"] == "What Should You Do Next?"
    assert summary["section_titles"]["s6"] == "Follow-up & Next Visit"
    assert summary["section_titles"]["s7"] == "When Should You Consult Your Doctor?"
    row = summary["section_3_lab_results"][0]
    assert row["test_name"] == "Hemoglobin"
    assert row["value"] == "9.0 g/dL"
    assert row["reference_range"] == "12.0 - 16.0"
    assert row["status_key"] == "low"
    assert "oxygen" in row["explanation"] or "clinical context" in row["explanation"]
    assert summary["section_2_symptoms_findings"]["summary"] == ""
    assert summary["section_4_written_findings"]["findings_simple"] == ""
    assert "Below" in summary["section_4_written_findings"]["important_observations"][0] or "below" in summary["section_4_written_findings"]["important_observations"][0]
    assert "needs review in its clinical context" in summary["section_5_treatment_recommendations"]["note"]
    assert "No specific follow-up date" in summary["section_6_followup"]["instruction"]
    assert "Contact your clinician for interpretation." in summary["section_7_conclusion"]


def test_missing_sections_are_present_and_localized_for_kannada_and_hindi():
    for language, expected, no_followup, consultation_text in (
        (
            "kn",
            "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ವರದಿಯಲ್ಲಿ ಉಲ್ಲೇಖಿಸಲಾಗಿಲ್ಲ",
            "ಮುಂದಿನ ಭೇಟಿಯ ದಿನಾಂಕ ಅಥವಾ ಅವಧಿಯನ್ನು ಬರೆಯಲಾಗಿಲ್ಲ",
            "ಅರ್ಹ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ",
        ),
        (
            "hi",
            "अपलोड की गई रिपोर्ट में उल्लेख नहीं है",
            "फॉलो-अप की कोई विशिष्ट तारीख",
            "योग्य डॉक्टर से परामर्श",
        ),
    ):
        summary = build_seven_section_report_summary(
            raw_text="",
            category="unknown",
            subtype_label="Report",
            language=language,
            lab_results=[],
        )

        assert summary["section_3_not_mentioned"] == expected
        assert summary["section_5_treatment_recommendations"]["lifestyle"] == ""
        assert summary["section_5_treatment_recommendations"]["note"]
        assert no_followup in summary["section_6_followup"]["instruction"]
        assert summary["section_7_conclusion"]


def test_lab_values_alone_do_not_generate_a_diagnosis_or_thyroid_treatment():
    summary = build_seven_section_report_summary(
        raw_text="",
        category="laboratory",
        subtype_label="Thyroid Panel",
        language="en",
        lab_results=[_result()],
    )

    narrative = " ".join(
        (
            summary["section_1_summary"],
            summary["section_2_symptoms_findings"]["summary"],
            summary["section_5_treatment_recommendations"]["treatment"],
            summary["section_6_followup"]["instruction"],
            summary["section_7_conclusion"],
        )
    ).lower()
    assert "hypothyroidism" not in narrative
    assert "levothyroxine" not in narrative


def test_only_reported_symptoms_are_included():
    summary = build_seven_section_report_summary(
        raw_text="Symptoms: intermittent headaches\nFindings: No additional clinical findings.",
        category="unknown",
        subtype_label="Clinical Report",
        language="en",
        lab_results=[],
    )

    assert summary["section_2_symptoms_findings"]["summary"] == "intermittent headaches"
    assert "tiredness" not in summary["section_2_symptoms_findings"]["summary"]
    assert "weight gain" not in summary["section_2_symptoms_findings"]["summary"]


def test_sample_report_banner_is_not_presented_as_a_diagnosis():
    summary = build_seven_section_report_summary(
        raw_text=(
            "DIAGNOSIS: HYPOTHYROIDISM | "
            "SAMPLE CASE REPORT — ACADEMIC USE"
        ),
        category="laboratory",
        subtype_label="Blood Test",
        language="en",
        lab_results=[],
    )

    narrative = summary["section_1_summary"].lower()
    assert "hypothyroidism" not in narrative
    assert "academic use" not in narrative
    assert summary["section_2_symptoms_findings"]["summary"] == ""


def test_explicit_report_recommendations_are_preserved():
    summary = build_seven_section_report_summary(
        raw_text="",
        category="laboratory",
        subtype_label="CBC",
        language="en",
        lab_results=[],
        structured_document={
            "sections": {
                "recommendations": "Repeat the complete blood count in four weeks."
            }
        },
    )

    assert summary["section_5_treatment_recommendations"]["recommendations"] == "Repeat the complete blood count in four weeks."
    assert "instructions written directly in your uploaded report" in summary["section_5_treatment_recommendations"]["note"].lower()
