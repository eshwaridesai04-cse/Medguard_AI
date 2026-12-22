import { DragEvent, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  Camera,
  CheckCircle2,
  Cpu,
  FileCheck2,
  FileUp,
  Loader2,
  Lock,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { LiveCameraCapture } from '../components/upload/LiveCameraCapture';
import { StructuredReportView } from '../components/reports/StructuredReportView';
import { api } from '../api/client';
import {
  ExtractedMeasurementDTO,
  PageRoute,
  ReportProcessResponse,
  ReportSecureItem,
} from '../types/api';
import {
  formatBytes,
  formatDateTime,
  MotionPage,
  TiltCard,
  VerificationBadge,
} from '../components/ui/DesignSystem';

export function UploadReportPage({
  onSelectReport,
}: {
  onSelectReport: (reportId: string, nextRoute: PageRoute) => void;
}) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [inputMode, setInputMode] = useState<'device' | 'camera'>('device');
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [stage, setStage] = useState<'idle' | 'uploading' | 'ocr' | 'done' | 'error'>('idle');
  const [uploadPct, setUploadPct] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [ocrWarning, setOcrWarning] = useState<string | null>(null);
  const [uploadedReport, setUploadedReport] = useState<ReportSecureItem | null>(null);
  const [processRes, setProcessRes] = useState<ReportProcessResponse | null>(null);
  const [measurements, setMeasurements] = useState<ExtractedMeasurementDTO[]>([]);
  const [confirming, setConfirming] = useState(false);
  const [dateCorrectionsEdited, setDateCorrectionsEdited] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [verifyDoneMsg, setVerifyDoneMsg] = useState<string | null>(null);
  const [history, setHistory] = useState<ReportSecureItem[]>([]);

  const loadHistory = () => {
    api
      .listReports()
      .then((res) => setHistory(res.reports))
      .catch(() => {});
  };

  useEffect(() => {
    loadHistory();
  }, []);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const clearSelectedFile = () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setSelectedFile(null);
    if (inputRef.current) inputRef.current.value = '';
  };

  const handleFilePick = (file: File | undefined | null) => {
    if (!file) return;
    setError(null);
    setOcrWarning(null);
    setVerifyDoneMsg(null);
    const allowedExt = /\.(pdf|jpg|jpeg|png)$/i;
    if (!allowedExt.test(file.name)) {
      setError('Unsupported file format. Please choose a PDF, JPG, JPEG, or PNG medical report.');
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setError('File exceeds the 10 MB maximum allowed upload size.');
      return;
    }
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    if (/\.(jpg|jpeg|png)$/i.test(file.name) || file.type.startsWith('image/')) {
      setPreviewUrl(URL.createObjectURL(file));
    } else {
      setPreviewUrl(null);
    }
    setSelectedFile(file);
    setInputMode('device');
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragOver(false);
    handleFilePick(e.dataTransfer.files?.[0]);
  };

  const runUploadAndOcr = async () => {
    if (!selectedFile) return;
    setError(null);
    setOcrWarning(null);
    setVerifyDoneMsg(null);
    setProcessRes(null);
    setMeasurements([]);
    setDateCorrectionsEdited(false);
    setStage('uploading');
    setUploadPct(5);

    let rep: ReportSecureItem;
    try {
      rep = await api.uploadReportWithProgress(selectedFile, (pct) => setUploadPct(pct));
      setUploadedReport(rep);
      loadHistory();
    } catch (err) {
      setStage('error');
      setError(err instanceof Error ? err.message : 'Encrypted upload failed.');
      return;
    }

    setStage('ocr');
    try {
      const proc = await api.processReportOcr(rep.id);
      setProcessRes(proc);
      setMeasurements(proc.measurements);
      setDateCorrectionsEdited(false);
      if (proc.extraction.warnings.length > 0) {
        setOcrWarning(proc.extraction.warnings.join(' '));
      }
      setStage('done');
      loadHistory();
    } catch (err) {
      // Upload succeeded cleanly even if OCR (e.g. missing host tesseract.exe for raster image) failed
      setStage('done');
      setOcrWarning(
        err instanceof Error
          ? `Report uploaded & encrypted cleanly, but OCR reported: ${err.message}`
          : 'Uploaded cleanly, OCR extraction could not complete.',
      );
    }
  };

  const confirmAllMeasurements = async () => {
    if (!uploadedReport || measurements.length === 0) return;
    setConfirming(true);
    setError(null);
    try {
      const res = await api.confirmExtractions(
        uploadedReport.id,
        measurements.map((m) => ({
          measurement_id: m.id,
          patient_confirmed: true,
          measured_at: m.measured_at || undefined,
          confirmation_notes: 'Confirmed by patient after upload review',
        })),
      );
      setMeasurements(res.measurements);
      setDateCorrectionsEdited(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to confirm extracted measurements.');
    } finally {
      setConfirming(false);
    }
  };

  const runVerificationNow = async () => {
    if (!uploadedReport) return;
    setVerifying(true);
    setError(null);
    try {
      const v = await api.verifyReport(uploadedReport.id);
      setVerifyDoneMsg(`Verification status: ${v.verification_status.replace(/_/g, ' ')}`);
      loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed.');
    } finally {
      setVerifying(false);
    }
  };

  return (
    <MotionPage>
      <div style={{ display: 'grid', gap: 22 }}>
        {/* Header & Security Notice */}
        <div className="mg-card-solid" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 14 }}>
          <div>
            <h1 className="font-display" style={{ margin: 0, fontSize: '1.45rem' }}>
              Upload & Process Medical Report
            </h1>
            <p style={{ margin: '4px 0 0', color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
              Files are validated by magic-byte signature, encrypted at rest with AES-256-GCM, and processed inside an isolated OCR sandbox.
            </p>
          </div>
          <span className="mg-badge mg-badge-teal">
            <Lock size={13} /> Max 10 MB • PDF, JPG, JPEG, PNG
          </span>
        </div>

        {/* Drag-and-Drop Zone / Live Camera Toggle */}
        <div className="mg-grid-asym">
          <div className="mg-card">
            <div style={{ display: 'flex', gap: 8, marginBottom: 14, flexWrap: 'wrap' }}>
              <button
                type="button"
                className={`mg-btn mg-btn-sm ${inputMode === 'device' ? 'mg-btn-primary' : 'mg-btn-secondary'}`}
                onClick={() => setInputMode('device')}
              >
                <FileUp size={15} /> Upload from Device
              </button>
              <button
                type="button"
                className={`mg-btn mg-btn-sm ${inputMode === 'camera' ? 'mg-btn-primary' : 'mg-btn-secondary'}`}
                onClick={() => setInputMode('camera')}
              >
                <Camera size={15} /> Capture Using Camera
              </button>
            </div>

            {inputMode === 'camera' ? (
              <LiveCameraCapture
                onCaptureConfirmed={(file) => handleFilePick(file)}
                onClose={() => setInputMode('device')}
              />
            ) : (
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragOver(true);
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={handleDrop}
              onClick={() => inputRef.current?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click();
              }}
              style={{
                border: `2px dashed ${dragOver ? 'var(--teal-500)' : 'rgba(15, 23, 42, 0.2)'}`,
                background: dragOver ? 'rgba(13, 148, 136, 0.08)' : 'var(--bg-subtle)',
                borderRadius: 18,
                padding: '38px 24px',
                textAlign: 'center',
                cursor: 'pointer',
                transition: 'all 0.2s ease',
              }}
            >
              <input
                ref={inputRef}
                type="file"
                accept=".pdf,.jpg,.jpeg,.png"
                style={{ display: 'none' }}
                onChange={(e) => handleFilePick(e.target.files?.[0])}
              />
              <div
                style={{
                  width: 60,
                  height: 60,
                  borderRadius: 18,
                  background: 'linear-gradient(135deg, #176B58, #164F48)',
                  color: '#fff',
                  display: 'grid',
                  placeItems: 'center',
                  margin: '0 auto 14px',
                  boxShadow: '0 10px 24px -6px rgba(13, 148, 136, 0.45)',
                }}
              >
                <FileUp size={28} />
              </div>
              <div className="font-display" style={{ fontSize: '1.12rem', fontWeight: 700, marginBottom: 6 }}>
                Drag & drop your medical report here
              </div>
              <p style={{ margin: '0 0 16px', fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
                Supports lab PDFs (digital or scanned), JPG, JPEG, and PNG images up to 10 MB.
              </p>
              <button
                type="button"
                className="mg-btn mg-btn-secondary"
                onClick={(e) => {
                  e.stopPropagation();
                  inputRef.current?.click();
                }}
              >
                Browse Files
              </button>
            </div>
            )}

            {selectedFile && (
              <div
                style={{
                  marginTop: 16,
                  padding: '14px 16px',
                  borderRadius: 14,
                  background: '#ffffff',
                  border: '1px solid var(--border-teal)',
                  display: 'grid',
                  gap: 12,
                }}
              >
                {previewUrl && (
                  <div
                    style={{
                      borderRadius: 12,
                      overflow: 'hidden',
                      border: '1px solid rgba(23, 59, 55, 0.12)',
                      background: '#F4F1E8',
                      textAlign: 'center',
                    }}
                  >
                    <img
                      src={previewUrl}
                      alt="Selected medical report preview"
                      style={{ maxWidth: '100%', maxHeight: 240, objectFit: 'contain', display: 'block', margin: '0 auto' }}
                    />
                  </div>
                )}
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: 12,
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 700, fontSize: '0.94rem' }}>{selectedFile.name}</div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                      {formatBytes(selectedFile.size)} • {selectedFile.type || 'Detected on upload'}
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      disabled={stage === 'uploading' || stage === 'ocr'}
                      className="mg-btn mg-btn-secondary mg-btn-sm"
                      onClick={() => clearSelectedFile()}
                    >
                      <Trash2 size={14} /> Remove
                    </button>
                    <button
                      type="button"
                      disabled={stage === 'uploading' || stage === 'ocr'}
                      className="mg-btn mg-btn-primary"
                      onClick={() => void runUploadAndOcr()}
                    >
                      {stage === 'uploading' || stage === 'ocr' ? (
                        <Loader2 size={16} style={{ animation: 'spin 1s linear infinite' }} />
                      ) : (
                        <Sparkles size={16} />
                      )}
                      {stage === 'uploading'
                        ? `Encrypting & Uploading (${uploadPct}%)...`
                        : stage === 'ocr'
                          ? 'Extracting Medical Parameters...'
                          : 'Encrypt, Upload & Extract'}
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Animated Progress Bar */}
            {(stage === 'uploading' || stage === 'ocr') && (
              <div style={{ marginTop: 14 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', marginBottom: 6, fontWeight: 600 }}>
                  <span>{stage === 'uploading' ? 'AES-256-GCM Upload Progress' : 'Running PyMuPDF / OpenCV OCR Pipeline'}</span>
                  <span>{stage === 'uploading' ? `${uploadPct}%` : 'Processing...'}</span>
                </div>
                <div style={{ height: 8, borderRadius: 999, background: '#e2e8f0', overflow: 'hidden' }}>
                  <div
                    style={{
                      width: `${stage === 'ocr' ? 100 : uploadPct}%`,
                      height: '100%',
                      background: 'linear-gradient(90deg, #176B58, #164F48)',
                      transition: 'width 0.25s ease',
                    }}
                  />
                </div>
              </div>
            )}

            {error && (
              <div role="alert" style={{ marginTop: 14, padding: '12px 14px', borderRadius: 12, background: 'var(--rose-soft)', color: 'var(--rose-600)', fontSize: '0.88rem', display: 'flex', gap: 9 }}>
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{error}</span>
              </div>
            )}

            {ocrWarning && (
              <div style={{ marginTop: 14, padding: '12px 14px', borderRadius: 12, background: 'var(--amber-soft)', color: '#92400e', fontSize: '0.86rem' }}>
                <strong>Processing Notice:</strong> {ocrWarning}
              </div>
            )}
          </div>

          {/* Pipeline Status Summary */}
          <TiltCard>
            <h3 style={{ margin: '0 0 12px', fontSize: '1.05rem', display: 'flex', alignItems: 'center', gap: 8 }}>
              <Cpu size={18} color="#176B58" /> Processing Telemetry
            </h3>
            {uploadedReport ? (
              <div style={{ display: 'grid', gap: 10, fontSize: '0.86rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-muted)' }}>Storage Encryption:</span>
                  <span className="mg-badge mg-badge-emerald">{uploadedReport.encryption_algorithm}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-muted)' }}>SHA-256 Prefix:</span>
                  <code style={{ fontSize: '0.78rem' }}>{uploadedReport.file_checksum.slice(0, 16)}...</code>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-muted)' }}>OCR Engine:</span>
                  <strong>{processRes?.extraction.ocr_engine || uploadedReport.processing_status}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-muted)' }}>OCR Confidence:</span>
                  <strong>
                    {processRes?.extraction.average_confidence != null
                      ? `${processRes.extraction.average_confidence}%`
                      : 'N/A'}
                  </strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-muted)' }}>Extracted Rows:</span>
                  <strong>{measurements.length}</strong>
                </div>

                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8 }}>
                  <button
                    type="button"
                    disabled={verifying}
                    className="mg-btn mg-btn-primary mg-btn-sm"
                    onClick={() => void runVerificationNow()}
                  >
                    <ShieldCheck size={14} /> {verifying ? 'Verifying...' : 'Run Verification'}
                  </button>
                  <button
                    type="button"
                    className="mg-btn mg-btn-secondary mg-btn-sm"
                    onClick={() => onSelectReport(uploadedReport.id, 'verification')}
                  >
                    Verification Details
                  </button>
                  <button
                    type="button"
                    className="mg-btn mg-btn-secondary mg-btn-sm"
                    onClick={() => onSelectReport(uploadedReport.id, 'explanation')}
                  >
                    Multilingual Explanation
                  </button>
                </div>

                {verifyDoneMsg && (
                  <div style={{ padding: '8px 12px', borderRadius: 10, background: 'var(--emerald-soft)', color: 'var(--emerald-600)', fontWeight: 600 }}>
                    {verifyDoneMsg}
                  </div>
                )}
              </div>
            ) : (
              <div style={{ fontSize: '0.86rem', color: 'var(--text-secondary)', display: 'grid', gap: 10 }}>
                <p style={{ margin: 0 }}>
                  Select a synthetic lab report PDF or image to view live encryption, OCR confidence, and parameter extraction telemetry.
                </p>
                <div style={{ padding: '10px 12px', borderRadius: 10, background: 'var(--bg-subtle)', border: '1px solid var(--border-subtle)', fontSize: '0.8rem' }}>
                  <strong>Responsible Confirmation:</strong> Extracted measurements require your confirmation before appearing in finalized longitudinal graphs.
                </div>
              </div>
            )}
          </TiltCard>
        </div>

        {/* Universal Report Classification & Type-Specific Structured View */}
        {processRes && uploadedReport && processRes.extraction.classification && (
          <div className="mg-card">
            <StructuredReportView
              reportId={uploadedReport.id}
              detail={processRes.extraction}
              isOwner={true}
              onUpdated={(updated) => {
                setProcessRes((prev) => (prev ? { ...prev, extraction: updated } : prev));
                if (updated.classification?.category === 'laboratory') {
                  api.getReportMeasurements(uploadedReport.id).then((rows) => {
                    setMeasurements(rows);
                    setDateCorrectionsEdited(false);
                  }).catch(() => {});
                } else {
                  setMeasurements([]);
                }
                loadHistory();
              }}
            />
          </div>
        )}

        {/* Extracted Measurements Table + Confirm Action */}
        {measurements.length > 0 && (
          <div className="mg-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12, marginBottom: 14 }}>
              <div>
                <h2 style={{ margin: 0, fontSize: '1.12rem' }}>Extracted Clinical Parameters</h2>
                <p style={{ margin: '2px 0 0', fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                  Verify values against your original report before adding them to finalized longitudinal trends.
                </p>
              </div>
              <button
                type="button"
                disabled={confirming || (measurements.every((m) => m.patient_confirmed) && !dateCorrectionsEdited)}
                className="mg-btn mg-btn-primary mg-btn-sm"
                onClick={() => void confirmAllMeasurements()}
              >
                <CheckCircle2 size={15} />
                {measurements.every((m) => m.patient_confirmed) && !dateCorrectionsEdited
                  ? 'All Parameters Confirmed'
                  : confirming
                    ? 'Confirming...'
                    : measurements.every((m) => m.patient_confirmed)
                      ? 'Save Examination Date'
                      : 'Confirm Extracted Measurements'}
              </button>
            </div>

            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.88rem' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-strong)', textAlign: 'left', color: 'var(--text-muted)' }}>
                    <th style={{ padding: '10px 8px' }}>Parameter</th>
                    <th style={{ padding: '10px 8px' }}>Value</th>
                    <th style={{ padding: '10px 8px' }}>Examination Date</th>
                    <th style={{ padding: '10px 8px' }}>Unit</th>
                    <th style={{ padding: '10px 8px' }}>Printed Lab Range</th>
                    <th style={{ padding: '10px 8px' }}>OCR Conf.</th>
                    <th style={{ padding: '10px 8px' }}>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {measurements.map((m) => (
                    <tr key={m.id} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                      <td style={{ padding: '10px 8px', fontWeight: 600 }}>{m.test_name}</td>
                      <td style={{ padding: '10px 8px' }} className="font-mono">
                        {m.numerical_value ?? m.original_value_text}
                      </td>
                      <td style={{ padding: '10px 8px' }}>
                        <input
                          type="date"
                          aria-label={`Examination date for ${m.test_name}`}
                          value={m.measured_at?.slice(0, 10) || ''}
                          onChange={(event) => {
                            const value = event.target.value;
                            setMeasurements((current) =>
                              current.map((item) =>
                                item.id === m.id
                                  ? { ...item, measured_at: value ? `${value}T00:00:00.000Z` : null }
                                  : item,
                              ),
                            );
                            setDateCorrectionsEdited(true);
                          }}
                        />
                      </td>
                      <td style={{ padding: '10px 8px' }}>{m.unit || '—'}</td>
                      <td style={{ padding: '10px 8px' }}>{m.reference_range_text || 'Not printed'}</td>
                      <td style={{ padding: '10px 8px' }}>
                        {m.extraction_confidence != null ? `${m.extraction_confidence.toFixed(0)}%` : '—'}
                      </td>
                      <td style={{ padding: '10px 8px' }}>
                        {m.patient_confirmed ? (
                          <span className="mg-badge mg-badge-emerald">Confirmed</span>
                        ) : (
                          <span className="mg-badge mg-badge-amber">Pending Review</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Recent History */}
        <div className="mg-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <h2 style={{ margin: 0, fontSize: '1.08rem' }}>Uploaded Report History</h2>
            <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>{history.length} active encrypted file(s)</span>
          </div>
          {history.length === 0 ? (
            <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--text-muted)' }}>No reports uploaded yet.</p>
          ) : (
            <div style={{ display: 'grid', gap: 8 }}>
              {history.slice(0, 5).map((r) => (
                <div
                  key={r.id}
                  style={{
                    padding: '10px 14px',
                    borderRadius: 12,
                    background: 'var(--bg-subtle)',
                    border: '1px solid var(--border-subtle)',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: 10,
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600, fontSize: '0.9rem' }}>{r.original_filename}</div>
                    <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                      {formatBytes(r.file_size)} • {formatDateTime(r.uploaded_at)} • OCR: {r.processing_status}
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                    <VerificationBadge status={r.verification_status} />
                    <button
                      type="button"
                      className="mg-btn mg-btn-secondary mg-btn-sm"
                      onClick={() => onSelectReport(r.id, 'verification')}
                    >
                      <FileCheck2 size={14} /> Open Verify
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </MotionPage>
  );
}
