import { FormEvent, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Apple,
  CalendarClock,
  CheckCircle2,
  HeartHandshake,
  HeartPulse,
  Info,
  Pill,
  Plus,
  Sparkles,
  Stethoscope,
  Trash2,
} from 'lucide-react';
import { api } from '../../api/client';
import { PatientFriendlyGuideResponse, PatientGuideConditionOption } from '../../types/api';

function OrganIllustration({ kind }: { kind: string }) {
  const colorMap: Record<string, { bg: string; stroke: string; accent: string }> = {
    thyroid: { bg: '#DCEFE8', stroke: '#164F48', accent: '#176B58' },
    heart: { bg: '#FEE2E2', stroke: '#9F1239', accent: '#E11D48' },
    blood: { bg: '#FFE4E6', stroke: '#9F1239', accent: '#BE123C' },
    glucose: { bg: '#FEF3C7', stroke: '#92400E', accent: '#D97706' },
    kidney: { bg: '#E0F2FE', stroke: '#075985', accent: '#0284C7' },
    liver: { bg: '#FFEDD5', stroke: '#9A3412', accent: '#EA580C' },
    vitamin: { bg: '#ECFDF5', stroke: '#065F46', accent: '#10B981' },
    general: { bg: '#DCEFE8', stroke: '#102C35', accent: '#176B58' },
  };
  const palette = colorMap[kind] || colorMap.general;

  return (
    <div
      aria-hidden="true"
      style={{
        width: 96,
        height: 96,
        borderRadius: 22,
        background: palette.bg,
        border: `1.5px solid ${palette.accent}33`,
        display: 'grid',
        placeItems: 'center',
        flexShrink: 0,
      }}
    >
      <svg width="64" height="64" viewBox="0 0 64 64" fill="none">
        {kind === 'thyroid' ? (
          <>
            <path d="M29 14h6v36h-6z" fill={palette.stroke} opacity="0.25" />
            <path
              d="M28 24C21 18 14 24 15 34c1 9 8 15 14 10V24zM36 24c7-6 14 0 13 10-1 9-8 15-14 10V24z"
              fill={palette.accent}
              opacity="0.88"
            />
          </>
        ) : kind === 'blood' ? (
          <>
            <circle cx="24" cy="30" r="11" fill={palette.accent} opacity="0.85" />
            <circle cx="24" cy="30" r="5" fill="#fff" opacity="0.45" />
            <circle cx="42" cy="38" r="9" fill={palette.stroke} opacity="0.8" />
            <circle cx="42" cy="38" r="4" fill="#fff" opacity="0.4" />
          </>
        ) : kind === 'kidney' ? (
          <>
            <path d="M26 16c-9 0-12 10-10 20 1 8 8 13 13 9 2-2 1-7-2-10-3-3-1-8 2-11 2-3 1-8-3-8z" fill={palette.accent} opacity="0.9" />
            <path d="M38 16c9 0 12 10 10 20-1 8-8 13-13 9-2-2-1-7 2-10 3-3 1-8-2-11-2-3-1-8 3-8z" fill={palette.stroke} opacity="0.82" />
          </>
        ) : (
          <path
            d="M32 52S12 39 12 24a10 10 0 0 1 18-6l2 3 2-3a10 10 0 0 1 18 6c0 15-20 28-20 28z"
            fill={palette.accent}
            opacity="0.88"
          />
        )}
      </svg>
    </div>
  );
}

interface ManualRow {
  id: number;
  test_name: string;
  value: string;
  unit: string;
  reference_range_text: string;
}

export function PatientFriendlyGuide({
  selectedReportId,
}: {
  selectedReportId: string | null;
}) {
  const [conditions, setConditions] = useState<PatientGuideConditionOption[]>([]);
  const [sourceMode, setSourceMode] = useState<'report' | 'manual'>(
    selectedReportId ? 'report' : 'manual',
  );
  const [selectedCondition, setSelectedCondition] = useState('');
  const [symptomsInput, setSymptomsInput] = useState('');
  const [manualRows, setManualRows] = useState<ManualRow[]>([
    { id: 1, test_name: '', value: '', unit: '', reference_range_text: '' },
  ]);
  const [guide, setGuide] = useState<PatientFriendlyGuideResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listPatientGuideConditions()
      .then((res) => setConditions(res.conditions))
      .catch(() => {});
  }, []);

  useEffect(() => {
    let active = true;
    if (sourceMode !== 'report' || !selectedReportId) {
      if (sourceMode === 'report') {
        setGuide(null);
        setLoading(false);
      }
      return () => {
        active = false;
      };
    }
    setGuide(null);
    setLoading(true);
    setError(null);
    api
      .getPatientGuideForReport(selectedReportId, selectedCondition || undefined)
      .then((result) => {
        if (active) setGuide(result);
      })
      .catch((err) => {
        if (!active) return;
        setGuide(null);
        setError(err instanceof Error ? err.message : 'Unable to build patient-friendly guide.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [sourceMode, selectedReportId, selectedCondition]);

  const handleManualSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const cleanedTests = manualRows
        .filter((r) => r.test_name.trim().length > 0)
        .map((r) => ({
          test_name: r.test_name.trim(),
          value: r.value.trim() !== '' && !Number.isNaN(Number(r.value)) ? Number(r.value) : null,
          unit: r.unit.trim() || null,
          reference_range_text: r.reference_range_text.trim() || null,
        }));
      const syms = symptomsInput
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);

      const res = await api.analyzeManualPatientGuide({
        condition: selectedCondition || null,
        symptoms: syms,
        tests: cleanedTests,
      });
      setGuide(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Please enter at least one test value or select a condition.');
    } finally {
      setLoading(false);
    }
  };

  const statusPill = (status: string, label: string) => {
    if (status === 'normal') {
      return { bg: '#DCFCE7', color: '#166534', border: '#86EFAC', label: `Normal (${label})` };
    }
    if (status === 'borderline') {
      return { bg: '#FFEDD5', color: '#9A3412', border: '#FDBA74', label: `Borderline` };
    }
    if (status === 'abnormal') {
      return { bg: '#FEE2E2', color: '#991B1B', border: '#FCA5A5', label: `Abnormal` };
    }
    return { bg: '#F1F5F9', color: '#334155', border: '#CBD5E1', label };
  };

  return (
    <div style={{ display: 'grid', gap: 18 }}>
      {/* Controls: Report vs Manual Entry */}
      <div className="mg-card-mint" style={{ display: 'grid', gap: 14 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <div>
            <h2 className="font-display" style={{ margin: 0, fontSize: '1.22rem', color: '#102C35', display: 'flex', alignItems: 'center', gap: 8 }}>
              <Stethoscope size={20} color="#176B58" /> Doctor-Style 8-Section Patient Guide
            </h2>
            <p style={{ margin: '3px 0 0', fontSize: '0.84rem', color: '#2F5651' }}>
              Simple everyday English explanation of your report or manually entered test values.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className={`mg-btn mg-btn-sm ${sourceMode === 'report' ? 'mg-btn-primary' : 'mg-btn-secondary'}`}
              disabled={!selectedReportId}
              onClick={() => setSourceMode('report')}
            >
              Use Selected Report
            </button>
            <button
              type="button"
              className={`mg-btn mg-btn-sm ${sourceMode === 'manual' ? 'mg-btn-primary' : 'mg-btn-secondary'}`}
              onClick={() => setSourceMode('manual')}
            >
              Enter Test Values Manually
            </button>
          </div>
        </div>

        {/* Optional Condition Focus */}
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <label className="mg-label" style={{ margin: 0 }}>Condition focus (optional):</label>
          <select
            className="mg-select"
            style={{ width: 'auto', minWidth: 250 }}
            value={selectedCondition}
            onChange={(e) => setSelectedCondition(e.target.value)}
          >
            <option value="">Auto-detect from lab pattern</option>
            {conditions.map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))}
          </select>
        </div>

        {sourceMode === 'manual' && (
          <form onSubmit={(e) => void handleManualSubmit(e)} style={{ display: 'grid', gap: 10, paddingTop: 6 }}>
            {manualRows.map((row, idx) => (
              <div
                key={row.id}
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'minmax(130px, 1.4fr) minmax(90px, 0.8fr) minmax(80px, 0.7fr) minmax(120px, 1.1fr) auto',
                  gap: 8,
                  alignItems: 'center',
                }}
              >
                <input
                  className="mg-input"
                  placeholder="Test name (e.g., TSH, Hemoglobin)"
                  value={row.test_name}
                  onChange={(e) =>
                    setManualRows((prev) =>
                      prev.map((r) => (r.id === row.id ? { ...r, test_name: e.target.value } : r)),
                    )
                  }
                />
                <input
                  className="mg-input"
                  placeholder="Value"
                  value={row.value}
                  onChange={(e) =>
                    setManualRows((prev) =>
                      prev.map((r) => (r.id === row.id ? { ...r, value: e.target.value } : r)),
                    )
                  }
                />
                <input
                  className="mg-input"
                  placeholder="Unit"
                  value={row.unit}
                  onChange={(e) =>
                    setManualRows((prev) =>
                      prev.map((r) => (r.id === row.id ? { ...r, unit: e.target.value } : r)),
                    )
                  }
                />
                <input
                  className="mg-input"
                  placeholder="Lab range (e.g., 0.4-4.0)"
                  value={row.reference_range_text}
                  onChange={(e) =>
                    setManualRows((prev) =>
                      prev.map((r) => (r.id === row.id ? { ...r, reference_range_text: e.target.value } : r)),
                    )
                  }
                />
                {manualRows.length > 1 && (
                  <button
                    type="button"
                    aria-label={`Remove row ${idx + 1}`}
                    className="mg-btn mg-btn-danger mg-btn-sm"
                    onClick={() => setManualRows((prev) => prev.filter((r) => r.id !== row.id))}
                  >
                    <Trash2 size={14} />
                  </button>
                )}
              </div>
            ))}

            <input
              className="mg-input"
              placeholder="Any symptoms you notice (optional, comma-separated e.g., tiredness, dry skin)"
              value={symptomsInput}
              onChange={(e) => setSymptomsInput(e.target.value)}
            />

            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              <button
                type="button"
                className="mg-btn mg-btn-secondary mg-btn-sm"
                onClick={() =>
                  setManualRows((prev) => [
                    ...prev,
                    { id: Date.now(), test_name: '', value: '', unit: '', reference_range_text: '' },
                  ])
                }
              >
                <Plus size={14} /> Add Test Row
              </button>
              <button type="submit" disabled={loading} className="mg-btn mg-btn-primary mg-btn-sm">
                <Sparkles size={14} /> {loading ? 'Explaining...' : 'Explain My Results'}
              </button>
            </div>
          </form>
        )}
      </div>

      {error && (
        <div role="alert" style={{ padding: '12px 16px', borderRadius: 12, background: 'var(--rose-soft)', color: 'var(--rose-600)' }}>
          {error}
        </div>
      )}

      {loading && <div className="mg-skeleton" style={{ height: 180 }} />}

      {guide && !loading && (
        <div style={{ display: 'grid', gap: 16 }}>
          {guide.urgent_notice && (
            <div
              role="alert"
              style={{
                padding: '14px 18px',
                borderRadius: 14,
                background: '#FEE2E2',
                border: '1.5px solid #EF4444',
                color: '#991B1B',
                display: 'flex',
                gap: 10,
                alignItems: 'flex-start',
                fontWeight: 600,
                fontSize: '0.9rem',
              }}
            >
              <AlertTriangle size={20} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{guide.urgent_notice}</span>
            </div>
          )}

          {/* Section 1: Understanding Your Medical Condition */}
          <div className="mg-card" style={{ display: 'flex', gap: 18, alignItems: 'flex-start', flexWrap: 'wrap' }}>
            <OrganIllustration kind={guide.section_1_condition.illustration_key} />
            <div style={{ flex: 1, minWidth: 240 }}>
              <div style={{ fontSize: '0.75rem', fontWeight: 700, color: '#176B58', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                Section 1 • Understanding Your Medical Condition
              </div>
              <h3 className="font-display" style={{ margin: '4px 0 6px', fontSize: '1.28rem', color: '#102C35' }}>
                {guide.section_1_condition.title}
              </h3>
              <div style={{ fontSize: '0.84rem', color: '#567973', marginBottom: 8 }}>
                <strong>Area affected:</strong> {guide.section_1_condition.body_system}
              </div>
              <p style={{ margin: '0 0 8px', fontSize: '0.94rem', color: '#173B37' }}>
                {guide.section_1_condition.simple_overview}
              </p>
              <p style={{ margin: 0, fontSize: '0.9rem', color: '#2F5651' }}>
                {guide.section_1_condition.how_it_affects_body}
              </p>
              <div style={{ marginTop: 10, fontSize: '0.8rem', color: '#567973', display: 'flex', alignItems: 'center', gap: 6 }}>
                <Info size={14} /> {guide.confidence_note}
              </div>
            </div>
          </div>

          {/* Section 2: Understanding Your Symptoms */}
          <div className="mg-card">
            <div style={{ fontSize: '0.75rem', fontWeight: 700, color: '#176B58', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
              Section 2 • Understanding Your Symptoms
            </div>
            <h3 className="font-display" style={{ margin: '4px 0 12px', fontSize: '1.12rem', color: '#102C35' }}>
              How symptoms may connect
            </h3>
            {guide.section_2_symptoms.length === 0 ? (
              <p style={{ margin: 0, fontSize: '0.88rem', color: '#567973' }}>
                No specific symptoms were listed. Always tell your doctor how you have been feeling.
              </p>
            ) : (
              <div className="mg-grid-2" style={{ gap: 10 }}>
                {guide.section_2_symptoms.map((s, idx) => (
                  <div
                    key={idx}
                    style={{
                      padding: '12px 14px',
                      borderRadius: 12,
                      background: '#F4F1E8',
                      border: '1px solid rgba(23, 59, 55, 0.1)',
                    }}
                  >
                    <strong style={{ fontSize: '0.92rem', color: '#102C35' }}>{s.symptom}</strong>
                    <div style={{ fontSize: '0.84rem', color: '#2F5651', marginTop: 4 }}>{s.explanation}</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Section 3: Understanding Your Test Results Table */}
          <div className="mg-card">
            <div style={{ fontSize: '0.75rem', fontWeight: 700, color: '#176B58', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
              Section 3 • Understanding Your Test Results
            </div>
            <h3 className="font-display" style={{ margin: '4px 0 12px', fontSize: '1.12rem', color: '#102C35' }}>
              Simple breakdown of your numbers
            </h3>
            {guide.section_3_test_results.length === 0 ? (
              <p style={{ margin: 0, fontSize: '0.88rem', color: '#567973' }}>
                No individual test rows were provided yet. Upload a report or enter values above to view your colour-coded table.
              </p>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.88rem' }}>
                  <thead>
                    <tr style={{ borderBottom: '2px solid rgba(23, 59, 55, 0.15)', textAlign: 'left', color: '#102C35' }}>
                      <th style={{ padding: '10px 8px' }}>Test Name</th>
                      <th style={{ padding: '10px 8px' }}>Patient Value</th>
                      <th style={{ padding: '10px 8px' }}>Normal Range</th>
                      <th style={{ padding: '10px 8px' }}>Status</th>
                      <th style={{ padding: '10px 8px' }}>Explanation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {guide.section_3_test_results.map((r, i) => {
                      const pill = statusPill(r.status, r.status_label);
                      return (
                        <tr key={i} style={{ borderBottom: '1px solid rgba(23, 59, 55, 0.1)' }}>
                          <td style={{ padding: '11px 8px', fontWeight: 700, color: '#102C35' }}>{r.test_name}</td>
                          <td style={{ padding: '11px 8px' }} className="font-mono">{r.patient_value}</td>
                          <td style={{ padding: '11px 8px', color: '#2F5651' }}>{r.normal_range}</td>
                          <td style={{ padding: '11px 8px' }}>
                            <span
                              style={{
                                display: 'inline-block',
                                padding: '3px 10px',
                                borderRadius: 999,
                                fontSize: '0.76rem',
                                fontWeight: 700,
                                background: pill.bg,
                                color: pill.color,
                                border: `1px solid ${pill.border}`,
                                whiteSpace: 'nowrap',
                              }}
                            >
                              {r.status === 'normal' ? 'Normal' : pill.label}
                            </span>
                          </td>
                          <td style={{ padding: '11px 8px', color: '#2F5651' }}>{r.explanation}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Section 4 & 5: Treatment & Food/Lifestyle */}
          <div className="mg-grid-2">
            <div className="mg-card">
              <div style={{ fontSize: '0.75rem', fontWeight: 700, color: '#176B58', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                Section 4 • Treatment & Medication
              </div>
              <h3 className="font-display" style={{ margin: '4px 0 10px', fontSize: '1.08rem', color: '#102C35', display: 'flex', alignItems: 'center', gap: 7 }}>
                <Pill size={18} color="#176B58" /> What doctors commonly discuss
              </h3>
              <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 8, fontSize: '0.88rem', color: '#173B37' }}>
                {guide.section_4_treatment.map((t, idx) => (
                  <li key={idx}>{t}</li>
                ))}
              </ul>
            </div>

            <div className="mg-card-mint">
              <div style={{ fontSize: '0.75rem', fontWeight: 700, color: '#164F48', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                Section 5 • Food & Lifestyle
              </div>
              <h3 className="font-display" style={{ margin: '4px 0 10px', fontSize: '1.08rem', color: '#102C35', display: 'flex', alignItems: 'center', gap: 7 }}>
                <Apple size={18} color="#176B58" /> Gentle everyday habits
              </h3>
              <div style={{ display: 'grid', gap: 8 }}>
                {guide.section_5_food_lifestyle.map((item, idx) => (
                  <div
                    key={idx}
                    style={{
                      padding: '9px 12px',
                      borderRadius: 11,
                      background: 'rgba(255,255,255,0.8)',
                      fontSize: '0.86rem',
                    }}
                  >
                    <strong style={{ color: '#102C35' }}>{item.category}:</strong>{' '}
                    <span style={{ color: '#2F5651' }}>{item.tip}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Section 6 & 7: Follow-up & Outlook */}
          <div className="mg-grid-2">
            <div className="mg-card">
              <div style={{ fontSize: '0.75rem', fontWeight: 700, color: '#176B58', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                Section 6 • Follow-up & Monitoring
              </div>
              <h3 className="font-display" style={{ margin: '4px 0 8px', fontSize: '1.06rem', color: '#102C35', display: 'flex', alignItems: 'center', gap: 7 }}>
                <CalendarClock size={18} color="#176B58" /> Next check-up steps
              </h3>
              <p style={{ margin: 0, fontSize: '0.88rem', color: '#2F5651' }}>{guide.section_6_follow_up}</p>
            </div>

            <div className="mg-card">
              <div style={{ fontSize: '0.75rem', fontWeight: 700, color: '#176B58', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                Section 7 • Can This Condition Be Managed?
              </div>
              <h3 className="font-display" style={{ margin: '4px 0 8px', fontSize: '1.06rem', color: '#102C35', display: 'flex', alignItems: 'center', gap: 7 }}>
                <HeartPulse size={18} color="#176B58" /> Realistic & hopeful outlook
              </h3>
              <p style={{ margin: 0, fontSize: '0.88rem', color: '#2F5651' }}>{guide.section_7_outlook}</p>
            </div>
          </div>

          {/* Section 8: Final Message to the Patient */}
          <div
            className="mg-card-dark"
            style={{
              padding: '22px 24px',
              display: 'flex',
              gap: 14,
              alignItems: 'center',
            }}
          >
            <div
              style={{
                width: 46,
                height: 46,
                borderRadius: 14,
                background: 'rgba(220, 239, 232, 0.16)',
                display: 'grid',
                placeItems: 'center',
                flexShrink: 0,
              }}
            >
              <HeartHandshake size={24} color="#DCEFE8" />
            </div>
            <div>
              <div style={{ fontSize: '0.75rem', color: '#A9C8BC', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                Section 8 • Final Message to You
              </div>
              <p style={{ margin: '4px 0 6px', fontSize: '0.96rem', color: '#F4F1E8' }}>
                {guide.section_8_final_message}
              </p>
              <div style={{ fontSize: '0.76rem', color: '#A9C8BC', display: 'flex', alignItems: 'center', gap: 5 }}>
                <CheckCircle2 size={13} /> {guide.disclaimer}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
