import { FormEvent, useEffect, useState } from 'react';
import {
  Activity,
  ArrowUpRight,
  BotMessageSquare,
  CalendarClock,
  CalendarPlus,
  CheckCircle2,
  ExternalLink,
  FileText,
  FileUp,
  Plus,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api/client';
import { buildGoogleCalendarUrl } from '../utils/calendar';
import { useI18n } from '../i18n/translations';
import {
  LongitudinalHealthSummaryResponse,
  LongitudinalTrendsResponse,
  PageRoute,
  PatientProfile,
  PrivacyDashboardResponse,
  ReminderDTO,
  ReminderType,
  ReportSecureItem,
  UserPublic,
} from '../types/api';
import {
  AnimatedCounter,
  EmptyState,
  formatDateTime,
  MotionPage,
  TiltCard,
  VerificationBadge,
} from '../components/ui/DesignSystem';

export function DashboardPage({
  user,
  profile,
  onNavigate,
  onSelectReport,
}: {
  user: UserPublic;
  profile: PatientProfile | null;
  onNavigate: (r: PageRoute) => void;
  onSelectReport: (reportId: string, target: PageRoute) => void;
}) {
  const { t } = useI18n();
  const [loading, setLoading] = useState(true);
  const [reports, setReports] = useState<ReportSecureItem[]>([]);
  const [summary, setSummary] = useState<LongitudinalHealthSummaryResponse | null>(null);
  const [trends, setTrends] = useState<LongitudinalTrendsResponse | null>(null);
  const [privacyDash, setPrivacyDash] = useState<PrivacyDashboardResponse | null>(null);
  const [reminders, setReminders] = useState<ReminderDTO[]>([]);
  const [showAddReminder, setShowAddReminder] = useState(false);
  const [remTitle, setRemTitle] = useState('');
  const [remType, setRemType] = useState<ReminderType>('doctor_follow_up');
  const [remDate, setRemDate] = useState('');
  const [remNotes, setRemNotes] = useState('');
  const [remBusy, setRemBusy] = useState(false);
  const [remError, setRemError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = async () => {
    setLoading(true);
    setError(null);
    try {
      const [repRes, sumRes, trRes, privRes, remRes] = await Promise.all([
        api.listReports(),
        api.getHealthSummary(),
        api.getHealthTrends(),
        api.getPrivacyDashboard(),
        api.getReminders(),
      ]);
      setReports(repRes.reports);
      setSummary(sumRes);
      setTrends(trRes);
      setPrivacyDash(privRes);
      setReminders(remRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load dashboard data.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDashboard();
  }, []);

  const handleCreateReminder = async (e: FormEvent) => {
    e.preventDefault();
    setRemError(null);
    if (!remTitle.trim() || !remDate) {
      setRemError('Please add a title and date/time.');
      return;
    }
    setRemBusy(true);
    try {
      const created = await api.createReminder({
        title: remTitle.trim(),
        description: remNotes.trim() || null,
        reminder_type: remType,
        scheduled_at: new Date(remDate).toISOString(),
      });
      setReminders((prev) => [...prev, created]);
      setRemTitle('');
      setRemNotes('');
      setRemDate('');
      setShowAddReminder(false);
    } catch (err) {
      setRemError(err instanceof Error ? err.message : 'Could not save reminder.');
    } finally {
      setRemBusy(false);
    }
  };

  const handleCompleteReminder = async (id: string) => {
    try {
      const updated = await api.completeReminder(id);
      setReminders((prev) => prev.map((r) => (r.id === id ? updated : r)));
    } catch (err) {
      setRemError(err instanceof Error ? err.message : 'Could not complete reminder.');
    }
  };

  const handleDeleteReminder = async (id: string) => {
    try {
      await api.deleteReminder(id);
      setReminders((prev) => prev.filter((r) => r.id !== id));
    } catch (err) {
      setRemError(err instanceof Error ? err.message : 'Could not delete reminder.');
    }
  };

  const activeAlerts = (summary?.alerts || []).filter((a) => a.severity === 'attention' || a.severity === 'warning');
  const firstTrend = trends?.trends.find((t) => t.chart_points.length > 0) || null;
  const chartData =
    firstTrend?.chart_points.map((pt) => ({
      date: new Date(pt.timestamp || pt.date).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }),
      value: pt.value,
    })) || [];
  const scheduledReminders = reminders.filter((r) => r.status === 'scheduled');

  return (
    <MotionPage>
      <div style={{ display: 'grid', gap: 22 }}>
        {/* Midnight Teal Welcome Hero Banner */}
        <div
          className="mg-card-dark"
          style={{
            padding: '26px 28px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 20,
            flexWrap: 'wrap',
          }}
        >
          <div>
            <div style={{ fontSize: '0.78rem', color: '#A9C8BC', fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase' }}>
              Patient Dashboard • {profile?.preferred_language?.toUpperCase() || 'EN'}
            </div>
            <h1 className="font-display" style={{ margin: '6px 0 4px', fontSize: '1.75rem', color: '#F4F1E8' }}>
              {t('dash_welcome')}, {profile?.full_name || user.email}
            </h1>
            <p style={{ margin: 0, color: '#DCEFE8', fontSize: '0.92rem' }}>
              {t('dash_subtitle')}
            </p>
          </div>

          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="mg-btn"
              style={{ background: '#DCEFE8', color: '#102C35', fontWeight: 700 }}
              onClick={() => onNavigate('upload')}
            >
              <FileUp size={17} /> {t('upload_report')}
            </button>
            <button
              type="button"
              className="mg-btn"
              style={{
                background: 'rgba(220, 239, 232, 0.14)',
                color: '#F4F1E8',
                borderColor: 'rgba(169, 200, 188, 0.35)',
              }}
              onClick={() => onNavigate('assistant')}
            >
              <BotMessageSquare size={17} /> {t('dash_chat_btn')}
            </button>
          </div>
        </div>

        {error && (
          <div className="mg-card" style={{ padding: 14, borderColor: 'rgba(190, 18, 60, 0.3)', color: 'var(--rose-600)' }}>
            {error}
          </div>
        )}

        {/* Real Stat Cards (Patient-friendly, translated) */}
        <div className="mg-grid-4">
          <TiltCard surface="mint" style={{ padding: 20 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '0.82rem', fontWeight: 600, color: 'var(--text-secondary)' }}>{t('box_my_reports')}</span>
              <FileText size={18} color="#176B58" />
            </div>
            <div className="font-display" style={{ fontSize: '1.9rem', fontWeight: 800, color: '#102C35', marginTop: 8 }}>
              {loading ? '...' : <AnimatedCounter value={reports.length} />}
            </div>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: 4 }}>{t('box_my_reports_sub')}</div>
          </TiltCard>

          <TiltCard surface="ivory" style={{ padding: 20 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '0.82rem', fontWeight: 600, color: 'var(--text-secondary)' }}>{t('box_verified_reports')}</span>
              <ShieldCheck size={18} color="#176B58" />
            </div>
            <div className="font-display" style={{ fontSize: '1.9rem', fontWeight: 800, color: '#102C35', marginTop: 8 }}>
              {loading ? '...' : <AnimatedCounter value={privacyDash?.storage_summary.verified_reports_count ?? 0} />}
            </div>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: 4 }}>{t('box_verified_reports_sub')}</div>
          </TiltCard>

          <TiltCard surface="mint" style={{ padding: 20 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '0.82rem', fontWeight: 600, color: 'var(--text-secondary)' }}>{t('box_health_measurements')}</span>
              <Activity size={18} color="#176B58" />
            </div>
            <div className="font-display" style={{ fontSize: '1.9rem', fontWeight: 800, color: '#102C35', marginTop: 8 }}>
              {loading ? '...' : <AnimatedCounter value={summary?.parameters_tracked_count ?? 0} />}
            </div>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: 4 }}>
              {(summary?.parameters_tracked_count ?? 0) > 0
                ? `${activeAlerts.length} attention flag(s)`
                : t('box_health_measurements_sub_empty')}
            </div>
          </TiltCard>

          <TiltCard surface="ivory" style={{ padding: 20 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '0.82rem', fontWeight: 600, color: 'var(--text-secondary)' }}>{t('box_upcoming_followups')}</span>
              <CalendarClock size={18} color="#176B58" />
            </div>
            <div className="font-display" style={{ fontSize: '1.9rem', fontWeight: 800, color: '#102C35', marginTop: 8 }}>
              {loading ? '...' : <AnimatedCounter value={scheduledReminders.length} />}
            </div>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: 4 }}>{t('box_upcoming_followups_sub')}</div>
          </TiltCard>
        </div>

        {/* Main Workspace Split */}
        <div className="mg-grid-asym">
          {/* Recent Medical Reports */}
          <div className="mg-card" style={{ padding: 22 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <h2 className="font-display" style={{ margin: 0, fontSize: '1.14rem' }}>{t('recent_reports')}</h2>
              <button type="button" className="mg-btn mg-btn-ghost mg-btn-sm" onClick={() => onNavigate('reports')}>
                {t('view_all')} <ArrowUpRight size={15} />
              </button>
            </div>

            {reports.length === 0 ? (
              <EmptyState
                icon={<FileUp size={24} />}
                title={t('no_reports_yet')}
                description={t('no_reports_desc')}
                action={
                  <button type="button" className="mg-btn mg-btn-primary mg-btn-sm" onClick={() => onNavigate('upload')}>
                    {t('upload_first_report')}
                  </button>
                }
              />
            ) : (
              <div style={{ display: 'grid', gap: 10 }}>
                {reports.slice(0, 4).map((rep) => (
                  <div
                    key={rep.id}
                    style={{
                      padding: '13px 15px',
                      borderRadius: 14,
                      background: '#F4F1E8',
                      border: '1px solid rgba(23, 59, 55, 0.1)',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 12,
                      flexWrap: 'wrap',
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontWeight: 700, fontSize: '0.94rem', color: '#102C35' }}>
                        {rep.original_filename}
                      </div>
                      <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: 2 }}>
                        {formatDateTime(rep.uploaded_at)}
                      </div>
                    </div>

                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <VerificationBadge status={rep.verification_status} />
                      <button
                        type="button"
                        className="mg-btn mg-btn-secondary mg-btn-sm"
                        onClick={() => onSelectReport(rep.id, 'verification')}
                      >
                        {t('verify')}
                      </button>
                      <button
                        type="button"
                        className="mg-btn mg-btn-secondary mg-btn-sm"
                        onClick={() => onSelectReport(rep.id, 'explanation')}
                      >
                        {t('explain')}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Right Column: Health Trend Preview + Live Follow-Up Reminders */}
          <div style={{ display: 'grid', gap: 18 }}>
            {/* Trend Preview */}
            <div className="mg-card-mint" style={{ padding: 20 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                <div>
                  <h3 className="font-display" style={{ margin: 0, fontSize: '1.04rem', color: '#102C35' }}>
                    {firstTrend ? `${firstTrend.parameter} ${t('levels_over_time')}` : t('health_tracking_title')}
                  </h3>
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                    {firstTrend ? `${chartData.length} ${t('confirmed_readings')}` : t('confirm_to_plot')}
                  </div>
                </div>
                <button type="button" className="mg-btn mg-btn-secondary mg-btn-sm" onClick={() => onNavigate('tracking')}>
                  {t('trends')}
                </button>
              </div>

              {chartData.length >= 2 ? (
                <div style={{ height: 155 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={chartData}>
                      <defs>
                        <linearGradient id="mgV2Grad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#176B58" stopOpacity={0.38} />
                          <stop offset="95%" stopColor="#176B58" stopOpacity={0.02} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(23,59,55,0.1)" />
                      <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#2F5651' }} />
                      <YAxis tick={{ fontSize: 11, fill: '#2F5651' }} width={36} />
                      <Tooltip />
                      <Area type="monotone" dataKey="value" stroke="#176B58" strokeWidth={2.5} fill="url(#mgV2Grad)" />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div style={{ padding: '18px 12px', textAlign: 'center', color: 'var(--text-secondary)', fontSize: '0.84rem' }}>
                  {t('need_more_readings')}
                </div>
              )}
            </div>

            {/* Live Patient Reminders */}
            <div className="mg-card" style={{ padding: 20 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <CalendarClock size={18} color="#176B58" />
                  <h3 className="font-display" style={{ margin: 0, fontSize: '1.04rem' }}>{t('followup_reminders')}</h3>
                </div>
                <button
                  type="button"
                  className="mg-btn mg-btn-primary mg-btn-sm"
                  onClick={() => setShowAddReminder((v) => !v)}
                >
                  <Plus size={14} /> {t('add')}
                </button>
              </div>

              {remError && (
                <div style={{ fontSize: '0.82rem', color: 'var(--rose-600)', marginBottom: 10 }}>{remError}</div>
              )}

              {showAddReminder && (
                <form
                  onSubmit={(e) => void handleCreateReminder(e)}
                  style={{
                    padding: 12,
                    borderRadius: 12,
                    background: '#DCEFE8',
                    marginBottom: 12,
                    display: 'grid',
                    gap: 8,
                  }}
                >
                  <input
                    className="mg-input"
                    placeholder="e.g., Doctor follow-up for CBC review"
                    value={remTitle}
                    onChange={(e) => setRemTitle(e.target.value)}
                    required
                  />
                  <div className="mg-grid-2" style={{ gap: 8 }}>
                    <select
                      className="mg-select"
                      value={remType}
                      onChange={(e) => setRemType(e.target.value as ReminderType)}
                    >
                      <option value="doctor_follow_up">Doctor Follow-Up</option>
                      <option value="appointment">Clinic Appointment</option>
                      <option value="lab_recheck">Lab Recheck</option>
                      <option value="general_wellness">Wellness Check</option>
                    </select>
                    <input
                      type="datetime-local"
                      className="mg-input"
                      value={remDate}
                      onChange={(e) => setRemDate(e.target.value)}
                      required
                    />
                  </div>
                  <input
                    className="mg-input"
                    placeholder="Optional visit note (non-prescription)"
                    value={remNotes}
                    onChange={(e) => setRemNotes(e.target.value)}
                  />
                  <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                    <button type="button" className="mg-btn mg-btn-ghost mg-btn-sm" onClick={() => setShowAddReminder(false)}>
                      Cancel
                    </button>
                    <button type="submit" disabled={remBusy} className="mg-btn mg-btn-primary mg-btn-sm">
                      Save Reminder
                    </button>
                  </div>
                </form>
              )}

              {reminders.length === 0 ? (
                <div style={{ fontSize: '0.84rem', color: 'var(--text-muted)', padding: '8px 0' }}>
                  No upcoming reminders yet. Add a doctor visit or lab recheck reminder above.
                </div>
              ) : (
                <div style={{ display: 'grid', gap: 8 }}>
                  {reminders.slice(0, 5).map((rem) => (
                    <div
                      key={rem.id}
                      style={{
                        padding: '10px 12px',
                        borderRadius: 12,
                        background: rem.status === 'completed' ? 'rgba(169, 200, 188, 0.22)' : '#F4F1E8',
                        border: '1px solid rgba(23, 59, 55, 0.1)',
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: 10,
                      }}
                    >
                      <div style={{ minWidth: 0 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                          <span
                            style={{
                              fontWeight: 600,
                              fontSize: '0.88rem',
                              textDecoration: rem.status === 'completed' ? 'line-through' : 'none',
                              color: '#102C35',
                            }}
                          >
                            {rem.title}
                          </span>
                          {rem.source_type === 'ai_generated' && (
                            <span className="mg-badge mg-badge-teal" style={{ fontSize: '0.68rem', padding: '2px 7px' }}>
                              AI-generated
                            </span>
                          )}
                          {(rem.needs_confirmation || rem.display_status === 'Needs Confirmation') && (
                            <span className="mg-badge mg-badge-amber" style={{ fontSize: '0.68rem', padding: '2px 7px' }}>
                              Needs Confirmation
                            </span>
                          )}
                          {rem.display_status === 'Due' && (
                            <span className="mg-badge mg-badge-rose" style={{ fontSize: '0.68rem', padding: '2px 7px' }}>
                              Due
                            </span>
                          )}
                        </div>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                          {rem.reminder_type.replace(/_/g, ' ')} •{' '}
                          {rem.needs_confirmation ? 'Date needs confirmation' : formatDateTime(rem.scheduled_at)}
                        </div>
                      </div>

                      <div style={{ display: 'flex', gap: 6, flexShrink: 0, flexWrap: 'wrap' }}>
                        {rem.status !== 'cancelled' && !rem.needs_confirmation && (
                          <>
                            <button
                              type="button"
                              title="Download .ics for Apple/Phone Calendar"
                              aria-label={`Add ${rem.title} to calendar`}
                              className="mg-btn mg-btn-secondary mg-btn-sm"
                              onClick={() => void api.downloadReminderIcs(rem.id)}
                            >
                              <CalendarPlus size={14} />
                            </button>
                            <a
                              href={buildGoogleCalendarUrl(rem)}
                              target="_blank"
                              rel="noopener noreferrer"
                              title="Add to Google Calendar"
                              aria-label={`Open ${rem.title} in Google Calendar`}
                              className="mg-btn mg-btn-secondary mg-btn-sm"
                            >
                              <ExternalLink size={13} />
                            </a>
                          </>
                        )}
                        {rem.status === 'scheduled' && (
                          <button
                            type="button"
                            title="Mark completed"
                            aria-label={`Complete ${rem.title}`}
                            className="mg-btn mg-btn-secondary mg-btn-sm"
                            onClick={() => void handleCompleteReminder(rem.id)}
                          >
                            <CheckCircle2 size={14} />
                          </button>
                        )}
                        <button
                          type="button"
                          title="Delete reminder"
                          aria-label={`Delete ${rem.title}`}
                          className="mg-btn mg-btn-danger mg-btn-sm"
                          onClick={() => void handleDeleteReminder(rem.id)}
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Quick Medi Card */}
            <div
              className="mg-card-dark"
              style={{
                padding: 18,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 12,
                cursor: 'pointer',
              }}
              onClick={() => onNavigate('assistant')}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                <div
                  style={{
                    width: 40,
                    height: 40,
                    borderRadius: 12,
                    background: 'rgba(220, 239, 232, 0.16)',
                    display: 'grid',
                    placeItems: 'center',
                  }}
                >
                  <Sparkles size={19} color="#DCEFE8" />
                </div>
                <div>
                  <div className="font-display" style={{ fontWeight: 700, fontSize: '0.98rem' }}>
                    Medi – Your Health Assistant
                  </div>
                  <div style={{ fontSize: '0.78rem', color: '#A9C8BC' }}>
                    Calm symptom & medicine guidance in EN / KN / HI
                  </div>
                </div>
              </div>
              <ArrowUpRight size={18} color="#DCEFE8" />
            </div>
          </div>
        </div>
      </div>
    </MotionPage>
  );
}
