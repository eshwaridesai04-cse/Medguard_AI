import { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FileQuestion,
  HeartPulse,
  Microscope,
  Pill,
  ScanLine,
  Stethoscope,
} from 'lucide-react';
import { api } from '../../api/client';
import { ReportClassificationDTO, ReportExtractionDetail } from '../../types/api';

const CATEGORY_OPTIONS = [
  { value: 'laboratory', label: 'Laboratory Report' },
  { value: 'radiology', label: 'Radiology / Imaging Report' },
  { value: 'cardiology', label: 'Cardiology Report' },
  { value: 'pathology', label: 'Pathology Report' },
  { value: 'prescription', label: 'Prescription' },
  { value: 'discharge_summary', label: 'Discharge Summary' },
  { value: 'consultation_note', label: 'Consultation Note' },
  { value: 'operative_report', label: 'Operative Report' },
  { value: 'other_clinical', label: 'Other Clinical Document' },
  { value: 'unknown', label: 'Unknown / Unsupported' },
];

export function StructuredReportView({
  reportId,
  detail,
  isOwner = true,
  onUpdated,
}: {
  reportId: string;
  detail: ReportExtractionDetail;
  isOwner?: boolean;
  onUpdated?: (updated: ReportExtractionDetail) => void;
}) {
  const cls: ReportClassificationDTO | null | undefined = detail.classification;
  const structured = detail.structured_document;
  const sections = (structured?.sections || {}) as Record<string, unknown>;

  const [overrideCat, setOverrideCat] = useState(cls?.category || 'unknown');
  const [savingCls, setSavingCls] = useState(false);
  const [clsMsg, setClsMsg] = useState<string | null>(null);
  const [clsErr, setClsErr] = useState<string | null>(null);

  const handleSaveCategory = async () => {
    setSavingCls(true);
    setClsMsg(null);
    setClsErr(null);
    try {
      const updated = await api.updateReportClassification(reportId, { category: overrideCat });
      setClsMsg('Report type confirmed and re-extracted.');
      onUpdated?.(updated);
    } catch (err) {
      setClsErr(err instanceof Error ? err.message : 'Unable to update report type.');
    } finally {
      setSavingCls(false);
    }
  };

  const renderIcon = (cat?: string) => {
    if (cat === 'radiology') return <ScanLine size={18} />;
    if (cat === 'cardiology') return <HeartPulse size={18} />;
    if (cat === 'pathology') return <Microscope size={18} />;
    if (cat === 'prescription') return <Pill size={18} />;
    if (cat === 'unknown') return <FileQuestion size={18} />;
    return <Stethoscope size={18} />;
  };

  const renderTextField = (label: string, value: unknown) => {
    if (!value || (typeof value === 'string' && !value.trim())) return null;
    return (
      <div style={{ padding: 12, borderRadius: 12, background: 'var(--bg-subtle)', border: '1px solid var(--border-subtle)' }}>
        <div style={{ fontSize: '0.76rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--teal-700)', marginBottom: 4 }}>
          {label}
        </div>
        <div style={{ fontSize: '0.88rem', whiteSpace: 'pre-wrap', lineHeight: 1.5, color: 'var(--text-primary)' }}>
          {String(value)}
        </div>
      </div>
    );
  };

  const confPct = cls ? Math.round(cls.confidence * 100) : 0;

  return (
    <div style={{ display: 'grid', gap: 14 }}>
      {/* Classification Header Banner */}
      {cls && (
        <div
          style={{
            padding: '14px 16px',
            borderRadius: 14,
            background: cls.needs_user_confirmation ? '#fffbeb' : 'var(--teal-soft)',
            border: cls.needs_user_confirmation ? '1px solid #fcd34d' : '1px solid rgba(23,107,88,0.2)',
            display: 'grid',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              {renderIcon(cls.category)}
              <div>
                <div style={{ fontWeight: 700, fontSize: '0.96rem', color: '#102C35' }}>
                  Detected Type: {cls.subtype_label || cls.category_label}
                </div>
                <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                  Category: {cls.category_label} • Confidence: {confPct}% • Method: {cls.classification_method}
                  {cls.patient_confirmed ? ' • Confirmed by you' : ''}
                </div>
              </div>
            </div>
            <span className={`mg-badge ${cls.category === 'unknown' ? 'mg-badge-rose' : cls.needs_user_confirmation ? 'mg-badge-amber' : 'mg-badge-emerald'}`}>
              {cls.patient_confirmed ? (
                <>
                  <CheckCircle2 size={12} /> Confirmed
                </>
              ) : cls.needs_user_confirmation ? (
                <>
                  <AlertTriangle size={12} /> Please Confirm Type
                </>
              ) : (
                `${confPct}% Match`
              )}
            </span>
          </div>

          {cls.ambiguity_reason && (
            <div style={{ fontSize: '0.84rem', color: '#92400e' }}>{cls.ambiguity_reason}</div>
          )}

          {isOwner && (
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <select
                aria-label="Correct report category"
                className="mg-select"
                style={{ width: 'auto', minWidth: 220, padding: '6px 10px', fontSize: '0.84rem' }}
                value={overrideCat}
                onChange={(e) => setOverrideCat(e.target.value)}
              >
                {CATEGORY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="mg-btn mg-btn-secondary mg-btn-sm"
                disabled={savingCls}
                onClick={() => void handleSaveCategory()}
              >
                {savingCls ? 'Updating…' : 'Confirm / Change Type'}
              </button>
              {clsMsg && <span style={{ fontSize: '0.8rem', color: '#166534' }}>{clsMsg}</span>}
              {clsErr && <span style={{ fontSize: '0.8rem', color: '#b91c1c' }}>{clsErr}</span>}
            </div>
          )}
        </div>
      )}

      {/* Type-Specific Structured Sections */}
      {structured && structured.category === 'radiology' && (
        <div style={{ display: 'grid', gap: 10 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
            {renderTextField('Imaging Modality', sections.imaging_modality)}
            {renderTextField('Body Region', sections.body_region)}
            {renderTextField('Examination Date', sections.examination_date)}
          </div>
          {renderTextField('Clinical Indication', sections.clinical_indication)}
          {renderTextField('Protocol / Technique', sections.protocol_technique)}
          {renderTextField('Detailed Findings (Original Text)', sections.findings)}
          {renderTextField('Impression / Conclusion (Original Text)', sections.impression)}
          {renderTextField('Recommendations / Follow-Up', sections.recommendations)}
        </div>
      )}

      {structured && structured.category === 'cardiology' && (
        <div style={{ display: 'grid', gap: 10 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
            {renderTextField('Investigation Type', sections.investigation_type)}
            {renderTextField('Examination Date', sections.examination_date)}
            {renderTextField('Rhythm', sections.rhythm)}
          </div>
          {Array.isArray(sections.measurements) && sections.measurements.length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              {(sections.measurements as Array<{ name: string; value: string; unit: string }>).map((m, i) => (
                <span key={i} className="mg-badge mg-badge-teal font-mono">
                  {m.name}: {m.value} {m.unit}
                </span>
              ))}
            </div>
          )}
          {renderTextField('Observations (Original Text)', sections.observations)}
          {renderTextField('Interpretation / Conclusion (Original Text)', sections.interpretation)}
          {renderTextField('Recommendations', sections.recommendations)}
        </div>
      )}

      {structured && structured.category === 'pathology' && (
        <div style={{ display: 'grid', gap: 10 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
            {renderTextField('Specimen Type', sections.specimen_type)}
            {renderTextField('Collection Date', sections.collection_date)}
          </div>
          {renderTextField('Gross Description (Original Text)', sections.gross_description)}
          {renderTextField('Microscopic Description (Original Text)', sections.microscopic_description)}
          {renderTextField('Histopathological Findings', sections.histopathological_findings)}
          {renderTextField('Diagnosis / Impression (Original Text)', sections.diagnosis_impression)}
          {renderTextField('Comments / Recommendations', sections.comments_recommendations)}
        </div>
      )}

      {structured && structured.category === 'prescription' && (
        <div style={{ display: 'grid', gap: 10 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
            {renderTextField('Prescribing Date', sections.prescribing_date)}
            {renderTextField('Doctor Details', sections.doctor_details)}
          </div>
          {Array.isArray(sections.medications_as_printed) && sections.medications_as_printed.length > 0 && (
            <div style={{ display: 'grid', gap: 8 }}>
              <div style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--teal-700)' }}>
                Printed Medicine Lines (Verify with Doctor / Pharmacist)
              </div>
              {(sections.medications_as_printed as Array<{ printed_line: string }>).map((m, i) => (
                <div key={i} className="font-mono" style={{ padding: '8px 12px', borderRadius: 10, background: 'var(--bg-subtle)', fontSize: '0.84rem' }}>
                  {m.printed_line}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {structured &&
        ['discharge_summary', 'consultation_note', 'operative_report', 'other_clinical'].includes(
          structured.category,
        ) && (
          <div style={{ display: 'grid', gap: 10 }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
              {renderTextField('Admission Date', sections.admission_date)}
              {renderTextField('Discharge Date', sections.discharge_date)}
            </div>
            {renderTextField('Clinical History', sections.clinical_history)}
            {renderTextField('Diagnosis (As Documented)', sections.diagnosis_as_documented)}
            {renderTextField('Procedures & Treatment Recorded', sections.procedures_and_treatment)}
            {renderTextField('Discharge Instructions', sections.discharge_instructions)}
            {renderTextField('Follow-Up & Recommendations', sections.follow_up_recommendations)}
          </div>
        )}

      {structured && structured.category === 'unknown' && (
        <div
          role="alert"
          style={{
            padding: '14px 16px',
            borderRadius: 12,
            background: '#fff1f2',
            border: '1px solid rgba(225,29,72,0.28)',
            color: '#9f1239',
            fontSize: '0.88rem',
          }}
        >
          <strong>Unsupported or unrecognized document type.</strong> MedGuard did not force this document into laboratory test extraction. If this is a medical report, select the correct type above.
        </div>
      )}
    </div>
  );
}
