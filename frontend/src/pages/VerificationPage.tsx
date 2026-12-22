import { FormEvent, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FileSearch,
  Loader2,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../api/client';
import {
  PageRoute,
  ReportSecureItem,
  VerificationResultResponse,
} from '../types/api';
import { EmptyState, formatDateTime, MotionPage, TiltCard } from '../components/ui/DesignSystem';
import { useI18n } from '../i18n/translations';

export function VerificationPage({
  selectedReportId,
  onSelectReportId,
  onNavigate,
}: {
  selectedReportId: string | null;
  onSelectReportId: (id: string) => void;
  onNavigate: (r: PageRoute) => void;
}) {
  const { t } = useI18n();
  const [reports, setReports] = useState<ReportSecureItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [verifying, setVerifying] = useState(false);
  const [result, setResult] = useState<VerificationResultResponse | null>(null);
  const [trustedChecksum, setTrustedChecksum] = useState('');
  const [trustedSource, setTrustedSource] = useState('');
  const [reviewDecision, setReviewDecision] = useState<'confirmed_valid' | 'flagged_issue' | 'needs_reupload'>('confirmed_valid');
  const [reviewNotes, setReviewNotes] = useState('');
  const [submittingReview, setSubmittingReview] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listReports()
      .then((repList) => {
        const all = [...repList.reports, ...repList.shared_reports];
        setReports(all);
        if (!selectedReportId && all.length > 0) {
          onSelectReportId(all[0].id);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load reports.'))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const activeReport = reports.find((r) => r.id === selectedReportId) || null;

  useEffect(() => {
    if (!selectedReportId || !activeReport) {
      setResult(null);
      return;
    }
    if (activeReport.verification_status === 'pending_verification') {
      setResult(null);
      return;
    }
    setError(null);
    api
      .getReportVerification(selectedReportId)
      .then(setResult)
      .catch(() => setResult(null));
  }, [selectedReportId, activeReport]);

  const runVerification = async () => {
    if (!selectedReportId) return;
    setVerifying(true);
    setError(null);
    try {
      const payload =
        trustedChecksum.trim().length === 64
          ? {
              trusted_reference_checksum: trustedChecksum.trim(),
              trusted_source_name: trustedSource.trim() || 'Authoritative Lab Registry',
            }
          : {};
      const res = await api.verifyReport(selectedReportId, payload);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to verify report.');
    } finally {
      setVerifying(false);
    }
  };

  const handleManualReview = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedReportId || reviewNotes.trim().length < 3) return;
    setSubmittingReview(true);
    setError(null);
    try {
      const updated = await api.submitManualReview(selectedReportId, {
        review_decision: reviewDecision,
        notes: reviewNotes.trim(),
      });
      setResult(updated);
      setReviewNotes('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit review.');
    } finally {
      setSubmittingReview(false);
    }
  };

  const severityColor = (sev: string) => {
    if (sev === 'high') return { bg: 'var(--rose-soft)', color: 'var(--rose-600)' };
    if (sev === 'warning') return { bg: 'var(--amber-soft)', color: 'var(--amber-600)' };
    return { bg: 'var(--teal-soft)', color: 'var(--teal-700)' };
  };

  return (
    <MotionPage>
      <div style={{ display: 'grid', gap: 20 }}>
        {/* Selector + Responsible AI Notice */}
        <div className="mg-card-solid" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 14 }}>
          <div>
            <h1 className="font-display" style={{ margin: 0, fontSize: '1.45rem' }}>
              {t('ver_title')}
            </h1>
            <p style={{ margin: '4px 0 0', fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
              {t('ver_subtitle')}
            </p>
          </div>
          {reports.length > 0 && (
            <div style={{ minWidth: 260 }}>
              <select
                aria-label="Select report to verify"
                className="mg-select"
                value={selectedReportId || ''}
                onChange={(e) => onSelectReportId(e.target.value)}
              >
                {reports.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.original_filename} ({r.access_type === 'shared_consent' ? 'Shared' : 'Owned'})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {error && (
          <div role="alert" style={{ padding: '12px 14px', borderRadius: 12, background: 'var(--rose-soft)', color: 'var(--rose-600)' }}>
            {error}
          </div>
        )}

        {loading ? (
          <div className="mg-skeleton" style={{ height: 220 }} />
        ) : reports.length === 0 ? (
          <EmptyState
            icon={<ShieldCheck size={26} />}
            title="No reports available for verification"
            description="Upload a medical report first to inspect SHA-256 duplicates, perceptual hashes, and consistency checks."
            action={
              <button type="button" className="mg-btn mg-btn-primary" onClick={() => onNavigate('upload')}>
                Upload Medical Report
              </button>
            }
          />
        ) : (
          <>
            {/* Trigger & Trusted Source Panel */}
            {activeReport?.access_type === 'owner' && (
              <div className="mg-card">
                <div className="mg-grid-asym" style={{ alignItems: 'end' }}>
                  <div className="mg-grid-2" style={{ gap: 12 }}>
                    <div>
                      <label className="mg-label" htmlFor="trusted-sha">
                        Optional Authoritative SHA-256 Checksum (64 hex chars)
                      </label>
                      <input
                        id="trusted-sha"
                        className="mg-input font-mono"
                        placeholder="Leave blank for standard checks"
                        value={trustedChecksum}
                        onChange={(e) => setTrustedChecksum(e.target.value)}
                        style={{ fontSize: '0.82rem' }}
                      />
                    </div>
                    <div>
                      <label className="mg-label" htmlFor="trusted-src">
                        Authoritative Issuer Name (Optional)
                      </label>
                      <input
                        id="trusted-src"
                        className="mg-input"
                        placeholder="e.g. Lab Digital Registry"
                        value={trustedSource}
                        onChange={(e) => setTrustedSource(e.target.value)}
                      />
                    </div>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    <button
                      type="button"
                      disabled={verifying}
                      className="mg-btn mg-btn-primary"
                      onClick={() => void runVerification()}
                    >
                      {verifying ? <Loader2 size={16} style={{ animation: 'spin 1s linear infinite' }} /> : <ShieldCheck size={16} />}
                      {verifying ? 'Running Checks...' : result ? 'Re-Run Verification Checks' : 'Run Verification Checks'}
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Main Verification Result Summary (Patient-friendly, no ML/algorithm jargon) */}
            {result ? (
              <div style={{ display: 'grid', gap: 18 }}>
                <TiltCard>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 14 }}>
                    <div style={{ maxWidth: 740 }}>
                      <div style={{ marginBottom: 10 }}>
                        <span className={`mg-badge ${result.duplicate_detected ? 'mg-badge-amber' : 'mg-badge-emerald'}`}>
                          {result.duplicate_detected ? t('ver_dup_found') : t('ver_new_upload')}
                        </span>
                      </div>
                      <h2 style={{ margin: '0 0 8px', fontSize: '1.22rem' }}>
                        {result.duplicate_detected ? t('ver_dup_heading') : t('ver_new_heading')}
                      </h2>
                      <p style={{ margin: 0, color: 'var(--text-secondary)', fontSize: '0.94rem' }}>
                        {result.explanation}
                      </p>
                    </div>
                    <div style={{ display: 'grid', gap: 6, fontSize: '0.84rem', minWidth: 210 }}>
                      <div>Status: <strong>{result.duplicate_detected ? 'Duplicate Found' : 'Unique Upload'}</strong></div>
                      <div>Checked: <strong>{formatDateTime(result.created_at)}</strong></div>
                    </div>
                  </div>
                </TiltCard>

                {/* Evidence Cards */}
                <div className="mg-card">
                  <h3 style={{ margin: '0 0 14px', fontSize: '1.08rem' }}>
                    Detailed Verification Evidence ({result.evidence_items.length})
                  </h3>
                  {result.evidence_items.length === 0 ? (
                    <p style={{ margin: 0, fontSize: '0.9rem', color: 'var(--text-secondary)' }}>
                      No warnings or anomalies were raised by available consistency, duplicate, or metadata rules.
                    </p>
                  ) : (
                    <div style={{ display: 'grid', gap: 12 }}>
                      {result.evidence_items.map((ev) => {
                        const tone = severityColor(ev.severity);
                        return (
                          <div
                            key={ev.id}
                            style={{
                              padding: '14px 16px',
                              borderRadius: 14,
                              background: 'var(--bg-subtle)',
                              border: '1px solid var(--border-subtle)',
                            }}
                          >
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 6 }}>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                <span className="mg-badge" style={{ background: tone.bg, color: tone.color }}>
                                  {ev.severity === 'high' ? <AlertTriangle size={12} /> : <CheckCircle2 size={12} />}
                                  {ev.check_id} • {ev.severity.toUpperCase()}
                                </span>
                                <strong>{ev.finding}</strong>
                              </div>
                              <span style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                                {ev.check_type}
                              </span>
                            </div>
                            {ev.supporting_evidence && (
                              <p style={{ margin: '0 0 6px', fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
                                {ev.supporting_evidence}
                              </p>
                            )}
                            {ev.recommended_action && (
                              <div style={{ fontSize: '0.82rem', color: 'var(--teal-700)', fontWeight: 500 }}>
                                Next Step: {ev.recommended_action}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* Manual Review Form (Owner-Only) */}
                {activeReport?.access_type === 'owner' && (
                  <div className="mg-card">
                    <h3 style={{ margin: '0 0 12px', fontSize: '1.05rem' }}>Record Patient Manual Verification Note</h3>
                    <form onSubmit={handleManualReview} className="mg-grid-asym" style={{ alignItems: 'end', gap: 14 }}>
                      <div className="mg-grid-2" style={{ gap: 12 }}>
                        <div>
                          <label className="mg-label" htmlFor="rev-dec">Decision</label>
                          <select
                            id="rev-dec"
                            className="mg-select"
                            value={reviewDecision}
                            onChange={(e) => setReviewDecision(e.target.value as 'confirmed_valid' | 'flagged_issue' | 'needs_reupload')}
                          >
                            <option value="confirmed_valid">Confirmed Valid</option>
                            <option value="flagged_issue">Flagged Issue</option>
                            <option value="needs_reupload">Needs Reupload</option>
                          </select>
                        </div>
                        <div>
                          <label className="mg-label" htmlFor="rev-notes">Verification Notes</label>
                          <input
                            id="rev-notes"
                            className="mg-input"
                            required
                            minLength={3}
                            placeholder="Matches printed lab sheet date..."
                            value={reviewNotes}
                            onChange={(e) => setReviewNotes(e.target.value)}
                          />
                        </div>
                      </div>
                      <button type="submit" disabled={submittingReview} className="mg-btn mg-btn-secondary">
                        {submittingReview ? 'Saving Review...' : 'Save Review Decision'}
                      </button>
                    </form>
                  </div>
                )}
              </div>
            ) : (
              <EmptyState
                icon={<FileSearch size={24} />}
                title="Verification has not been run on this report yet"
                description="Click 'Run Verification Checks' above to inspect duplicates, metadata integrity, and parameter consistency."
              />
            )}

            {/* Honest patient-friendly verification disclaimer */}
          </>
        )}
      </div>
    </MotionPage>
  );
}
