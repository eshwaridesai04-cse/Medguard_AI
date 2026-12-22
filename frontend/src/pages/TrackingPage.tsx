import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Calendar,
  CheckCircle2,
  HelpCircle,
  Info,
  RefreshCw,
  ShieldAlert,
  Stethoscope,
} from 'lucide-react';
import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api/client';
import {
  LongitudinalHealthHistoryResponse,
  LongitudinalHealthSummaryResponse,
  LongitudinalPointDTO,
  LongitudinalTrendsResponse,
  PageRoute,
  ParameterLongitudinalSeriesDTO,
} from '../types/api';
import { MotionPage } from '../components/ui/DesignSystem';
import { useI18n } from '../i18n/translations';

interface ConditionOption {
  condition_key: string;
  condition_label: string;
}

type TimelineStatus = 'improving' | 'stable' | 'worsening' | 'review' | 'insufficient';

interface ConditionTimelineEvent {
  timestamp: number;
  date: string;
  dateSource: string;
  condition: string;
  parameter: string;
  value: number;
  unit: string | null;
  referenceRange: string | null;
  status: TimelineStatus;
  explanation: string;
  report: string;
  seriesKey: string;
  lane: number;
  [key: string]: string | number | null;
}

const isPlottableMeasurement = (
  point: LongitudinalPointDTO,
): point is LongitudinalPointDTO & { value: number } =>
  point.value !== null && Number.isFinite(point.value);

const allSeriesPoints = (series: ParameterLongitudinalSeriesDTO): (LongitudinalPointDTO & { value: number })[] => {
  const combined = [...series.data_points, ...(series.excluded_unconfirmed_points || [])].filter(isPlottableMeasurement);
  return combined.sort((a, b) => new Date(a.measured_at).getTime() - new Date(b.measured_at).getTime());
};

export function TrackingPage({ onNavigate }: { onNavigate: (r: PageRoute) => void }) {
  const { t, language } = useI18n();
  const tr = (en: string, kn: string, hi: string) =>
    language === 'kn' ? kn : language === 'hi' ? hi : en;

  const [loading, setLoading] = useState(true);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [selectedConditionKey, setSelectedConditionKey] = useState('');
  const [conditionOptions, setConditionOptions] = useState<ConditionOption[]>([]);
  const [history, setHistory] = useState<LongitudinalHealthHistoryResponse | null>(null);
  const [summaryData, setSummaryData] = useState<LongitudinalHealthSummaryResponse | null>(null);
  const [trends, setTrends] = useState<LongitudinalTrendsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const timelineStatuses: { key: TimelineStatus; label: string; color: string }[] = [
    { key: 'improving', label: tr('Improving', 'ಸುಧಾರಿಸುತ್ತಿದೆ', 'सुधार हो रहा है'), color: '#10B981' },
    { key: 'stable', label: tr('Stable', 'ಸ್ಥಿರ', 'स्थिर'), color: '#38BDF8' },
    { key: 'worsening', label: tr('Needs Review', 'ಪರಿಶೀಲನೆ ಅಗತ್ಯ', 'समीक्षा आवश्यक'), color: '#F43F5E' },
    { key: 'review', label: tr('Needs Attention', 'ಗಮನ ಅಗತ್ಯ', 'ध्यान आवश्यक'), color: '#F59E0B' },
    { key: 'insufficient', label: tr('Insufficient Data', 'ಸಾಕಷ್ಟು ಮಾಹಿತಿ ಇಲ್ಲ', 'पर्याप्त डेटा नहीं'), color: '#94A3B8' },
  ];

  const fetchAll = () => {
    setLoading(true);
    setError(null);
    const validDate = (d: string) => (/^(19|20)\d{2}-\d{2}-\d{2}$/.test(d) ? d : undefined);
    const params = {
      start_date: validDate(startDate),
      end_date: validDate(endDate),
      condition_key: selectedConditionKey || undefined,
    };
    Promise.all([
      api.getHealthHistory(params),
      api.getHealthSummary(params),
      api.getHealthTrends(params),
    ])
      .then(([histRes, sumRes, trRes]) => {
        setHistory(histRes);
        setSummaryData(sumRes);
        setTrends(trRes);

        if (!selectedConditionKey) {
          const map = new Map<string, string>();
          for (const rt of histRes.report_timeline || []) {
            if (rt.condition_key && rt.condition_label && !map.has(rt.condition_key)) {
              map.set(rt.condition_key, rt.condition_label);
            }
          }
          for (const p of histRes.parameters) {
            for (const pt of [...p.data_points, ...(p.excluded_unconfirmed_points || [])]) {
              if (
                isPlottableMeasurement(pt) &&
                pt.condition_key &&
                pt.condition_label &&
                !map.has(pt.condition_key)
              ) {
                map.set(pt.condition_key, pt.condition_label);
              }
            }
          }
          setConditionOptions(
            Array.from(map.entries()).map(([condition_key, condition_label]) => ({
              condition_key,
              condition_label,
            })),
          );
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : tr('Unable to load health tracking data.', 'ಆರೋಗ್ಯ ಟ್ರ್ಯಾಕಿಂಗ್ ಡೇಟಾವನ್ನು ಲೋಡ್ ಮಾಡಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ.', 'हेल्थ ट्रैकिंग डेटा लोड नहीं हो सका।')))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    fetchAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startDate, endDate, selectedConditionKey]);

  const formatShortDate = (iso: string | null) => (iso ? iso.slice(0, 10) : '—');

  const getBadgeMeta = (series: ParameterLongitudinalSeriesDTO) => {
    const assess = series.clinical_change_assessment || 'insufficient_data';
    const isUrgent = series.consultation_recommended && series.consultation_urgency === 'urgent';
    const isOutside = series.is_latest_outside_reference_range === true;

    if (isUrgent || assess === 'unfavorable') {
      return {
        label: tr('CONSULT A DOCTOR', 'ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ', 'डॉक्टर से परामर्श लें'),
        bg: 'rgba(244, 63, 94, 0.16)',
        border: 'rgba(244, 63, 94, 0.45)',
        color: '#FDA4AF',
        icon: <ShieldAlert size={13} />,
      };
    }
    if (assess === 'favorable' && !isOutside) {
      return {
        label: series.comparable_readings_count >= 2 ? tr('IMPROVING', 'ಸುಧಾರಿಸುತ್ತಿದೆ', 'सुधार हो रहा है') : tr('MAINTAIN', 'ನಿರ್ವಹಿಸಿ', 'बनाए रखें'),
        bg: 'rgba(16, 185, 129, 0.16)',
        border: 'rgba(16, 185, 129, 0.45)',
        color: '#6EE7B7',
        icon: <CheckCircle2 size={13} />,
      };
    }
    if (isOutside) {
      return {
        label: tr('NEEDS ATTENTION', 'ಗಮನ ಅಗತ್ಯ', 'ध्यान आवश्यक'),
        bg: 'rgba(245, 158, 11, 0.16)',
        border: 'rgba(245, 158, 11, 0.45)',
        color: '#FCD34D',
        icon: <AlertTriangle size={13} />,
      };
    }
    if (assess === 'clinically_uncertain') {
      return {
        label: tr('STABLE', 'ಸ್ಥಿರ', 'स्थिर'),
        bg: 'rgba(56, 189, 248, 0.16)',
        border: 'rgba(56, 189, 248, 0.45)',
        color: '#7DD3FC',
        icon: <Info size={13} />,
      };
    }
    if (series.latest_reference_status === 'within_reference_range') {
      return {
        label: tr('MAINTAIN', 'ನಿರ್ವಹಿಸಿ', 'बनाए रखें'),
        bg: 'rgba(16, 185, 129, 0.16)',
        border: 'rgba(16, 185, 129, 0.45)',
        color: '#6EE7B7',
        icon: <CheckCircle2 size={13} />,
      };
    }
    return {
      label: tr('INSUFFICIENT DATA', 'ಸಾಕಷ್ಟು ಮಾಹಿತಿ ಇಲ್ಲ', 'पर्याप्त डेटा नहीं'),
      bg: 'rgba(148, 163, 184, 0.16)',
      border: 'rgba(148, 163, 184, 0.4)',
      color: '#CBD5E1',
      icon: <HelpCircle size={13} />,
    };
  };

  const buildGuidanceText = (series: ParameterLongitudinalSeriesDTO): string => {
    const parts: string[] = [];
    if (series.comparable_readings_count < 2) {
      parts.push(tr('Only 1 confirmed reading is recorded; upload another report on a different date to compare.', 'ಕೇವಲ 1 ದೃಢೀಕೃತ ಮೌಲ್ಯ ದಾಖಲಾಗಿದೆ; ಹೋಲಿಕೆಗಾಗಿ ಬೇರೆ ದಿನಾಂಕದ ವರದಿಯನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.', 'केवल 1 पुष्ट मान दर्ज है; तुलना के लिए किसी अन्य तारीख की रिपोर्ट अपलोड करें।'));
    } else if (series.change_insight_text) {
      parts.push(series.change_insight_text);
    } else {
      parts.push(series.trend_note);
    }
    if (series.consultation_recommended) {
      parts.push(
        series.consultation_urgency === 'urgent'
          ? tr('Prompt medical review recommended.', 'ತಕ್ಷಣ ವೈದ್ಯಕೀಯ ಪರಿಶೀಲನೆಗೆ ಶಿಫಾರಸು ಮಾಡಲಾಗಿದೆ.', 'शीघ्र चिकित्सीय समीक्षा की सलाह दी जाती है।')
          : tr('Discuss with your doctor and continue monitoring as advised.', 'ನಿಮ್ಮ ವೈದ್ಯರೊಂದಿಗೆ ಚರ್ಚಿಸಿ ಮತ್ತು ಸಲಹೆಯಂತೆ ತಪಾಸಣೆ ಮುಂದುವರಿಸಿ.', 'अपने डॉक्टर से चर्चा करें और सलाह के अनुसार निगरानी जारी रखें।'),
      );
    }
    return parts.join(' ');
  };

  const eligibleParameters = useMemo(
    () => history?.parameters.filter((series) => allSeriesPoints(series).length > 0) || [],
    [history],
  );

  const conditionTimeline = useMemo(() => {
    if (!history) return [];
    const groups = new Map<string, { parameter: string; condition: string; points: LongitudinalPointDTO[] }>();
    for (const series of history.parameters) {
      for (const point of allSeriesPoints(series)) {
        if (
          !point.condition_key ||
          !point.condition_label ||
          (selectedConditionKey && point.condition_key !== selectedConditionKey)
        ) {
          continue;
        }
        const key = `${point.condition_key}\u0000${series.parameter}`;
        const group = groups.get(key) || {
          parameter: series.parameter,
          condition: point.condition_label,
          points: [],
        };
        group.points.push(point);
        groups.set(key, group);
      }
    }

    const events: ConditionTimelineEvent[] = [];
    let seriesIndex = 0;
    for (const group of groups.values()) {
      const points = group.points.sort(
        (a, b) => new Date(a.measured_at).getTime() - new Date(b.measured_at).getTime(),
      );
      const seriesKey = `measurement-${seriesIndex++}`;
      points.forEach((point, index) => {
        const value = point.value;
        if (value === null || !Number.isFinite(value)) return;
        const previous = points[index - 1];
        const currentDate = new Date(point.measured_at);
        const previousDate = previous ? new Date(previous.measured_at) : null;
        const daysBetween = previousDate
          ? Math.floor((currentDate.getTime() - previousDate.getTime()) / 86_400_000)
          : 0;
        let status: TimelineStatus = 'insufficient';
        let explanation = tr('Reference range or prior history unavailable.', 'ಉಲ್ಲೇಖ ಮಿತಿ ಅಥವಾ ಹಿಂದಿನ ಇತಿಹಾಸ ಲಭ್ಯವಿಲ್ಲ.', 'संदर्भ सीमा या पिछला इतिहास उपलब्ध नहीं है।');

        if (point.is_outside_reference_range === true) {
          status = 'review';
          explanation = tr('Confirmed value is outside the printed reference range; discuss with your doctor.', 'ದೃಢೀಕೃತ ಮೌಲ್ಯವು ಮುದ್ರಿತ ಮಿತಿಯ ಹೊರಗಿದೆ; ವೈದ್ಯರೊಂದಿಗೆ ಚರ್ಚಿಸಿ.', 'पुष्ट मान छपी संदर्भ सीमा से बाहर है; डॉक्टर से चर्चा करें।');
          if (previous?.is_outside_reference_range === false && daysBetween >= 2) {
            status = 'worsening';
            explanation = tr('Moved from within to outside the printed reference range; medical review recommended.', 'ಮಿತಿಯೊಳಗಿನಿಂದ ಹೊರಗೆ ಬದಲಾಗಿದೆ; ವೈದ್ಯಕೀಯ ಪರಿಶೀಲನೆ ಅಗತ್ಯ.', 'सामान्य सीमा के भीतर से बाहर चला गया; डॉक्टर से जांच कराएं।');
          }
        } else if (point.is_outside_reference_range === false) {
          if (previous?.is_outside_reference_range === true && daysBetween >= 2) {
            status = 'improving';
            explanation = tr('Moved from outside to within the printed reference range.', 'ಮಿತಿಯ ಹೊರಗಿನಿಂದ ಮಿತಿಯೊಳಗೆ ಬಂದಿದೆ.', 'सीमा से बाहर से सामान्य सीमा के भीतर आ गया।');
          } else if (previous?.is_outside_reference_range === false && daysBetween >= 2) {
            status = 'stable';
            explanation = tr('Consistently within the printed reference range.', 'ಮುದ್ರಿತ ಮಿತಿಯೊಳಗೆ ಸ್ಥಿರವಾಗಿದೆ.', 'छपी संदर्भ सीमा के भीतर स्थिर है।');
          } else {
            explanation = tr('Within the printed reference range.', 'ಮುದ್ರಿತ ಮಿತಿಯೊಳಗಿದೆ.', 'छपी संदर्भ सीमा के भीतर है।');
          }
        }

        const statusIndex = timelineStatuses.findIndex((item) => item.key === status);
        events.push({
          timestamp: currentDate.getTime(),
          date: point.date_label,
          dateSource: point.date_source,
          condition: group.condition,
          parameter: group.parameter,
          value,
          unit: point.unit,
          referenceRange: point.reference_range_text,
          status,
          explanation,
          report: point.report_filename,
          seriesKey,
          lane: statusIndex,
          [seriesKey]: statusIndex,
        });
      });
    }
    return events.sort((a, b) => a.timestamp - b.timestamp);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [history, selectedConditionKey, language]);

  // Group visits chronologically for visit-wise summary strip
  const visitSummaries = useMemo(() => {
    const byDate = new Map<string, { date: string; report: string; condition: string; items: ConditionTimelineEvent[] }>();
    for (const ev of conditionTimeline) {
      const existing = byDate.get(ev.date) || {
        date: ev.date,
        report: ev.report,
        condition: ev.condition,
        items: [],
      };
      existing.items.push(ev);
      byDate.set(ev.date, existing);
    }
    return Array.from(byDate.values()).sort((a, b) => a.date.localeCompare(b.date));
  }, [conditionTimeline]);

  const conditionTimelineSeries = useMemo(
    () =>
      Array.from(
        new Map(
          conditionTimeline.map((event) => [
            event.seriesKey,
            { key: event.seriesKey, condition: event.condition, parameter: event.parameter },
          ]),
        ).values(),
      ),
    [conditionTimeline],
  );

  const selectedConditionLabel =
    conditionOptions.find((c) => c.condition_key === selectedConditionKey)?.condition_label ||
    (conditionOptions.length === 1 ? conditionOptions[0].condition_label : tr('All Documented Conditions', 'ಎಲ್ಲಾ ದಾಖಲಾದ ಸ್ಥಿತಿಗಳು', 'सभी दर्ज स्थितियां'));

  return (
    <MotionPage>
      <div
        style={{
          display: 'grid',
          gap: 20,
          background: 'linear-gradient(180deg, #071324 0%, #0B192C 50%, #0D2238 100%)',
          padding: 22,
          borderRadius: 22,
          color: '#E2E8F0',
          border: '1px solid rgba(45, 212, 191, 0.18)',
        }}
      >
        {/* TOP CONTROL BAR */}
        <div
          style={{
            background: 'linear-gradient(135deg, rgba(15, 34, 58, 0.96) 0%, rgba(18, 62, 68, 0.92) 100%)',
            border: '1px solid rgba(45, 212, 191, 0.25)',
            borderRadius: 18,
            padding: '20px 22px',
            display: 'grid',
            gap: 14,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 14 }}>
            <div>
              <h1 className="font-display" style={{ margin: 0, fontSize: '1.5rem', color: '#F8FAFC' }}>
                {t('track_title')}
              </h1>
              <p style={{ margin: '4px 0 0', fontSize: '0.88rem', color: '#99F6E4' }}>
                {t('track_subtitle')}
              </p>
            </div>

            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, background: 'rgba(15, 23, 42, 0.55)', padding: '6px 10px', borderRadius: 10, border: '1px solid rgba(148,163,184,0.25)' }}>
                <Calendar size={14} color="#5EEAD4" />
                <input
                  aria-label={t('track_start_date')}
                  type="date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  style={{ background: 'transparent', border: 'none', color: '#F8FAFC', fontSize: '0.82rem' }}
                />
                <span style={{ color: '#94A3B8' }}>→</span>
                <input
                  aria-label={t('track_end_date')}
                  type="date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  style={{ background: 'transparent', border: 'none', color: '#F8FAFC', fontSize: '0.82rem' }}
                />
              </div>

              {(startDate || endDate || selectedConditionKey) && (
                <button
                  type="button"
                  className="mg-btn mg-btn-sm"
                  style={{ background: 'rgba(148,163,184,0.2)', color: '#F8FAFC', border: '1px solid rgba(148,163,184,0.35)' }}
                  onClick={() => {
                    setStartDate('');
                    setEndDate('');
                    setSelectedConditionKey('');
                  }}
                >
                  {t('track_clear_dates')}
                </button>
              )}

              <button
                type="button"
                className="mg-btn mg-btn-sm"
                style={{ background: '#14B8A6', color: '#042F2E', fontWeight: 700 }}
                onClick={fetchAll}
              >
                <RefreshCw size={14} /> {tr('Refresh', 'ರಿಫ್ರೆಶ್', 'रिफ्रेश')}
              </button>
            </div>
          </div>

          {/* Dynamic Condition / Disease Selector Pills */}
          {conditionOptions.length > 0 && (
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <span style={{ fontSize: '0.8rem', color: '#94A3B8', fontWeight: 600 }}>
                {tr('Condition:', 'ಸ್ಥಿತಿ:', 'स्थिति:')}
              </span>
              <button
                type="button"
                onClick={() => setSelectedConditionKey('')}
                className="mg-btn mg-btn-sm"
                style={{
                  background: !selectedConditionKey ? '#14B8A6' : 'rgba(15, 23, 42, 0.55)',
                  color: !selectedConditionKey ? '#042F2E' : '#CBD5E1',
                  border: '1px solid rgba(45, 212, 191, 0.3)',
                  fontWeight: 700,
                }}
              >
                {tr('All Conditions', 'ಎಲ್ಲಾ ಸ್ಥಿತಿಗಳು', 'सभी स्थितियां')}
              </button>
              {conditionOptions.map((c) => {
                const active = selectedConditionKey === c.condition_key;
                return (
                  <button
                    key={c.condition_key}
                    type="button"
                    onClick={() => setSelectedConditionKey(c.condition_key)}
                    className="mg-btn mg-btn-sm"
                    style={{
                      background: active ? '#14B8A6' : 'rgba(15, 23, 42, 0.55)',
                      color: active ? '#042F2E' : '#CBD5E1',
                      border: '1px solid rgba(45, 212, 191, 0.3)',
                      fontWeight: 700,
                    }}
                  >
                    {c.condition_label}
                  </button>
                );
              })}
            </div>
          )}

          {/* Quick Status Summary Banner */}
          {history && (
            <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: '0.84rem', color: '#CBD5E1', paddingTop: 6, borderTop: '1px solid rgba(148,163,184,0.18)' }}>
              <span>
                <strong style={{ color: '#5EEAD4' }}>{selectedConditionLabel}</strong>
              </span>
              <span>• {summaryData?.total_reports_considered ?? history.total_reports_considered} {tr('report(s) scanned', 'ವರದಿ(ಗಳು)', 'रिपोर्ट')}</span>
              <span>• {eligibleParameters.length} {tr('tracked parameter(s)', 'ಟ್ರ್ಯಾಕ್ ಮಾಡಿದ ಪರೀಕ್ಷೆಗಳು', 'ट्रैक किए गए पैरामीटर')}</span>
              {history.excluded_unconfirmed_count > 0 && (
                <span style={{ color: '#FCD34D' }}>
                  • {history.excluded_unconfirmed_count} {tr('measurement(s) awaiting confirmation', 'ದೃಢೀಕರಣಕ್ಕೆ ಬಾಕಿ ಇರುವ ಮೌಲ್ಯಗಳು', 'पुष्टि की प्रतीक्षा में मान')}
                </span>
              )}
            </div>
          )}
        </div>

        {error && (
          <div role="alert" style={{ padding: '12px 16px', borderRadius: 12, background: 'rgba(244,63,94,0.15)', border: '1px solid rgba(244,63,94,0.4)', color: '#FDA4AF' }}>
            {error}
          </div>
        )}

        {loading ? (
          <div className="mg-skeleton" style={{ height: 320, background: 'rgba(15, 34, 58, 0.7)' }} />
        ) : !history || (eligibleParameters.length === 0 && (history.report_timeline?.length || 0) === 0 && history.total_reports_considered === 0 && history.excluded_unconfirmed_count === 0) ? (
          <div
            style={{
              background: '#0F223A',
              border: '1px solid rgba(45, 212, 191, 0.22)',
              borderRadius: 18,
              padding: 32,
              textAlign: 'center',
              display: 'grid',
              gap: 12,
              justifyItems: 'center',
            }}
          >
            <Activity size={30} color="#2DD4BF" />
            <h2 style={{ margin: 0, color: '#F8FAFC', fontSize: '1.15rem' }}>{t('track_empty_title')}</h2>
            <p style={{ margin: 0, color: '#94A3B8', maxWidth: 540, fontSize: '0.9rem' }}>
              {tr(
                'Upload a medical report and confirm its extracted measurements to automatically view your visit-by-visit health progress.',
                'ನಿಮ್ಮ ಭೇಟಿ-ವಾರು ಆರೋಗ್ಯ ಪ್ರಗತಿಯನ್ನು ಸ್ವಯಂಚಾಲಿತವಾಗಿ ನೋಡಲು ವೈದ್ಯಕೀಯ ವರದಿಯನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಮತ್ತು ಮೌಲ್ಯಗಳನ್ನು ದೃಢೀಕರಿಸಿ.',
                'अपनी विज़िट-वार स्वास्थ्य प्रगति देखने के लिए मेडिकल रिपोर्ट अपलोड करें और निकाले गए मानों की पुष्टि करें।',
              )}
            </p>
            <button
              type="button"
              className="mg-btn"
              style={{ background: '#14B8A6', color: '#042F2E', fontWeight: 700, marginTop: 6 }}
              onClick={() => onNavigate('upload')}
            >
              {tr('Upload Medical Report', 'ವೈದ್ಯಕೀಯ ವರದಿ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ', 'मेडिकल रिपोर्ट अपलोड करें')}
            </button>
          </div>
        ) : (
          <>
            {history.excluded_unconfirmed_count > 0 && (
              <div
                style={{
                  background: 'rgba(245, 158, 11, 0.12)',
                  border: '1px solid rgba(245, 158, 11, 0.4)',
                  borderRadius: 16,
                  padding: '14px 18px',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: 12,
                }}
              >
                <div>
                  <strong style={{ color: '#FCD34D', fontSize: '0.95rem', display: 'block' }}>
                    {tr('Measurements Awaiting Confirmation', 'ಮೌಲ್ಯಗಳು ದೃಢೀಕರಣಕ್ಕೆ ಬಾಕಿ ಇವೆ', 'मान पुष्टि की प्रतीक्षा में हैं')}
                  </strong>
                  <span style={{ color: '#E2E8F0', fontSize: '0.84rem' }}>
                    {tr(
                      'Some extracted measurements are available for tracking but have not yet been confirmed. Provisional values are shown below with a Pending Confirmation badge.',
                      'ಕೆಲವು ತೆಗೆದ ಮೌಲ್ಯಗಳು ಟ್ರ್ಯಾಕಿಂಗ್‌ಗೆ ಲಭ್ಯವಿವೆ ಆದರೆ ಇನ್ನೂ ದೃಢೀಕರಿಸಲ್ಪಟ್ಟಿಲ್ಲ. ತಾತ್ಕಾಲಿಕ ಮೌಲ್ಯಗಳನ್ನು ಕೆಳಗೆ ತೋರಿಸಲಾಗಿದೆ.',
                      'कुछ निकाले गए मान ट्रैकिंग के लिए उपलब्ध हैं लेकिन अभी तक पुष्ट नहीं हुए हैं। अस्थायी मान नीचे दिखाए गए हैं।',
                    )}
                  </span>
                </div>
                <button
                  type="button"
                  className="mg-btn mg-btn-sm"
                  style={{ background: '#F59E0B', color: '#1E1B18', fontWeight: 700 }}
                  onClick={() => onNavigate('reports')}
                >
                  {tr('Confirm Extracted Measurements', 'ಮೌಲ್ಯಗಳನ್ನು ದೃಢೀಕರಿಸಿ', 'निकाले गए मानों की पुष्टि करें')}
                </button>
              </div>
            )}
            {/* SECTION 1: REPORT COMPARISON — MONTH-WISE DISEASE PROGRESS (GRAPH 1) */}
            <div
              style={{
                background: '#0F223A',
                border: '1px solid rgba(45, 212, 191, 0.22)',
                borderRadius: 18,
                padding: 22,
                display: 'grid',
                gap: 16,
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
                <div>
                  <h2 style={{ margin: 0, fontSize: '1.2rem', color: '#F8FAFC' }}>
                    {tr('Overall Health Progress', 'ಒಟ್ಟು ಆರೋಗ್ಯ ಪ್ರಗತಿ', 'समग्र स्वास्थ्य प्रगति')} — {selectedConditionLabel}
                  </h2>
                  <p style={{ margin: '4px 0 0', fontSize: '0.83rem', color: '#94A3B8' }}>
                    {tr(
                      'Chronological report comparison across hospital visits. Only comparable measurements of the same parameter are connected.',
                      'ಆಸ್ಪತ್ರೆ ಭೇಟಿಗಳ ಕ್ರಮಾನುಗತ ವರದಿ ಹೋಲಿಕೆ. ಒಂದೇ ಪರೀಕ್ಷೆಯ ಹೋಲಿಸಬಹುದಾದ ಮೌಲ್ಯಗಳನ್ನು ಮಾತ್ರ ಜೋಡಿಸಲಾಗಿದೆ.',
                      'अस्पताल विज़िट के अनुसार क्रमिक रिपोर्ट तुलना। केवल एक ही पैरामीटर के तुलनीय मान जोड़े गए हैं।',
                    )}
                  </p>
                </div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  {timelineStatuses.map((st) => (
                    <span
                      key={st.key}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 6,
                        fontSize: '0.75rem',
                        color: '#CBD5E1',
                        background: 'rgba(15, 23, 42, 0.6)',
                        padding: '4px 10px',
                        borderRadius: 999,
                        border: `1px solid ${st.color}55`,
                      }}
                    >
                      <span style={{ width: 8, height: 8, borderRadius: '50%', background: st.color }} />
                      {st.label}
                    </span>
                  ))}
                </div>
              </div>

              {conditionTimeline.length > 0 ? (
                <>
                  <div style={{ height: 260, width: '100%', minWidth: 0 }}>
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={conditionTimeline} margin={{ top: 12, right: 20, left: 10, bottom: 8 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(148, 163, 184, 0.16)" />
                        <XAxis
                          dataKey="timestamp"
                          type="number"
                          scale="time"
                          domain={['dataMin', 'dataMax']}
                          tickFormatter={(v) => new Date(Number(v)).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}
                          tick={{ fontSize: 11, fill: '#94A3B8' }}
                          stroke="#334155"
                        />
                        <YAxis
                          type="number"
                          domain={[0, 4]}
                          ticks={[0, 1, 2, 3, 4]}
                          tickFormatter={(v) => timelineStatuses[Number(v)]?.label || ''}
                          tick={{ fontSize: 11, fill: '#94A3B8' }}
                          width={120}
                          stroke="#334155"
                        />
                        <Tooltip
                          cursor={{ stroke: '#2DD4BF', strokeDasharray: '4 4' }}
                          content={(props) => {
                            const ev = props.payload?.[0]?.payload as ConditionTimelineEvent | undefined;
                            if (!props.active || !ev) return null;
                            return (
                              <div style={{ padding: 12, borderRadius: 12, background: '#0B192C', border: '1px solid #2DD4BF', color: '#F8FAFC', fontSize: '0.82rem', maxWidth: 280 }}>
                                <strong style={{ color: '#5EEAD4' }}>{ev.condition} — {ev.parameter}</strong>
                                <div>{ev.date}: <strong>{ev.value} {ev.unit || ''}</strong></div>
                                <div>{tr('Range', 'ಮಿತಿ', 'सीमा')}: {ev.referenceRange || '—'}</div>
                                <div style={{ marginTop: 4, color: '#CBD5E1' }}>{ev.explanation}</div>
                              </div>
                            );
                          }}
                        />
                        {conditionTimelineSeries.map((s) => (
                          <Line
                            key={s.key}
                            type="monotone"
                            dataKey={s.key}
                            name={`${s.condition} (${s.parameter})`}
                            stroke="#2DD4BF"
                            strokeWidth={2}
                            connectNulls
                            isAnimationActive
                            dot={(props) => {
                              const ev = props.payload as ConditionTimelineEvent;
                              const color = timelineStatuses.find((st) => st.key === ev.status)?.color || '#94A3B8';
                              return <circle key={`${s.key}-${props.cx}-${props.cy}`} cx={props.cx} cy={props.cy} r={6} fill={color} stroke="#0B192C" strokeWidth={2} />;
                            }}
                          />
                        ))}
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>

                  {/* Visit-by-visit chronological cards */}
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
                    {visitSummaries.map((v, idx) => (
                      <div key={v.date} style={{ padding: 12, borderRadius: 12, background: 'rgba(15, 23, 42, 0.6)', border: '1px solid rgba(45, 212, 191, 0.18)', fontSize: '0.82rem' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                          <strong style={{ color: '#5EEAD4' }}>Visit {idx + 1} • {v.date}</strong>
                          <span style={{ fontSize: '0.72rem', color: '#94A3B8' }}>{v.condition}</span>
                        </div>
                        <div style={{ display: 'grid', gap: 3, color: '#CBD5E1' }}>
                          {v.items.map((it) => (
                            <div key={`${v.date}-${it.parameter}`}>
                              <strong>{it.parameter}:</strong> {it.value} {it.unit || ''}
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                    {(history.report_timeline || [])
                      .filter((rt) => rt.measurements_count === 0)
                      .map((rt) => (
                        <div key={rt.report_id} style={{ padding: 12, borderRadius: 12, background: 'rgba(15, 23, 42, 0.6)', border: '1px solid rgba(56, 189, 248, 0.28)', fontSize: '0.82rem', display: 'grid', gap: 4 }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                            <strong style={{ color: '#7DD3FC' }}>{rt.date_label}</strong>
                            <span style={{ fontSize: '0.72rem', color: '#94A3B8' }}>{rt.condition_label || rt.report_category}</span>
                          </div>
                          <div style={{ color: '#E2E8F0', fontWeight: 600 }}>{rt.report_filename}</div>
                          <div style={{ color: '#CBD5E1', lineHeight: 1.4 }}>
                            {rt.findings_summary || tr('Dated clinical findings recorded (no numerical measurements).', 'ದಾಖಲಾದ ವೈದ್ಯಕೀಯ ಅಂಶಗಳು (ಸಂಖ್ಯಾತ್ಮಕ ಮೌಲ್ಯಗಳಿಲ್ಲ).', 'क्लिनिकल निष्कर्ष दर्ज हैं (कोई संख्यात्मक मान नहीं)।')}
                          </div>
                        </div>
                      ))}
                  </div>

                  {visitSummaries.length === 1 && (
                    <div style={{ padding: '10px 14px', borderRadius: 10, background: 'rgba(56, 189, 248, 0.12)', border: '1px solid rgba(56, 189, 248, 0.3)', color: '#BAE6FD', fontSize: '0.84rem' }}>
                      {tr(
                        'First recorded visit shown. Upload and confirm at least one more report on a different date to compare progress across visits.',
                        'ಮೊದಲ ದಾಖಲಾದ ಭೇಟಿಯನ್ನು ತೋರಿಸಲಾಗಿದೆ. ಪ್ರಗತಿಯನ್ನು ಹೋಲಿಸಲು ಬೇರೆ ದಿನಾಂಕದ ಮತ್ತೊಂದು ವರದಿಯನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ದೃಢೀಕರಿಸಿ.',
                        'पहली दर्ज विज़िट दिखाई गई है। तुलना देखने के लिए किसी अन्य तारीख की कम से कम एक और रिपोर्ट अपलोड कर पुष्टि करें।',
                      )}
                    </div>
                  )}
                </>
              ) : (history.report_timeline && history.report_timeline.length > 0) ? (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 12 }}>
                  {history.report_timeline.map((rt, idx) => (
                    <div key={rt.report_id} style={{ padding: 14, borderRadius: 12, background: 'rgba(15, 23, 42, 0.6)', border: '1px solid rgba(45, 212, 191, 0.22)', fontSize: '0.83rem', display: 'grid', gap: 6 }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                        <strong style={{ color: '#5EEAD4' }}>Visit {idx + 1} • {rt.date_label}</strong>
                        <span style={{ fontSize: '0.72rem', color: '#94A3B8' }}>{rt.condition_label || rt.report_category}</span>
                      </div>
                      {rt.findings_summary ? (
                        <p style={{ margin: 0, color: '#CBD5E1', lineHeight: 1.45 }}>{rt.findings_summary}</p>
                      ) : (
                        <div style={{ color: '#94A3B8' }}>
                          {rt.recorded_parameters.length > 0 ? rt.recorded_parameters.join(', ') : rt.report_filename}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div style={{ padding: 16, borderRadius: 12, background: 'rgba(15, 23, 42, 0.55)', color: '#94A3B8', fontSize: '0.86rem' }}>
                  {tr('No dated report timeline entries match the current filter.', 'ಪ್ರಸ್ತುತ ಫಿಲ್ಟರ್‌ಗೆ ಯಾವುದೇ ವರದಿ ದಿನಾಂಕಗಳು ಕಂಡುಬಂದಿಲ್ಲ.', 'वर्तमान फ़िल्टर के लिए कोई रिपोर्ट एंट्री नहीं मिली।')}
                </div>
              )}
            </div>

            {/* SECTION 2: PARAMETER COMPARISON — SEPARATE INTERACTIVE GRAPH CARD PER PARAMETER (GRAPH 2) */}
            <div style={{ display: 'grid', gap: 14 }}>
              <div>
                <h2 style={{ margin: 0, fontSize: '1.2rem', color: '#F8FAFC' }}>
                  {tr('Parameter-wise Health Trends', 'ಪರೀಕ್ಷೆ-ವಾರು ಆರೋಗ್ಯ ಪ್ರವೃತ್ತಿಗಳು', 'पैरामीटर-वार स्वास्थ्य रुझान')}
                </h2>
                <p style={{ margin: '4px 0 0', fontSize: '0.84rem', color: '#94A3B8' }}>
                  {tr(
                    'Each confirmed parameter is plotted on its own chart with its original unit and printed reference range.',
                    'ಪ್ರತಿ ದೃಢೀಕೃತ ಪರೀಕ್ಷೆಯನ್ನು ಅದರ ಮೂಲ ಘಟಕ ಮತ್ತು ಮುದ್ರಿತ ಉಲ್ಲೇಖ ಮಿತಿಯೊಂದಿಗೆ ಪ್ರತ್ಯೇಕ ಗ್ರಾಫ್‌ನಲ್ಲಿ ತೋರಿಸಲಾಗಿದೆ.',
                    'प्रत्येक पुष्ट पैरामीटर को उसकी मूल इकाई और छपी संदर्भ सीमा के साथ अलग चार्ट में दिखाया गया है।',
                  )}
                </p>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: 16 }}>
                {eligibleParameters.map((series) => {
                  const trendObj = trends?.trends.find((trItem) => trItem.parameter === series.parameter);
                  const rawChartPts = trendObj?.chart_points?.length
                    ? trendObj.chart_points
                    : allSeriesPoints(series).map((pt) => ({
                        date: pt.date_label,
                        timestamp: pt.measured_at,
                        value: pt.value,
                        unit: pt.unit || pt.original_unit,
                        original_value: pt.original_value,
                        original_unit: pt.original_unit,
                        reference_min: pt.reference_min,
                        reference_max: pt.reference_max,
                        reference_range_text: pt.reference_range_text,
                        is_outside_reference_range: pt.is_outside_reference_range,
                        report_id: pt.report_id,
                        patient_confirmed: pt.patient_confirmed,
                      }));
                  const points = rawChartPts
                    .filter((pt) => pt.value !== null && Number.isFinite(pt.value))
                    .map((pt) => ({
                      ...pt,
                      ts: new Date(pt.timestamp).getTime(),
                      dateLabel: new Date(pt.timestamp).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' }),
                    }))
                    .sort((a, b) => a.ts - b.ts);

                  const hasPendingPts = points.some((p) => !p.patient_confirmed) || series.excluded_unconfirmed_count > 0;
                  const firstPt = points[0];
                  const prevPt = points.length >= 2 ? points[points.length - 2] : null;
                  const lastPt = points.length >= 1 ? points[points.length - 1] : null;
                  const dispPrev = series.previous_value ?? (prevPt ? prevPt.value : null);
                  const dispPrevUnit = series.previous_unit ?? (prevPt ? prevPt.unit : null) ?? '';
                  const dispLatest = series.latest_confirmed_value ?? (lastPt ? lastPt.value : null);
                  const dispLatestUnit = series.latest_unit ?? (lastPt ? lastPt.unit : null) ?? '';
                  const dispDelta =
                    series.absolute_change ??
                    (dispPrev !== null && dispLatest !== null ? Number((dispLatest - dispPrev).toFixed(4)) : null);
                  const dispDir =
                    series.confirmed_readings_count >= 2
                      ? series.direction
                      : dispDelta === null
                        ? 'single_reading_only'
                        : dispDelta > 0
                          ? 'increased'
                          : dispDelta < 0
                            ? 'decreased'
                            : 'unchanged';
                  const dispRangeText =
                    series.latest_reference_range_text || (lastPt ? lastPt.reference_range_text : null);
                  const sharedRange =
                    points.length > 0 &&
                    firstPt.reference_min !== null &&
                    firstPt.reference_max !== null &&
                    points.every((p) => p.reference_min === firstPt.reference_min && p.reference_max === firstPt.reference_max)
                      ? { min: firstPt.reference_min as number, max: firstPt.reference_max as number }
                      : null;

                  const badge = getBadgeMeta(series);

                  return (
                    <div
                      key={series.parameter}
                      style={{
                        background: '#0F223A',
                        border: '1px solid rgba(45, 212, 191, 0.22)',
                        borderRadius: 18,
                        padding: 18,
                        display: 'grid',
                        gap: 12,
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10 }}>
                        <div>
                          <h3 style={{ margin: 0, fontSize: '1.05rem', color: '#F8FAFC' }}>
                            {series.parameter} {(series.canonical_unit || dispLatestUnit) ? <span style={{ color: '#5EEAD4', fontSize: '0.85rem' }}>({series.canonical_unit || dispLatestUnit})</span> : null}
                          </h3>
                          <div style={{ fontSize: '0.78rem', color: '#94A3B8', marginTop: 2 }}>
                            {dispRangeText
                              ? `${tr('Range', 'ಮಿತಿ', 'सीमा')}: ${dispRangeText}`
                              : tr('Reference range not provided', 'ಉಲ್ಲೇಖ ಮಿತಿ ನೀಡಿಲ್ಲ', 'संदर्भ सीमा नहीं दी गई')}
                          </div>
                        </div>
                        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 4 }}>
                          <span
                            style={{
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: 5,
                              padding: '4px 10px',
                              borderRadius: 999,
                              fontSize: '0.73rem',
                              fontWeight: 700,
                              background: badge.bg,
                              border: `1px solid ${badge.border}`,
                              color: badge.color,
                            }}
                          >
                            {badge.icon} {badge.label}
                          </span>
                          {hasPendingPts && (
                            <span
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 4,
                                padding: '2px 8px',
                                borderRadius: 999,
                                fontSize: '0.68rem',
                                fontWeight: 700,
                                background: 'rgba(245, 158, 11, 0.16)',
                                border: '1px solid rgba(245, 158, 11, 0.45)',
                                color: '#FCD34D',
                              }}
                            >
                              {tr('Pending Confirmation', 'ದೃಢೀಕರಣ ಬಾಕಿ', 'पुष्टि लंबित')}
                            </span>
                          )}
                        </div>
                      </div>

                      {/* Previous / Latest / Delta Strip */}
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, fontSize: '0.8rem' }}>
                        <div style={{ padding: '8px 10px', borderRadius: 10, background: 'rgba(15, 23, 42, 0.55)' }}>
                          <div style={{ color: '#94A3B8', fontSize: '0.72rem' }}>{tr('Previous', 'ಹಿಂದಿನದು', 'पिछला')}</div>
                          <strong className="font-mono" style={{ color: '#E2E8F0' }}>
                            {dispPrev ?? '—'} {dispPrev !== null ? dispPrevUnit : ''}
                          </strong>
                        </div>
                        <div style={{ padding: '8px 10px', borderRadius: 10, background: 'rgba(15, 23, 42, 0.55)' }}>
                          <div style={{ color: '#94A3B8', fontSize: '0.72rem' }}>{tr('Latest', 'ಇತ್ತೀಚಿನದು', 'नवीनतम')}</div>
                          <strong className="font-mono" style={{ color: '#5EEAD4' }}>
                            {dispLatest ?? '—'} {dispLatest !== null ? dispLatestUnit : ''}
                          </strong>
                        </div>
                        <div style={{ padding: '8px 10px', borderRadius: 10, background: 'rgba(15, 23, 42, 0.55)' }}>
                          <div style={{ color: '#94A3B8', fontSize: '0.72rem' }}>{tr('Change', 'ಬದಲಾವಣೆ', 'बदलाव')}</div>
                          <strong className="font-mono" style={{ color: '#F8FAFC', display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                            {dispDir === 'increased' ? <ArrowUpRight size={14} color="#38BDF8" /> : dispDir === 'decreased' ? <ArrowDownRight size={14} color="#34D399" /> : <ArrowRight size={14} color="#94A3B8" />}
                            {dispDelta != null ? `${dispDelta >= 0 ? '+' : ''}${dispDelta}` : '—'}
                          </strong>
                        </div>
                      </div>

                      <div style={{ height: 220, width: '100%', minWidth: 0 }}>
                        <ResponsiveContainer width="100%" height="100%">
                          <ComposedChart data={points} margin={{ top: 10, right: 16, left: 4, bottom: 4 }}>
                            <CartesianGrid strokeDasharray="3 3" stroke="rgba(148, 163, 184, 0.16)" />
                            <XAxis
                              dataKey="ts"
                              type="number"
                              scale="time"
                              domain={['dataMin', 'dataMax']}
                              tickFormatter={(v) => new Date(Number(v)).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}
                              tick={{ fontSize: 11, fill: '#94A3B8' }}
                              stroke="#334155"
                            />
                            <YAxis tick={{ fontSize: 11, fill: '#94A3B8' }} domain={['auto', 'auto']} stroke="#334155" />
                            <Tooltip
                              cursor={{ stroke: '#2DD4BF', strokeDasharray: '4 4' }}
                              content={(props) => {
                                const pt = props.payload?.[0]?.payload as (typeof points)[number] | undefined;
                                if (!props.active || !pt) return null;
                                return (
                                  <div style={{ padding: 10, borderRadius: 10, background: '#0B192C', border: '1px solid #2DD4BF', color: '#F8FAFC', fontSize: '0.8rem' }}>
                                    <strong style={{ color: '#5EEAD4' }}>{series.parameter}</strong>
                                    <div>{pt.dateLabel}: <strong>{pt.value} {pt.unit || ''}</strong></div>
                                    <div>{tr('Range', 'ಮಿತಿ', 'सीमा')}: {pt.reference_range_text || 'N/A'}</div>
                                    <div>{badge.label}</div>
                                  </div>
                                );
                              }}
                            />
                            {sharedRange && (
                              <>
                                <ReferenceArea y1={sharedRange.min} y2={sharedRange.max} fill="#10B981" fillOpacity={0.14} />
                                <ReferenceLine y={sharedRange.min} stroke="#10B981" strokeDasharray="4 4" />
                                <ReferenceLine y={sharedRange.max} stroke="#10B981" strokeDasharray="4 4" />
                              </>
                            )}
                            <Line
                              type="monotone"
                              dataKey="value"
                              stroke="#2DD4BF"
                              strokeWidth={3}
                              isAnimationActive
                              dot={(props) => {
                                const { cx, cy, payload } = props;
                                const isOut = payload?.is_outside_reference_range === true;
                                const isMissing = payload?.is_outside_reference_range === null;
                                const dotColor = isOut ? '#F59E0B' : isMissing ? '#94A3B8' : '#10B981';
                                return <circle key={`${series.parameter}-${cx}-${cy}`} cx={cx} cy={cy} r={6} fill={dotColor} stroke="#0B192C" strokeWidth={2} />;
                              }}
                            />
                          </ComposedChart>
                        </ResponsiveContainer>
                      </div>

                      <p style={{ margin: 0, fontSize: '0.82rem', color: '#CBD5E1', lineHeight: 1.5 }}>
                        {buildGuidanceText(series)}
                      </p>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* SECTION 3: MEDGUARD INFO & COMPARISON TABLE */}
            <div
              style={{
                background: '#0F223A',
                border: '1px solid rgba(45, 212, 191, 0.22)',
                borderRadius: 18,
                padding: 22,
                display: 'grid',
                gap: 14,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Stethoscope size={20} color="#2DD4BF" />
                <h2 style={{ margin: 0, fontSize: '1.18rem', color: '#F8FAFC' }}>
                  {tr('MedGuard Info & Comparison Table', 'ಮೆಡ್‌ಗಾರ್ಡ್ ಮಾಹಿತಿ ಮತ್ತು ಹೋಲಿಕೆ ಪಟ್ಟಿ', 'मेडगार्ड जानकारी और तुलना तालिका')}
                </h2>
              </div>

              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.86rem' }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid rgba(148,163,184,0.25)', textAlign: 'left', color: '#94A3B8' }}>
                      <th style={{ padding: '10px 8px' }}>{tr('Parameter & Unit', 'ಪರೀಕ್ಷೆ ಮತ್ತು ಘಟಕ', 'पैरामीटर और इकाई')}</th>
                      <th style={{ padding: '10px 8px' }}>{tr('Previous Visit', 'ಹಿಂದಿನ ಭೇಟಿ', 'पिछली विज़िट')}</th>
                      <th style={{ padding: '10px 8px' }}>{tr('Latest Visit', 'ಇತ್ತೀಚಿನ ಭೇಟಿ', 'नवीनतम विज़िट')}</th>
                      <th style={{ padding: '10px 8px' }}>{tr('Change & Status', 'ಬದಲಾವಣೆ ಮತ್ತು ಸ್ಥಿತಿ', 'बदलाव और स्थिति')}</th>
                      <th style={{ padding: '10px 8px' }}>{tr('MedGuard Guidance & Next Step', 'ಮಾರ್ಗದರ್ಶನ ಮತ್ತು ಮುಂದಿನ ಹಂತ', 'मार्गदर्शन और अगला कदम')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {eligibleParameters.map((s) => {
                      const badge = getBadgeMeta(s);
                      const pts = allSeriesPoints(s);
                      const prevPt = pts.length >= 2 ? pts[pts.length - 2] : null;
                      const lastPt = pts.length >= 1 ? pts[pts.length - 1] : null;
                      const dispPrev = s.previous_value ?? (prevPt ? prevPt.value : null);
                      const dispPrevUnit = s.previous_unit ?? (prevPt ? prevPt.unit : null) ?? '';
                      const dispPrevDate = s.previous_date ?? (prevPt ? prevPt.measured_at : null);
                      const dispLatest = s.latest_confirmed_value ?? (lastPt ? lastPt.value : null);
                      const dispLatestUnit = s.latest_unit ?? (lastPt ? lastPt.unit : null) ?? '';
                      const dispLatestDate = s.latest_date ?? (lastPt ? lastPt.measured_at : null);
                      const dispDelta =
                        s.absolute_change ??
                        (dispPrev !== null && dispLatest !== null ? Number((dispLatest - dispPrev).toFixed(4)) : null);
                      const isPendingRow = s.confirmed_readings_count === 0 || s.excluded_unconfirmed_count > 0;
                      const dispUnitLabel = s.canonical_unit || dispLatestUnit;
                      const dispRange = s.latest_reference_range_text || (lastPt ? lastPt.reference_range_text : null);
                      return (
                        <tr key={s.parameter} style={{ borderBottom: '1px solid rgba(148,163,184,0.14)', verticalAlign: 'top' }}>
                          <td style={{ padding: '12px 8px', fontWeight: 700, color: '#F8FAFC' }}>
                            {s.parameter} {dispUnitLabel ? `(${dispUnitLabel})` : ''}
                            {dispRange && (
                              <div style={{ fontSize: '0.74rem', color: '#94A3B8', fontWeight: 500 }}>
                                {tr('Range', 'ಮಿತಿ', 'सीमा')}: {dispRange}
                              </div>
                            )}
                          </td>
                          <td style={{ padding: '12px 8px', color: '#CBD5E1' }}>
                            {dispPrev != null ? (
                              <>
                                <span className="font-mono">{dispPrev} {dispPrevUnit}</span>
                                <div style={{ fontSize: '0.74rem', color: '#94A3B8' }}>{formatShortDate(dispPrevDate)}</div>
                              </>
                            ) : '—'}
                          </td>
                          <td style={{ padding: '12px 8px', color: '#5EEAD4' }}>
                            {dispLatest != null ? (
                              <>
                                <strong className="font-mono">{dispLatest} {dispLatestUnit}</strong>
                                <div style={{ fontSize: '0.74rem', color: '#94A3B8' }}>{formatShortDate(dispLatestDate)}</div>
                              </>
                            ) : '—'}
                          </td>
                          <td style={{ padding: '12px 8px' }}>
                            <div style={{ marginBottom: 6, fontWeight: 600, color: '#E2E8F0' }}>
                              {dispDelta != null ? `${dispDelta >= 0 ? '+' : ''}${dispDelta} ${dispLatestUnit}` : '—'}
                            </div>
                            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                              <span
                                style={{
                                  display: 'inline-flex',
                                  alignItems: 'center',
                                  gap: 5,
                                  padding: '3px 9px',
                                  borderRadius: 999,
                                  fontSize: '0.72rem',
                                  fontWeight: 700,
                                  background: badge.bg,
                                  border: `1px solid ${badge.border}`,
                                  color: badge.color,
                                }}
                              >
                                {badge.icon} {badge.label}
                              </span>
                              {isPendingRow && (
                                <span
                                  style={{
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    padding: '3px 8px',
                                    borderRadius: 999,
                                    fontSize: '0.68rem',
                                    fontWeight: 700,
                                    background: 'rgba(245, 158, 11, 0.16)',
                                    border: '1px solid rgba(245, 158, 11, 0.45)',
                                    color: '#FCD34D',
                                  }}
                                >
                                  {tr('Pending Confirmation', 'ದೃಢೀಕರಣ ಬಾಕಿ', 'पुष्टि लंबित')}
                                </span>
                              )}
                            </div>
                          </td>
                          <td style={{ padding: '12px 8px', color: '#CBD5E1', lineHeight: 1.5, minWidth: 250 }}>
                            {isPendingRow && s.confirmed_readings_count === 0
                              ? tr(
                                  'Provisional extracted reading(s) shown. Confirm these values on My Reports to finalize clinical trend comparisons.',
                                  'ತಾತ್ಕಾಲಿಕ ಮೌಲ್ಯಗಳನ್ನು ತೋರಿಸಲಾಗಿದೆ. ದೃಢೀಕೃತ ಹೋಲಿಕೆಗಾಗಿ My Reports ನಲ್ಲಿ ದೃಢೀಕರಿಸಿ.',
                                  'अस्थायी निकाले गए मान दिखाए गए हैं। अंतिम तुलना के लिए My Reports में इनकी पुष्टि करें।',
                                )
                              : buildGuidanceText(s)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {/* WHAT TO DO NEXT CARD */}
              <div
                style={{
                  marginTop: 6,
                  padding: '16px 18px',
                  borderRadius: 14,
                  background: 'linear-gradient(135deg, rgba(20, 184, 166, 0.14) 0%, rgba(15, 23, 42, 0.7) 100%)',
                  border: '1px solid rgba(45, 212, 191, 0.32)',
                  display: 'grid',
                  gap: 6,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#5EEAD4', fontWeight: 700, fontSize: '0.96rem' }}>
                  <AlertCircle size={18} />
                  <span>{tr('What to Do Next', 'ಮುಂದೆ ಏನು ಮಾಡಬೇಕು', 'आगे क्या करें')}</span>
                </div>
                <p style={{ margin: 0, fontSize: '0.86rem', color: '#E2E8F0', lineHeight: 1.55 }}>
                  {eligibleParameters.some((s) => s.consultation_recommended)
                    ? tr(
                        'Your tracked results include findings that warrant medical review. Share these comparisons with your doctor and never start, stop, or change any medication or dosage without your doctor’s advice.',
                        'ನಿಮ್ಮ ಟ್ರ್ಯಾಕ್ ಮಾಡಿದ ಫಲಿತಾಂಶಗಳಲ್ಲಿ ವೈದ್ಯಕೀಯ ಪರಿಶೀಲನೆ ಅಗತ್ಯವಿರುವ ಅಂಶಗಳಿವೆ. ಈ ಮಾಹಿತಿಯನ್ನು ನಿಮ್ಮ ವೈದ್ಯರೊಂದಿಗೆ ಹಂಚಿಕೊಳ್ಳಿ ಮತ್ತು ವೈದ್ಯರ ಸಲಹೆಯಿಲ್ಲದೆ ಯಾವುದೇ ಔಷಧಿ ಅಥವಾ ಪ್ರಮಾಣವನ್ನು ಬದಲಾಯಿಸಬೇಡಿ.',
                        'आपके ट्रैक किए गए परिणामों में ऐसे निष्कर्ष हैं जिनकी डॉक्टर द्वारा समीक्षा आवश्यक है। इन्हें अपने डॉक्टर से साझा करें और डॉक्टर की सलाह के बिना कोई दवा या खुराक न बदलें।',
                      )
                    : tr(
                        'Your tracked results are currently within their printed reference ranges. Continue following your doctor’s recommendations, keep up with scheduled check-ups, and never change medications without medical advice.',
                        'ನಿಮ್ಮ ಟ್ರ್ಯಾಕ್ ಮಾಡಿದ ಫಲಿತಾಂಶಗಳು ಪ್ರಸ್ತುತ ಮುದ್ರಿತ ಮಿತಿಯೊಳಗಿವೆ. ನಿಮ್ಮ ವೈದ್ಯರ ಸಲಹೆಯನ್ನು ಪಾಲಿಸಿ, ನಿಯಮಿತ ತಪಾಸಣೆಗೆ ಹಾಜರಾಗಿ ಮತ್ತು ವೈದ್ಯರ ಸಲಹೆಯಿಲ್ಲದೆ ಔಷಧಿಗಳನ್ನು ಬದಲಾಯಿಸಬೇಡಿ.',
                        'आपके ट्रैक किए गए परिणाम वर्तमान में छपी संदर्भ सीमा के भीतर हैं। अपने डॉक्टर की सलाह का पालन करें, नियमित जांच कराएं और बिना डॉक्टरी सलाह के दवा न बदलें।',
                      )}
                </p>
              </div>
            </div>

            <p style={{ margin: 0, fontSize: '0.78rem', color: '#94A3B8' }}>{history.disclaimer}</p>
          </>
        )}
      </div>
    </MotionPage>
  );
}
