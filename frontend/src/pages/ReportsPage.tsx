import { useEffect, useState } from 'react';
import {
  BookOpenText,
  Download,
  FileSearch,
  FileText,
  FileUp,
  Search,
  ShieldCheck,
  Trash2,
  Users,
} from 'lucide-react';
import { api } from '../api/client';
import { StructuredReportView } from '../components/reports/StructuredReportView';
import { PageRoute, ReportExtractionDetail, ReportSecureItem } from '../types/api';
import {
  EmptyState,
  formatBytes,
  formatDateTime,
  Modal,
  MotionPage,
  VerificationBadge,
} from '../components/ui/DesignSystem';

export function ReportsPage({
  onNavigate,
  onSelectReport,
}: {
  onNavigate: (r: PageRoute) => void;
  onSelectReport: (reportId: string, nextRoute: PageRoute) => void;
}) {
  const [loading, setLoading] = useState(true);
  const [owned, setOwned] = useState<ReportSecureItem[]>([]);
  const [shared, setShared] = useState<ReportSecureItem[]>([]);
  const [search, setSearch] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<ReportSecureItem | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [ocrModal, setOcrModal] = useState<{ report: ReportSecureItem; detail: ReportExtractionDetail } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadAll = () => {
    setLoading(true);
    setError(null);
    api
      .listReports()
      .then((res) => {
        setOwned(res.reports);
        setShared(res.shared_reports);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to fetch reports.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleDownload = async (rep: ReportSecureItem) => {
    setBusyId(rep.id);
    setError(null);
    try {
      const { blob } = await api.downloadReportBlob(rep.id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = rep.original_filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to decrypt/download report.');
    } finally {
      setBusyId(null);
    }
  };

  const handleViewOcr = async (rep: ReportSecureItem) => {
    setBusyId(rep.id);
    setError(null);
    try {
      let detail: ReportExtractionDetail;
      try {
        detail = await api.getReportExtraction(rep.id);
      } catch {
        const proc = await api.processReportOcr(rep.id);
        detail = proc.extraction;
      }
      setOcrModal({ report: rep, detail });
      loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'OCR text unavailable.');
    } finally {
      setBusyId(null);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setError(null);
    try {
      await api.privacyDeleteReport(deleteTarget.id);
      setDeleteTarget(null);
      loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete report.');
    } finally {
      setDeleting(false);
    }
  };

  const filterFn = (r: ReportSecureItem) =>
    !search.trim() || r.original_filename.toLowerCase().includes(search.trim().toLowerCase());

  const visibleOwned = owned.filter(filterFn);
  const visibleShared = shared.filter(filterFn);

  const renderReportCard = (rep: ReportSecureItem, isOwner: boolean) => (
    <div
      key={rep.id}
      className="mg-card"
      style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 16 }}
    >
      <div style={{ minWidth: 240, flex: 1 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
          <FileText size={18} color="#176B58" />
          <strong style={{ fontSize: '0.98rem' }}>{rep.original_filename}</strong>
          {!isOwner && (
            <span className="mg-badge mg-badge-sky">
              <Users size={12} /> Shared Read-Only
            </span>
          )}
        </div>
        <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', display: 'flex', gap: 14, flexWrap: 'wrap' }}>
          <span>{formatBytes(rep.file_size)}</span>
          <span>Uploaded: {formatDateTime(rep.uploaded_at)}</span>
          <span>OCR: {rep.processing_status}</span>
          <span className="font-mono">{rep.encryption_algorithm}</span>
        </div>
        <div style={{ marginTop: 10 }}>
          <VerificationBadge status={rep.verification_status} />
        </div>
      </div>

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button
          type="button"
          className="mg-btn mg-btn-secondary mg-btn-sm"
          disabled={busyId === rep.id}
          onClick={() => void handleDownload(rep)}
        >
          <Download size={14} /> Download
        </button>
        <button
          type="button"
          className="mg-btn mg-btn-secondary mg-btn-sm"
          disabled={busyId === rep.id}
          onClick={() => void handleViewOcr(rep)}
        >
          <FileSearch size={14} /> OCR Text
        </button>
        <button
          type="button"
          className="mg-btn mg-btn-secondary mg-btn-sm"
          onClick={() => onSelectReport(rep.id, 'verification')}
        >
          <ShieldCheck size={14} /> Verify
        </button>
        <button
          type="button"
          className="mg-btn mg-btn-primary mg-btn-sm"
          onClick={() => onSelectReport(rep.id, 'explanation')}
        >
          <BookOpenText size={14} /> Explain
        </button>
        {isOwner && (
          <button
            type="button"
            className="mg-btn mg-btn-danger mg-btn-sm"
            onClick={() => setDeleteTarget(rep)}
          >
            <Trash2 size={14} /> Delete
          </button>
        )}
      </div>
    </div>
  );

  return (
    <MotionPage>
      <div style={{ display: 'grid', gap: 20 }}>
        <div className="mg-card-solid" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 14 }}>
          <div>
            <h1 className="font-display" style={{ margin: 0, fontSize: '1.45rem' }}>
              My Encrypted Reports
            </h1>
            <p style={{ margin: '4px 0 0', color: 'var(--text-secondary)', fontSize: '0.88rem' }}>
              Manage your AES-256-GCM encrypted medical files and view any reports explicitly shared with you via family consent.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <div style={{ position: 'relative', minWidth: 230 }}>
              <Search size={15} color="#64748b" style={{ position: 'absolute', left: 11, top: '50%', transform: 'translateY(-50%)' }} />
              <input
                className="mg-input"
                placeholder="Search filenames..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                style={{ paddingLeft: 34, paddingTop: 8, paddingBottom: 8 }}
              />
            </div>
            <button type="button" className="mg-btn mg-btn-primary" onClick={() => onNavigate('upload')}>
              <FileUp size={16} /> Upload New Report
            </button>
          </div>
        </div>

        {error && (
          <div role="alert" style={{ padding: '12px 16px', borderRadius: 12, background: 'var(--rose-soft)', color: 'var(--rose-600)' }}>
            {error}
          </div>
        )}

        {loading ? (
          <div style={{ display: 'grid', gap: 12 }}>
            <div className="mg-skeleton" style={{ height: 98 }} />
            <div className="mg-skeleton" style={{ height: 98 }} />
          </div>
        ) : visibleOwned.length === 0 ? (
          <EmptyState
            icon={<FileText size={26} />}
            title="No matching medical reports"
            description="Upload a PDF, JPG, or PNG medical report to store it encrypted at rest and run OCR, verification, and multilingual explanations."
            action={
              <button type="button" className="mg-btn mg-btn-primary" onClick={() => onNavigate('upload')}>
                <FileUp size={16} /> Upload First Report
              </button>
            }
          />
        ) : (
          <div style={{ display: 'grid', gap: 12 }}>{visibleOwned.map((r) => renderReportCard(r, true))}</div>
        )}

        {visibleShared.length > 0 && (
          <div style={{ display: 'grid', gap: 12 }}>
            <h2 className="font-display" style={{ margin: '8px 0 0', fontSize: '1.18rem' }}>
              Shared With Me (Active Family Consent)
            </h2>
            {visibleShared.map((r) => renderReportCard(r, false))}
          </div>
        )}

        {/* OCR Extracted Text Modal */}
        <Modal
          open={Boolean(ocrModal)}
          onClose={() => setOcrModal(null)}
          title={`Extracted OCR Text — ${ocrModal?.report.original_filename || ''}`}
          maxWidth={720}
        >
          {ocrModal && (
            <div style={{ display: 'grid', gap: 12 }}>
              <div style={{ fontSize: '0.84rem', color: 'var(--text-secondary)', display: 'flex', gap: 14, flexWrap: 'wrap' }}>
                <span>Engine: <strong>{ocrModal.detail.ocr_engine || 'N/A'}</strong></span>
                <span>Pages: <strong>{ocrModal.detail.page_count}</strong></span>
                <span>Confidence: <strong>{ocrModal.detail.average_confidence ?? 'N/A'}%</strong></span>
              </div>
              {ocrModal.detail.classification && (
                <StructuredReportView
                  reportId={ocrModal.report.id}
                  detail={ocrModal.detail}
                  isOwner={ocrModal.report.access_type !== 'shared_consent'}
                  onUpdated={(updated) => {
                    setOcrModal((prev) => (prev ? { ...prev, detail: updated } : prev));
                    loadAll();
                  }}
                />
              )}
              {ocrModal.detail.pages.map((p) => (
                <div key={p.page_number} style={{ background: 'var(--bg-subtle)', padding: 14, borderRadius: 12, border: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--teal-700)', marginBottom: 6 }}>
                    Page {p.page_number} ({p.source_mode})
                  </div>
                  <pre className="font-mono" style={{ margin: 0, whiteSpace: 'pre-wrap', fontSize: '0.8rem', lineHeight: 1.5 }}>
                    {p.text || '(No text extracted on this page)'}
                  </pre>
                </div>
              ))}
            </div>
          )}
        </Modal>

        {/* Delete Confirmation Modal */}
        <Modal
          open={Boolean(deleteTarget)}
          onClose={() => setDeleteTarget(null)}
          title="Confirm Encrypted Report Deletion"
          maxWidth={480}
        >
          {deleteTarget && (
            <div style={{ display: 'grid', gap: 16 }}>
              <p style={{ margin: 0, fontSize: '0.92rem', color: 'var(--text-secondary)' }}>
                Deleting <strong>{deleteTarget.original_filename}</strong> immediately purges the encrypted report and OCR
                files from private storage. Non-sensitive security audit logs remain retained for accountability.
              </p>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
                <button type="button" className="mg-btn mg-btn-secondary" onClick={() => setDeleteTarget(null)}>
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={deleting}
                  className="mg-btn mg-btn-danger"
                  onClick={() => void confirmDelete()}
                >
                  {deleting ? 'Purging Encrypted File...' : 'Delete Permanently'}
                </button>
              </div>
            </div>
          )}
        </Modal>
      </div>
    </MotionPage>
  );
}
