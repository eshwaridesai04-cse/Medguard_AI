import { FormEvent, useEffect, useState } from 'react';
import {
  Database,
  History,
  Lock,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  UserPlus,
  Users,
} from 'lucide-react';
import { api } from '../api/client';
import {
  PrivacyAccessHistoryResponse,
  PrivacyConsentListResponse,
  PrivacyDashboardResponse,
  PrivacySecurityEventsResponse,
  ReportSecureItem,
} from '../types/api';
import { formatBytes, formatDateTime, MotionPage } from '../components/ui/DesignSystem';
import { useI18n } from '../i18n/translations';

export function PrivacyPage() {
  const { t } = useI18n();
  const [tab, setTab] = useState<'consents' | 'history' | 'security' | 'data'>('consents');
  const [loading, setLoading] = useState(true);
  const [dash, setDash] = useState<PrivacyDashboardResponse | null>(null);
  void dash;
  const [consents, setConsents] = useState<PrivacyConsentListResponse | null>(null);
  const [history, setHistory] = useState<PrivacyAccessHistoryResponse | null>(null);
  const [securityEvents, setSecurityEvents] = useState<PrivacySecurityEventsResponse | null>(null);
  const [reports, setReports] = useState<ReportSecureItem[]>([]);
  const [onlyExternal, setOnlyExternal] = useState(false);

  // Grant consent form state
  const [authEmail, setAuthEmail] = useState('');
  const [scope, setScope] = useState<'read_reports' | 'read_measurements' | 'full'>('read_reports');
  const [relationship, setRelationship] = useState('Family Member');
  const [purpose, setPurpose] = useState('Family health review');
  const [targetReportId, setTargetReportId] = useState('');
  const [expiresHours, setExpiresHours] = useState(720);
  const [granting, setGranting] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = () => {
    setLoading(true);
    setError(null);
    Promise.all([
      api.getPrivacyDashboard(),
      api.getPrivacyConsents(),
      api.getPrivacyAccessHistory(50, onlyExternal),
      api.getPrivacySecurityEvents(50),
      api.listPrivacyOwnedReports(),
    ])
      .then(([d, c, h, s, r]) => {
        setDash(d);
        setConsents(c);
        setHistory(h);
        setSecurityEvents(s);
        setReports(r);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load privacy controls.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onlyExternal]);

  const handleGrant = async (e: FormEvent) => {
    e.preventDefault();
    setGranting(true);
    setError(null);
    setMsg(null);
    try {
      await api.grantPrivacyConsent({
        authorized_user_email: authEmail.trim().toLowerCase(),
        access_scope: scope,
        permitted_actions: 'read',
        relationship_label: relationship.trim() || undefined,
        purpose: purpose.trim() || undefined,
        target_report_id: targetReportId || null,
        expires_in_hours: expiresHours,
      });
      setAuthEmail('');
      setTargetReportId('');
      setMsg('Read-only consent granted cleanly and enforced by PostgreSQL RLS.');
      loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to grant consent.');
    } finally {
      setGranting(false);
    }
  };

  const handleRevoke = async (consentId: string) => {
    setError(null);
    setMsg(null);
    try {
      await api.revokePrivacyConsent(consentId);
      setMsg('Consent revoked immediately; subsequent recipient access is blocked.');
      loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to revoke consent.');
    }
  };

  const handleDeleteReport = async (rep: ReportSecureItem) => {
    setError(null);
    setMsg(null);
    try {
      await api.privacyDeleteReport(rep.id);
      setMsg(`Deleted '${rep.original_filename}' and purged encrypted storage blobs.`);
      loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete report.');
    }
  };

  return (
    <MotionPage>
      <div style={{ display: 'grid', gap: 20 }}>
        {/* Manage Family Access Header */}
        <div
          className="mg-card-dark"
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: 14,
            padding: '22px 26px',
          }}
        >
          <div>
            <h1 className="font-display" style={{ margin: '0 0 6px', fontSize: '1.5rem' }}>
              {t('priv_title')}
            </h1>
            <p style={{ margin: 0, fontSize: '0.88rem', color: '#DCEFE8' }}>
              {t('priv_subtitle')}
            </p>
          </div>
          <span className="mg-badge" style={{ background: 'rgba(16,185,129,0.2)', color: '#6ee7b7' }}>
            <ShieldCheck size={14} /> {t('private_protected')}
          </span>
        </div>

        {msg && (
          <div style={{ padding: '12px 16px', borderRadius: 12, background: 'var(--emerald-soft)', color: 'var(--emerald-600)', fontWeight: 600, fontSize: '0.9rem' }}>
            {msg}
          </div>
        )}
        {error && (
          <div role="alert" style={{ padding: '12px 16px', borderRadius: 12, background: 'var(--rose-soft)', color: 'var(--rose-600)', fontSize: '0.9rem' }}>
            {error}
          </div>
        )}

        {/* Section Tabs */}
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {(
            [
              { id: 'consents', label: t('priv_tab_consents'), icon: <Users size={15} /> },
              { id: 'history', label: t('priv_tab_history'), icon: <History size={15} /> },
              { id: 'security', label: t('priv_tab_security'), icon: <ShieldAlert size={15} /> },
              { id: 'data', label: t('priv_tab_data'), icon: <Database size={15} /> },
            ] as const
          ).map((tabItem) => (
            <button
              key={tabItem.id}
              type="button"
              className={`mg-btn ${tab === tabItem.id ? 'mg-btn-primary' : 'mg-btn-secondary'}`}
              onClick={() => setTab(tabItem.id)}
            >
              {tabItem.icon} {tabItem.label}
            </button>
          ))}
        </div>

        {loading ? (
          <div className="mg-skeleton" style={{ height: 260 }} />
        ) : tab === 'consents' ? (
          <div style={{ display: 'grid', gap: 18 }}>
            {/* Grant Consent Form */}
            <div className="mg-card">
              <h2 style={{ margin: '0 0 14px', fontSize: '1.1rem', display: 'flex', alignItems: 'center', gap: 8 }}>
                <UserPlus size={18} color="#176B58" /> Grant Scoped Read-Only Family Consent
              </h2>
              <form onSubmit={handleGrant} style={{ display: 'grid', gap: 12 }}>
                <div className="mg-grid-3">
                  <div>
                    <label className="mg-label" htmlFor="con-email">Authorized User Email</label>
                    <input
                      id="con-email"
                      type="email"
                      required
                      className="mg-input"
                      placeholder="family.member@example.com"
                      value={authEmail}
                      onChange={(e) => setAuthEmail(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mg-label" htmlFor="con-scope">Permitted Resource Scope</label>
                    <select
                      id="con-scope"
                      className="mg-select"
                      value={scope}
                      onChange={(e) => setScope(e.target.value as 'read_reports' | 'read_measurements' | 'full')}
                    >
                      <option value="read_reports">Read Reports Only (PDF/Explanations)</option>
                      <option value="read_measurements">Read Measurements Only (Trends)</option>
                      <option value="full">Full Reports + Measurements (Excludes Chat)</option>
                    </select>
                  </div>
                  <div>
                    <label className="mg-label" htmlFor="con-rel">Relationship Label</label>
                    <input
                      id="con-rel"
                      className="mg-input"
                      value={relationship}
                      onChange={(e) => setRelationship(e.target.value)}
                      placeholder="Parent / Spouse / Doctor"
                    />
                  </div>
                </div>

                <div className="mg-grid-3">
                  <div>
                    <label className="mg-label" htmlFor="con-rep">Limit to Specific Report (Recommended)</label>
                    <select
                      id="con-rep"
                      className="mg-select"
                      value={targetReportId}
                      onChange={(e) => setTargetReportId(e.target.value)}
                    >
                      <option value="">All active reports (in selected scope)</option>
                      {reports.map((r) => (
                        <option key={r.id} value={r.id}>{r.original_filename}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="mg-label" htmlFor="con-exp">Expires In (Hours)</label>
                    <input
                      id="con-exp"
                      type="number"
                      min={1}
                      max={8760}
                      className="mg-input"
                      value={expiresHours}
                      onChange={(e) => setExpiresHours(Number(e.target.value))}
                    />
                  </div>
                  <div>
                    <label className="mg-label" htmlFor="con-purpose">Purpose</label>
                    <input
                      id="con-purpose"
                      className="mg-input"
                      value={purpose}
                      onChange={(e) => setPurpose(e.target.value)}
                    />
                  </div>
                </div>

                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
                  <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                    Actions locked strictly to <code>read</code>; self-grants and Health Assistant sharing are blocked by RLS.
                  </span>
                  <button type="submit" disabled={granting} className="mg-btn mg-btn-primary">
                    <Lock size={15} /> {granting ? 'Granting...' : 'Grant Time-Bound Consent'}
                  </button>
                </div>
              </form>
            </div>

            {/* Granted By Me */}
            <div className="mg-card">
              <h3 style={{ margin: '0 0 12px', fontSize: '1.06rem' }}>
                Consents Granted by Me ({consents?.granted_by_me.length ?? 0})
              </h3>
              {!consents || consents.granted_by_me.length === 0 ? (
                <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: '0.9rem' }}>No sharing consents granted yet.</p>
              ) : (
                <div style={{ display: 'grid', gap: 10 }}>
                  {consents.granted_by_me.map((c) => (
                    <div
                      key={c.id}
                      style={{
                        padding: '12px 14px',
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
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                          <strong>{c.authorized_user_email || c.authorized_user_id}</strong>
                          <span className={`mg-badge ${c.is_active ? 'mg-badge-emerald' : c.status_label === 'revoked' ? 'mg-badge-rose' : 'mg-badge-amber'}`}>
                            {c.status_label.toUpperCase()}
                          </span>
                          <span className="mg-badge mg-badge-neutral">{c.access_scope} ({c.permitted_actions})</span>
                        </div>
                        <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: 4 }}>
                          {c.relationship_label ? `${c.relationship_label} • ` : ''}
                          {c.target_report_id ? 'Single-report scoped • ' : 'All scoped reports • '}
                          Expires: {formatDateTime(c.expires_at)}
                        </div>
                      </div>
                      {c.is_active && (
                        <button type="button" className="mg-btn mg-btn-danger mg-btn-sm" onClick={() => void handleRevoke(c.id)}>
                          Revoke Access
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : tab === 'history' ? (
          <div className="mg-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Chronological Access History</h2>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: '0.84rem', cursor: 'pointer' }}>
                <input type="checkbox" checked={onlyExternal} onChange={(e) => setOnlyExternal(e.target.checked)} />
                Show external / family / denied events only
              </label>
            </div>
            <div style={{ display: 'grid', gap: 8 }}>
              {history?.events.map((ev) => (
                <div
                  key={ev.id}
                  style={{
                    padding: '10px 14px',
                    borderRadius: 10,
                    background: 'var(--bg-subtle)',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: 10,
                    fontSize: '0.85rem',
                  }}
                >
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <span className={`mg-badge ${ev.outcome === 'denied' ? 'mg-badge-rose' : 'mg-badge-teal'}`}>
                      {ev.outcome}
                    </span>
                    <code style={{ fontWeight: 600 }}>{ev.action}</code>
                    <span style={{ color: 'var(--text-muted)' }}>({ev.actor_relationship})</span>
                  </div>
                  <span style={{ color: 'var(--text-muted)', fontSize: '0.78rem' }}>{formatDateTime(ev.timestamp)}</span>
                </div>
              ))}
            </div>
          </div>
        ) : tab === 'security' ? (
          <div className="mg-card">
            <h2 style={{ margin: '0 0 12px', fontSize: '1.1rem' }}>
              Account Security Events ({securityEvents?.total_security_events ?? 0} • Denied: {securityEvents?.denied_attempts_count ?? 0})
            </h2>
            <div style={{ display: 'grid', gap: 8 }}>
              {securityEvents?.events.map((ev) => (
                <div
                  key={ev.id}
                  style={{
                    padding: '10px 14px',
                    borderRadius: 10,
                    background: ev.outcome === 'denied' ? '#fff1f2' : 'var(--bg-subtle)',
                    border: `1px solid ${ev.outcome === 'denied' ? 'rgba(225,29,72,0.22)' : 'var(--border-subtle)'}`,
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: 10,
                    fontSize: '0.85rem',
                  }}
                >
                  <div>
                    <code style={{ fontWeight: 700 }}>{ev.action}</code> •{' '}
                    <span style={{ color: 'var(--text-secondary)' }}>{ev.resource_type}</span> •{' '}
                    <span>{ev.actor_relationship}</span>
                  </div>
                  <span style={{ color: 'var(--text-muted)', fontSize: '0.78rem' }}>{formatDateTime(ev.timestamp)}</span>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div style={{ display: 'grid', gap: 18 }}>
            <div className="mg-card">
              <h2 style={{ margin: '0 0 10px', fontSize: '1.1rem' }}>Data Retention & Safe Deletion Policy</h2>
              {dash && (
                <div style={{ display: 'grid', gap: 8, fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
                  <div><strong>Deletion Behavior:</strong> {dash.retention_and_deletion_policy.report_deletion_behavior}</div>
                  <div><strong>Audit Retention:</strong> {dash.retention_and_deletion_policy.audit_log_retention_note}</div>
                  <ul style={{ margin: '4px 0 0', paddingLeft: 20 }}>
                    {dash.retention_and_deletion_policy.limitations.map((lim, i) => (
                      <li key={i}>{lim}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            <div className="mg-card">
              <h3 style={{ margin: '0 0 12px', fontSize: '1.05rem' }}>Controlled Encrypted Report Deletion</h3>
              {reports.length === 0 ? (
                <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: '0.88rem' }}>No active owned reports.</p>
              ) : (
                <div style={{ display: 'grid', gap: 10 }}>
                  {reports.map((r) => (
                    <div
                      key={r.id}
                      style={{
                        padding: '10px 14px',
                        borderRadius: 10,
                        background: 'var(--bg-subtle)',
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        flexWrap: 'wrap',
                        gap: 10,
                      }}
                    >
                      <div>
                        <strong>{r.original_filename}</strong>
                        <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                          {formatBytes(r.file_size)} • {formatDateTime(r.uploaded_at)}
                        </div>
                      </div>
                      <button type="button" className="mg-btn mg-btn-danger mg-btn-sm" onClick={() => void handleDeleteReport(r)}>
                        <Trash2 size={14} /> Purge Encrypted Copy
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </MotionPage>
  );
}
