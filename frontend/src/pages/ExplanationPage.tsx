import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BookOpenText,
  CheckCircle2,
  Globe,
  Info,
  Loader2,
  Search,
} from 'lucide-react';
import { api } from '../api/client';
import {
  LanguageCode,
  MedicalKnowledgeListResponse,
  PageRoute,
  ReportExplanationResponse,
  ReportSecureItem,
} from '../types/api';
import { EmptyState, Modal, MotionPage, TiltCard } from '../components/ui/DesignSystem';
import { ReportVoiceAssistant } from '../components/voice/ReportVoiceAssistant';
import { PatientFriendlyGuide } from '../components/explanation/PatientFriendlyGuide';
import { useI18n } from '../i18n/translations';

export function ExplanationPage({
  selectedReportId,
  onSelectReportId,
  language,
  onLanguageChange,
  onNavigate,
}: {
  selectedReportId: string | null;
  onSelectReportId: (id: string) => void;
  language: LanguageCode;
  onLanguageChange: (l: LanguageCode) => void;
  onNavigate: (r: PageRoute) => void;
}) {
  const { t } = useI18n();
  const [reports, setReports] = useState<ReportSecureItem[]>([]);
  const [viewMode, setViewMode] = useState<'standard' | 'guide'>('standard');
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [explanation, setExplanation] = useState<ReportExplanationResponse | null>(null);
  const [kbModalOpen, setKbModalOpen] = useState(false);
  const [kbData, setKbData] = useState<MedicalKnowledgeListResponse | null>(null);
  const [kbFilter, setKbFilter] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listReports()
      .then((res) => {
        const all = [...res.reports, ...res.shared_reports];
        setReports(all);
        if (!selectedReportId && all.length > 0) {
          onSelectReportId(all[0].id);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load reports.'))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let active = true;
    if (!selectedReportId) {
      setExplanation(null);
      setGenerating(false);
      return () => {
        active = false;
      };
    }
    setExplanation(null);
    setGenerating(true);
    setError(null);
    api
      .getExplanation(selectedReportId, language)
      .then((result) => {
        if (!active) return;
        if (result.report_id !== selectedReportId) {
          setExplanation(null);
          setError('The explanation response did not match the selected report. Please try again.');
          return;
        }
        setExplanation(result);
      })
      .catch((err) => {
        if (!active) return;
        setExplanation(null);
        setError(err instanceof Error ? err.message : 'Unable to generate explanation.');
      })
      .finally(() => {
        if (active) setGenerating(false);
      });
    return () => {
      active = false;
    };
  }, [selectedReportId, language]);

  const openKbBrowser = async () => {
    setKbModalOpen(true);
    try {
      const data = await api.listMedicalKnowledge(language);
      setKbData(data);
    } catch {
      setKbData(null);
    }
  };

  return (
    <MotionPage>
      <div style={{ display: 'grid', gap: 20 }}>
        {/* Header & Language Switcher */}
        <div className="mg-card-solid" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 14 }}>
          <div>
            <h1 className="font-display" style={{ margin: 0, fontSize: '1.45rem' }}>
              {t('exp_title')}
            </h1>
            <p style={{ margin: '4px 0 0', fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
              {t('exp_subtitle')}
            </p>
          </div>

          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            {reports.length > 0 && (
              <select
                aria-label="Select medical report"
                className="mg-select"
                style={{ width: 'auto', minWidth: 210 }}
                value={selectedReportId || ''}
                onChange={(e) => onSelectReportId(e.target.value)}
              >
                {reports.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.original_filename} ({new Date(r.uploaded_at).toLocaleDateString()})
                  </option>
                ))}
              </select>
            )}

            <div style={{ display: 'inline-flex', background: '#e7f0f5', padding: 4, borderRadius: 11, gap: 4 }}>
              {(
                [
                  { code: 'en', label: 'English' },
                  { code: 'kn', label: 'ಕನ್ನಡ' },
                  { code: 'hi', label: 'हिन्दी' },
                ] as const
              ).map((langOpt) => (
                <button
                  key={langOpt.code}
                  type="button"
                  onClick={() => onLanguageChange(langOpt.code)}
                  className={`mg-btn mg-btn-sm ${language === langOpt.code ? 'mg-btn-primary' : 'mg-btn-ghost'}`}
                >
                  <Globe size={13} /> {langOpt.label}
                </button>
              ))}
            </div>

            <div style={{ display: 'inline-flex', background: '#e7f0f5', padding: 4, borderRadius: 11, gap: 4 }}>
              <button
                type="button"
                onClick={() => setViewMode('standard')}
                className={`mg-btn mg-btn-sm ${viewMode === 'standard' ? 'mg-btn-primary' : 'mg-btn-ghost'}`}
              >
                <Globe size={13} /> Multilingual Report
              </button>
              <button
                type="button"
                onClick={() => setViewMode('guide')}
                className={`mg-btn mg-btn-sm ${viewMode === 'guide' ? 'mg-btn-primary' : 'mg-btn-ghost'}`}
              >
                <BookOpenText size={13} /> 8-Section Patient Guide
              </button>
            </div>

            <button type="button" className="mg-btn mg-btn-secondary mg-btn-sm" onClick={() => void openKbBrowser()}>
              <BookOpenText size={14} /> {t('exp_kb_btn')}
            </button>
          </div>
        </div>

        {viewMode === 'guide' ? (
          <PatientFriendlyGuide selectedReportId={selectedReportId} />
        ) : (
          <>
        {error && (
          <div role="alert" style={{ padding: '12px 16px', borderRadius: 12, background: 'var(--rose-soft)', color: 'var(--rose-600)' }}>
            {error}
          </div>
        )}

        {loading || generating ? (
          <div style={{ display: 'grid', gap: 14 }}>
            <div className="mg-skeleton" style={{ height: 140 }} />
            <div className="mg-skeleton" style={{ height: 220 }} />
          </div>
        ) : reports.length === 0 ? (
          <EmptyState
            icon={<BookOpenText size={26} />}
            title="No reports to explain yet"
            description="Upload and process a medical report to generate calm educational explanations in English, Kannada, or Hindi."
            action={
              <button type="button" className="mg-btn mg-btn-primary" onClick={() => onNavigate('upload')}>
                Upload Report
              </button>
            }
          />
        ) : explanation && explanation.report_id === selectedReportId ? (
          explanation.is_supported_medical_report === false ? (
            <div
              role="alert"
              className="mg-card"
              style={{
                padding: '24px',
                border: '1px solid rgba(217, 119, 6, 0.35)',
                background: '#fffbeb',
                display: 'grid',
                gap: 14,
              }}
            >
              <div style={{ display: 'flex', gap: 12, alignItems: 'flex-start', color: '#92400e' }}>
                <AlertTriangle size={24} style={{ flexShrink: 0, marginTop: 2 }} />
                <div>
                  <h2 style={{ margin: '0 0 6px', fontSize: '1.15rem', color: '#78350f' }}>
                    {explanation.document_status === 'uncertain'
                      ? 'Medical Report Could Not Be Identified'
                      : 'Unsupported Document Type'}
                  </h2>
                  <p style={{ margin: 0, fontSize: '0.96rem', lineHeight: 1.6 }}>
                    {explanation.rejection_message || explanation.overall_overview}
                  </p>
                </div>
              </div>
              <div>
                <button
                  type="button"
                  className="mg-btn mg-btn-primary mg-btn-sm"
                  onClick={() => onNavigate('upload')}
                >
                  Upload Valid Medical Report
                </button>
              </div>
            </div>
          ) : (
          <div style={{ display: 'grid', gap: 18 }}>
            {/* Feature 1 & 2: Voice Assistant + Auto Follow-Up Instructions */}
            <ReportVoiceAssistant
              reportId={explanation.report_id}
              language={language}
              onNavigate={onNavigate}
            />

            {/* Urgent Care Notice if triggered */}
            {explanation.urgent_care_notice && (
              <div
                role="alert"
                style={{
                  padding: '16px 20px',
                  borderRadius: 16,
                  background: '#fff1f2',
                  border: '1px solid rgba(225, 29, 72, 0.35)',
                  color: '#9f1239',
                  display: 'flex',
                  gap: 12,
                  alignItems: 'flex-start',
                }}
              >
                <AlertTriangle size={22} style={{ flexShrink: 0, marginTop: 2 }} />
                <div>
                  <strong style={{ display: 'block', marginBottom: 4 }}>Prompt Clinical Review Notice</strong>
                  <span style={{ fontSize: '0.93rem' }}>{explanation.urgent_care_notice}</span>
                </div>
              </div>
            )}

            {/* ChatGPT-Style Patient-Friendly Explanation (Primary View) */}
            {explanation.full_explanation ? (
              <div style={{ display: 'grid', gap: 16 }}>
                {/* Section 1: Report Overview & Overall Summary */}
                <TiltCard>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
                    {explanation.report_category_label && (
                      <span className="mg-badge mg-badge-teal">{explanation.report_category_label}</span>
                    )}
                    {explanation.full_explanation.report_date && (
                      <span className="mg-badge mg-badge-neutral">{explanation.full_explanation.report_date}</span>
                    )}
                  </div>
                  <h2 style={{ margin: '0 0 6px', fontSize: '1.22rem', color: '#102C35' }}>
                    {explanation.full_explanation.report_heading}
                  </h2>
                  <h3 style={{ margin: '10px 0 6px', fontSize: '1.02rem', color: 'var(--teal-700)' }}>
                    {explanation.full_explanation.section_titles.s1}
                  </h3>
                  <p style={{ margin: '0 0 12px', fontSize: '0.96rem', lineHeight: 1.65, color: 'var(--text-primary)' }}>
                    {explanation.full_explanation.section_1_summary}
                  </p>
                  <div
                    style={{
                      padding: '11px 14px',
                      borderRadius: 12,
                      background: 'var(--teal-soft)',
                      color: 'var(--teal-700)',
                      fontSize: '0.84rem',
                      display: 'flex',
                      gap: 9,
                      alignItems: 'flex-start',
                    }}
                  >
                    <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                    <span>{explanation.disclaimer}</span>
                  </div>
                </TiltCard>

                {/* Section 2: Understanding the Symptoms and Findings (shown only when present) */}
                {explanation.full_explanation.section_2_symptoms_findings &&
                  (explanation.full_explanation.section_2_symptoms_findings.summary ||
                    explanation.full_explanation.section_2_symptoms_findings.items.length > 0) && (
                  <div className="mg-card">
                    <h3 style={{ margin: '0 0 8px', fontSize: '1.06rem', color: 'var(--teal-700)' }}>
                      {explanation.full_explanation.section_titles.s2}
                    </h3>
                    {explanation.full_explanation.section_2_symptoms_findings.summary && (
                      <p style={{ margin: '0 0 10px', fontSize: '0.93rem', lineHeight: 1.6, color: 'var(--text-primary)' }}>
                        {explanation.full_explanation.section_2_symptoms_findings.summary}
                      </p>
                    )}
                    {explanation.full_explanation.section_2_symptoms_findings.items.length > 0 && (
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 10 }}>
                        {explanation.full_explanation.section_2_symptoms_findings.items.map((sym) => (
                          <div key={sym.symptom} style={{ padding: 11, borderRadius: 11, background: 'var(--bg-subtle)', border: '1px solid var(--border-subtle)', fontSize: '0.86rem' }}>
                            <strong style={{ display: 'block', marginBottom: 3, color: '#102C35' }}>{sym.symptom}</strong>
                            <span style={{ color: 'var(--text-secondary)', lineHeight: 1.45 }}>{sym.explanation}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* Section 3: Laboratory Results (shown only when lab measurements are present) */}
                {explanation.full_explanation.section_3_lab_results.length > 0 && (
                <div className="mg-card">
                  <h3 style={{ margin: '0 0 12px', fontSize: '1.06rem', color: 'var(--teal-700)' }}>
                    {explanation.full_explanation.section_titles.s3}
                  </h3>
                  <div style={{ overflowX: 'auto' }}>
                    <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.88rem' }}>
                      <thead>
                        <tr style={{ borderBottom: '1px solid var(--border-strong)', textAlign: 'left', color: 'var(--text-muted)' }}>
                          <th style={{ padding: '10px 8px' }}>{t('exp_col_test')}</th>
                          <th style={{ padding: '10px 8px' }}>{t('exp_col_measured_value')}</th>
                          <th style={{ padding: '10px 8px' }}>{t('exp_col_printed_range')}</th>
                          <th style={{ padding: '10px 8px' }}>{t('exp_col_status')}</th>
                          <th style={{ padding: '10px 8px' }}>{t('exp_col_what_it_means')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {explanation.full_explanation.section_3_lab_results.map((row) => {
                          const badgeCls =
                            row.status_key === 'high' || row.status_key === 'low'
                              ? 'mg-badge-rose'
                              : row.status_key === 'at_lower' || row.status_key === 'at_upper' || row.status_key === 'uncertain'
                                ? 'mg-badge-amber'
                                : row.status_key === 'within'
                                  ? 'mg-badge-emerald'
                                  : 'mg-badge-neutral';
                          return (
                            <tr key={row.test_name} style={{ borderBottom: '1px solid var(--border-subtle)', verticalAlign: 'top' }}>
                              <td style={{ padding: '10px 8px', fontWeight: 700, color: '#102C35' }}>{row.test_name}</td>
                              <td style={{ padding: '10px 8px' }} className="font-mono">{row.value}</td>
                              <td style={{ padding: '10px 8px', color: 'var(--text-secondary)' }}>{row.reference_range}</td>
                              <td style={{ padding: '10px 8px' }}>
                                <span className={`mg-badge ${badgeCls}`}>{row.status}</span>
                              </td>
                              <td style={{ padding: '10px 8px', color: 'var(--text-primary)', lineHeight: 1.5, minWidth: 240 }}>
                                {row.explanation}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
                )}

                {/* Section 4: Written Findings & Medical Terminology (shown only when content exists) */}
                {explanation.full_explanation.section_4_written_findings &&
                  (explanation.full_explanation.section_4_written_findings.findings_simple ||
                    explanation.full_explanation.section_4_written_findings.impression_simple ||
                    explanation.full_explanation.section_4_written_findings.important_observations.length > 0 ||
                    explanation.full_explanation.section_4_written_findings.terminology_glossary.length > 0) && (
                  <div className="mg-card" style={{ display: 'grid', gap: 12 }}>
                    <h3 style={{ margin: 0, fontSize: '1.06rem', color: 'var(--teal-700)' }}>
                      {explanation.full_explanation.section_titles.s4}
                    </h3>
                    {explanation.full_explanation.section_4_written_findings.findings_simple && (
                      <p style={{ margin: 0, fontSize: '0.93rem', lineHeight: 1.6 }}>
                        <strong>{t('exp_findings_label')}: </strong>
                        {explanation.full_explanation.section_4_written_findings.findings_simple}
                      </p>
                    )}
                    {explanation.full_explanation.section_4_written_findings.impression_simple && (
                      <p style={{ margin: 0, fontSize: '0.93rem', lineHeight: 1.6 }}>
                        <strong>{t('exp_impression_label')}: </strong>
                        {explanation.full_explanation.section_4_written_findings.impression_simple}
                      </p>
                    )}
                    {explanation.full_explanation.section_4_written_findings.important_observations.length > 0 && (
                      <div style={{ fontSize: '0.93rem', lineHeight: 1.6 }}>
                        <strong>{t('exp_rad_observations')}:</strong>
                        <ul style={{ margin: '6px 0 0', paddingLeft: 22 }}>
                          {explanation.full_explanation.section_4_written_findings.important_observations.map((observation, index) => (
                            <li key={`${index}-${observation}`}>{observation}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {explanation.full_explanation.section_4_written_findings.terminology_glossary.length > 0 && (
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 10 }}>
                        {explanation.full_explanation.section_4_written_findings.terminology_glossary.map((g) => (
                          <div key={g.term} style={{ padding: 11, borderRadius: 11, background: 'var(--bg-subtle)', border: '1px solid var(--border-subtle)', fontSize: '0.85rem' }}>
                            <strong style={{ display: 'block', marginBottom: 3, color: 'var(--teal-700)' }}>{g.term}</strong>
                            <span style={{ color: 'var(--text-secondary)' }}>{g.plain_meaning}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* Section 5: Treatment and Recommendations */}
                {explanation.full_explanation.section_5_treatment_recommendations && (
                  <div className="mg-card" style={{ display: 'grid', gap: 8 }}>
                    <h3 style={{ margin: 0, fontSize: '1.06rem', color: 'var(--teal-700)' }}>
                      {explanation.full_explanation.section_titles.s5}
                    </h3>
                    {explanation.full_explanation.section_5_treatment_recommendations.treatment && (
                      <p style={{ margin: 0, fontSize: '0.93rem', lineHeight: 1.6 }}>
                        {explanation.full_explanation.section_5_treatment_recommendations.treatment}
                      </p>
                    )}
                    {explanation.full_explanation.section_5_treatment_recommendations.lifestyle && (
                      <p style={{ margin: 0, fontSize: '0.91rem', lineHeight: 1.6, color: 'var(--text-secondary)' }}>
                        {explanation.full_explanation.section_5_treatment_recommendations.lifestyle}
                      </p>
                    )}
                    {explanation.full_explanation.section_5_treatment_recommendations.recommendations && (
                      <p style={{ margin: 0, fontSize: '0.93rem', lineHeight: 1.6 }}>
                        <strong>{t('exp_recommendations_label')}: </strong>
                        {explanation.full_explanation.section_5_treatment_recommendations.recommendations}
                      </p>
                    )}
                    <div style={{ fontSize: '0.84rem', color: 'var(--teal-700)', fontWeight: 600 }}>
                      {explanation.full_explanation.section_5_treatment_recommendations.note}
                    </div>
                  </div>
                )}

                {/* Section 6: Follow-up Instructions */}
                {explanation.full_explanation.section_6_followup && (
                  <div className="mg-card" style={{ display: 'grid', gap: 8 }}>
                    <h3 style={{ margin: 0, fontSize: '1.06rem', color: 'var(--teal-700)' }}>
                      {explanation.full_explanation.section_titles.s6}
                    </h3>
                    {explanation.full_explanation.section_6_followup.explicit_date && (
                      <div>
                        <span className="mg-badge mg-badge-amber">
                          {t('exp_followup_date')}: {explanation.full_explanation.section_6_followup.explicit_date}
                        </span>
                      </div>
                    )}
                    {explanation.full_explanation.section_6_followup.instruction && (
                      <p style={{ margin: 0, fontSize: '0.93rem', lineHeight: 1.6 }}>
                        {explanation.full_explanation.section_6_followup.instruction}
                      </p>
                    )}
                  </div>
                )}

                {/* Section 7: When to Consult & Simple Takeaway */}
                <div className="mg-card-mint" style={{ padding: '18px 20px', display: 'grid', gap: 10 }}>
                  <div>
                    <h3 style={{ margin: '0 0 6px', fontSize: '1.06rem', color: '#102C35' }}>
                      {explanation.full_explanation.section_titles.s7}
                    </h3>
                    <p style={{ margin: 0, fontSize: '0.95rem', lineHeight: 1.6, color: '#173B37' }}>
                      {explanation.full_explanation.section_7_conclusion}
                    </p>
                  </div>
                  {explanation.full_explanation.simple_takeaway && (
                    <div style={{ paddingTop: 10, borderTop: '1px solid rgba(16,44,53,0.12)' }}>
                      <strong style={{ display: 'block', marginBottom: 4, fontSize: '0.98rem', color: '#102C35' }}>
                        {language === 'kn' ? 'ಸರಳ ಸಾರಾಂಶ' : language === 'hi' ? 'सरल निष्कर्ष' : 'A Simple Takeaway'}
                      </strong>
                      <p style={{ margin: 0, fontSize: '0.95rem', lineHeight: 1.6, color: '#173B37' }}>
                        {explanation.full_explanation.simple_takeaway}
                      </p>
                    </div>
                  )}
                </div>
              </div>
            ) : (
            <>
            {/* Overview + Consultation Disclaimer (fallback if full_explanation unavailable) */}
            <TiltCard>
              <h2 style={{ margin: '0 0 8px', fontSize: '1.18rem' }}>{t('exp_simple_summary')}</h2>
              <p style={{ margin: '0 0 12px', fontSize: '0.96rem', lineHeight: 1.6, color: 'var(--text-primary)' }}>
                {explanation.overall_overview}
              </p>
              <div
                style={{
                  padding: '12px 14px',
                  borderRadius: 12,
                  background: 'var(--teal-soft)',
                  color: 'var(--teal-700)',
                  fontSize: '0.86rem',
                  display: 'flex',
                  gap: 9,
                  alignItems: 'flex-start',
                }}
              >
                <Info size={17} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{explanation.disclaimer}</span>
              </div>
            </TiltCard>

            {/* Radiology-Specific Patient-Friendly Summary (NO lab reference-range blocks) */}
            {explanation.report_category === 'radiology' && explanation.radiology_summary ? (
              <div style={{ display: 'grid', gap: 16 }}>
                <div className="mg-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
                    <div>
                      <span className="mg-badge mg-badge-teal">
                        {explanation.report_category_label || 'Radiology Report'} • {explanation.radiology_summary.report_type_label}
                      </span>
                      <h2 style={{ margin: '8px 0 0', fontSize: '1.16rem' }}>
                        {explanation.radiology_summary.investigation_name}
                      </h2>
                    </div>
                    {explanation.radiology_summary.report_date && (
                      <span className="mg-badge mg-badge-neutral">
                        Report Date: {explanation.radiology_summary.report_date}
                      </span>
                    )}
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10, fontSize: '0.86rem' }}>
                    {explanation.radiology_summary.patient_name && (
                      <div style={{ padding: 10, borderRadius: 10, background: 'var(--bg-subtle)' }}>
                        <strong>Patient:</strong> {explanation.radiology_summary.patient_name}
                      </div>
                    )}
                    {explanation.radiology_summary.patient_id && (
                      <div style={{ padding: 10, borderRadius: 10, background: 'var(--bg-subtle)' }}>
                        <strong>Patient ID:</strong> {explanation.radiology_summary.patient_id}
                      </div>
                    )}
                    {explanation.radiology_summary.referring_clinician && (
                      <div style={{ padding: 10, borderRadius: 10, background: 'var(--bg-subtle)' }}>
                        <strong>Referring Clinician:</strong> {explanation.radiology_summary.referring_clinician}
                      </div>
                    )}
                    {explanation.radiology_summary.reporting_clinician && (
                      <div style={{ padding: 10, borderRadius: 10, background: 'var(--bg-subtle)' }}>
                        <strong>Reporting Clinician:</strong> {explanation.radiology_summary.reporting_clinician}
                      </div>
                    )}
                  </div>
                </div>

                {/* Impression & Findings in Simple English + Original Preserved */}
                <div className="mg-grid-2" style={{ gap: 14 }}>
                  <div className="mg-card">
                    <h3 style={{ margin: '0 0 8px', fontSize: '1.05rem', color: 'var(--teal-700)' }}>
                      {t('exp_rad_impression')}
                    </h3>
                    <p style={{ margin: '0 0 10px', fontSize: '0.92rem', lineHeight: 1.55 }}>
                      {explanation.radiology_summary.impression_simple}
                    </p>
                    {explanation.radiology_summary.impression_original && (
                      <div style={{ padding: 10, borderRadius: 10, background: 'var(--bg-subtle)', fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
                        <strong>Original Impression:</strong> {explanation.radiology_summary.impression_original}
                      </div>
                    )}
                  </div>

                  <div className="mg-card">
                    <h3 style={{ margin: '0 0 8px', fontSize: '1.05rem', color: 'var(--teal-700)' }}>
                      {t('exp_rad_findings')}
                    </h3>
                    <p style={{ margin: '0 0 10px', fontSize: '0.92rem', lineHeight: 1.55 }}>
                      {explanation.radiology_summary.findings_simple}
                    </p>
                    {explanation.radiology_summary.findings_original && (
                      <div style={{ padding: 10, borderRadius: 10, background: 'var(--bg-subtle)', fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
                        <strong>Original Findings:</strong> {explanation.radiology_summary.findings_original}
                      </div>
                    )}
                  </div>
                </div>

                {/* Clinical Indication & Technique */}
                {(explanation.radiology_summary.clinical_indication || explanation.radiology_summary.technique) && (
                  <div className="mg-grid-2" style={{ gap: 14 }}>
                    {explanation.radiology_summary.clinical_indication && (
                      <div className="mg-card">
                        <h3 style={{ margin: '0 0 6px', fontSize: '0.98rem' }}>Clinical Indication</h3>
                        <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
                          {explanation.radiology_summary.clinical_indication}
                        </p>
                      </div>
                    )}
                    {explanation.radiology_summary.technique && (
                      <div className="mg-card">
                        <h3 style={{ margin: '0 0 6px', fontSize: '0.98rem' }}>Technique / Protocol</h3>
                        <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
                          {explanation.radiology_summary.technique}
                        </p>
                      </div>
                    )}
                  </div>
                )}

                {/* Important Observations & Recommendations / Follow-up */}
                <div className="mg-grid-2" style={{ gap: 14 }}>
                  <div className="mg-card">
                    <h3 style={{ margin: '0 0 8px', fontSize: '1.02rem' }}>{t('exp_rad_observations')}</h3>
                    {explanation.radiology_summary.important_observations.length > 0 ? (
                      <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 6, fontSize: '0.89rem' }}>
                        {explanation.radiology_summary.important_observations.map((obs, i) => (
                          <li key={i}>{obs}</li>
                        ))}
                      </ul>
                    ) : (
                      <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
                        No structured observations extracted from this report.
                      </p>
                    )}
                  </div>

                  <div className="mg-card">
                    <h3 style={{ margin: '0 0 8px', fontSize: '1.02rem' }}>{t('exp_rad_recommendations')}</h3>
                    {explanation.radiology_summary.follow_up_date && (
                      <div style={{ marginBottom: 10 }}>
                        <span className="mg-badge mg-badge-amber">
                          Follow-Up Date: {explanation.radiology_summary.follow_up_date}
                        </span>
                      </div>
                    )}
                    {explanation.radiology_summary.recommendations && (
                      <p style={{ margin: '0 0 10px', fontSize: '0.89rem', lineHeight: 1.5 }}>
                        {explanation.radiology_summary.recommendations}
                      </p>
                    )}
                    <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 6, fontSize: '0.86rem', color: 'var(--text-secondary)' }}>
                      {explanation.suggested_next_steps.map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                {/* Radiology Terminology Glossary */}
                {explanation.radiology_summary.terminology_glossary.length > 0 && (
                  <div className="mg-card">
                    <h3 style={{ margin: '0 0 10px', fontSize: '1.05rem' }}>
                      {t('exp_rad_terms')} ({explanation.radiology_summary.terminology_glossary.length})
                    </h3>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 10 }}>
                      {explanation.radiology_summary.terminology_glossary.map((item) => (
                        <div key={item.term} style={{ padding: 12, borderRadius: 12, background: 'var(--bg-subtle)', border: '1px solid var(--border-subtle)', fontSize: '0.86rem' }}>
                          <strong style={{ display: 'block', marginBottom: 4, color: 'var(--teal-700)' }}>{item.term}</strong>
                          <span style={{ color: 'var(--text-secondary)' }}>{item.plain_meaning}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <>
            {/* Detailed Parameter Cards (Laboratory Reports Only — shown only when measurements exist) */}
            {explanation.terminology_explanations.length > 0 && (
            <div style={{ display: 'grid', gap: 14 }}>
              <h2 className="font-display" style={{ margin: 0, fontSize: '1.18rem' }}>
                Key Test Results Explained ({explanation.terminology_explanations.length})
              </h2>
              {explanation.terminology_explanations.map((p) => {
                const isOutside =
                  p.range_status === 'above_reference_range' || p.range_status === 'below_reference_range';
                return (
                  <div key={p.measurement_id} className="mg-card">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 10 }}>
                      <div>
                        <strong style={{ fontSize: '1.05rem' }}>{p.localized_name}</strong>
                        <span style={{ marginLeft: 8, fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                          ({p.english_name})
                        </span>
                      </div>
                      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                        <span className="mg-badge mg-badge-neutral font-mono">
                          {p.recorded_value_text} {p.recorded_unit || ''}
                        </span>
                        {p.is_uncertain_ocr ? (
                          <span className="mg-badge mg-badge-amber">Uncertain OCR • Pending Review</span>
                        ) : isOutside ? (
                          <span className="mg-badge mg-badge-rose">{p.range_status.replace(/_/g, ' ')}</span>
                        ) : p.range_status === 'within_reference_range' ? (
                          <span className="mg-badge mg-badge-emerald">
                            <CheckCircle2 size={12} /> Within Printed Range
                          </span>
                        ) : (
                          <span className="mg-badge mg-badge-neutral">No Printed Range</span>
                        )}
                      </div>
                    </div>

                    <div className="mg-grid-2" style={{ gap: 12, fontSize: '0.88rem' }}>
                      <div style={{ padding: 12, borderRadius: 12, background: 'var(--bg-subtle)' }}>
                        <div><strong>What it measures:</strong> {p.what_it_measures}</div>
                        <div style={{ marginTop: 6 }}><strong>Meaning:</strong> {p.parameter_meaning}</div>
                        <div style={{ marginTop: 6, color: 'var(--text-secondary)' }}>{p.recorded_value_explanation}</div>
                        <div style={{ marginTop: 4, color: 'var(--text-secondary)' }}>{p.reference_range_explanation}</div>
                      </div>
                      <div style={{ padding: 12, borderRadius: 12, background: 'var(--bg-subtle)' }}>
                        <div><strong>Result & Range Note:</strong> {p.general_significance}</div>
                        <div style={{ marginTop: 6 }}><strong>Important Precaution:</strong> {p.single_abnormal_precaution}</div>
                        <div style={{ marginTop: 6, color: 'var(--teal-700)' }}><strong>Consultation:</strong> {p.consultation_guidance}</div>
                        {p.historical_context && (
                          <div style={{ marginTop: 6, color: 'var(--sky-500)', fontWeight: 500 }}>{p.historical_context}</div>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
            )}
              </>
            )}
            </>
            )}
          </div>
          )
        ) : (
          <div style={{ padding: 16 }}>
            <Loader2 size={18} /> Select a report to view explanation.
          </div>
        )}
          </>
        )}

        {/* Curated Knowledge Base Explorer Modal */}
        <Modal
          open={kbModalOpen}
          onClose={() => setKbModalOpen(false)}
          title={`Curated Medical Knowledge Base (${language.toUpperCase()})`}
          maxWidth={760}
        >
          {kbData ? (
            <div style={{ display: 'grid', gap: 14 }}>
              <div style={{ position: 'relative' }}>
                <Search size={15} color="#64748b" style={{ position: 'absolute', left: 11, top: '50%', transform: 'translateY(-50%)' }} />
                <input
                  className="mg-input"
                  placeholder="Filter tests (e.g. Hemoglobin, Glucose, TSH)..."
                  value={kbFilter}
                  onChange={(e) => setKbFilter(e.target.value)}
                  style={{ paddingLeft: 34 }}
                />
              </div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                Version: {kbData.knowledge_base_version} • Sources: {kbData.sources.join(' | ')}
              </div>
              <div style={{ display: 'grid', gap: 10, maxHeight: '55vh', overflowY: 'auto' }}>
                {kbData.parameters
                  .filter(
                    (p) =>
                      !kbFilter.trim() ||
                      p.standard_name.toLowerCase().includes(kbFilter.trim().toLowerCase()) ||
                      p.localized_name.toLowerCase().includes(kbFilter.trim().toLowerCase()),
                  )
                  .map((p) => (
                    <div
                      key={p.standard_name}
                      style={{
                        padding: 12,
                        borderRadius: 12,
                        background: 'var(--bg-subtle)',
                        border: '1px solid var(--border-subtle)',
                        fontSize: '0.86rem',
                      }}
                    >
                      <div style={{ fontWeight: 700, marginBottom: 4 }}>
                        {p.localized_name} <span style={{ color: 'var(--text-muted)', fontWeight: 500 }}>• {p.category}</span>
                      </div>
                      <div>{p.what_it_measures}</div>
                      <div style={{ marginTop: 4, color: 'var(--text-secondary)' }}>{p.single_abnormal_note}</div>
                    </div>
                  ))}
              </div>
            </div>
          ) : (
            <p>Loading curated terminology...</p>
          )}
        </Modal>
      </div>
    </MotionPage>
  );
}
