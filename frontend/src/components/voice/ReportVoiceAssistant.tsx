import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  BellRing,
  CalendarClock,
  CalendarPlus,
  ExternalLink,
  Pause,
  Play,
  RefreshCw,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { api } from '../../api/client';
import { buildGoogleCalendarUrl } from '../../utils/calendar';
import { LanguageCode, PageRoute, ReminderDTO, VoiceSentenceDTO, VoiceSummaryResponse } from '../../types/api';
import { formatDateTime } from '../ui/DesignSystem';
import { useI18n } from '../../i18n/translations';

type VoiceMode = 'summary' | 'explain';
type PlaybackState = 'idle' | 'speaking' | 'paused';

const LANG_PREFIX: Record<LanguageCode, string[]> = {
  en: ['en-in', 'en-gb', 'en-us', 'en'],
  kn: ['kn-in', 'kn'],
  hi: ['hi-in', 'hi'],
};

const WAVE_BARS = [0.45, 0.9, 0.65, 1.0, 0.55, 0.85, 0.4, 0.95, 0.6, 0.8, 0.5, 0.72];

export function ReportVoiceAssistant({
  reportId,
  language,
  onNavigate,
}: {
  reportId: string;
  language: LanguageCode;
  onNavigate: (r: PageRoute) => void;
}) {
  const { t } = useI18n();
  const [data, setData] = useState<VoiceSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<VoiceMode>('summary');
  const [playback, setPlayback] = useState<PlaybackState>('idle');
  const [activeIndex, setActiveIndex] = useState<number>(-1);
  const [voiceWarning, setVoiceWarning] = useState<string | null>(null);
  const [rescanning, setRescanning] = useState(false);

  const cancelledRef = useRef(false);
  const modeRef = useRef<VoiceMode>('summary');
  const sentencesRef = useRef<VoiceSentenceDTO[]>([]);

  const speechSupported =
    typeof window !== 'undefined' &&
    'speechSynthesis' in window &&
    typeof SpeechSynthesisUtterance !== 'undefined';

  const stopSpeech = useCallback(() => {
    cancelledRef.current = true;
    if (speechSupported) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // Ignore browser cancel errors
      }
    }
    setPlayback('idle');
    setActiveIndex(-1);
  }, [speechSupported]);

  // Stop speech whenever component unmounts or report/language changes
  useEffect(() => {
    return () => {
      stopSpeech();
    };
  }, [stopSpeech]);

  useEffect(() => {
    stopSpeech();
    setLoading(true);
    setError(null);
    setVoiceWarning(null);
    api
      .getReportVoiceSummary(reportId, language)
      .then((res) => {
        setData(res);
      })
      .catch((err) => {
        setData(null);
        setError(err instanceof Error ? err.message : 'Unable to load voice assistant summary.');
      })
      .finally(() => setLoading(false));
  }, [reportId, language, stopSpeech]);

  const activeSentences = useMemo(() => {
    if (!data) return [];
    return mode === 'explain' ? data.explanation_sentences : data.sentences;
  }, [data, mode]);

  useEffect(() => {
    sentencesRef.current = activeSentences;
  }, [activeSentences]);

  const pickBestVoice = useCallback(
    (lang: LanguageCode): { voice: SpeechSynthesisVoice | null; exactMatch: boolean } => {
      if (!speechSupported) return { voice: null, exactMatch: false };
      const voices = window.speechSynthesis.getVoices();
      const prefs = LANG_PREFIX[lang] || ['en'];
      for (const prefix of prefs) {
        const match = voices.find((v) => v.lang.toLowerCase().startsWith(prefix));
        if (match) return { voice: match, exactMatch: true };
      }
      return { voice: null, exactMatch: false };
    },
    [speechSupported],
  );

  const speakFromIndex = useCallback(
    (startIdx: number, list: VoiceSentenceDTO[], lang: LanguageCode, speechLang: string) => {
      if (!speechSupported) {
        setVoiceWarning(
          'Text-to-speech is not supported in this browser. You can still read the highlighted summary below.',
        );
        return;
      }
      if (list.length === 0) return;

      const { voice, exactMatch } = pickBestVoice(lang);
      if (!exactMatch && lang !== 'en') {
        setVoiceWarning(
          `No native ${lang === 'kn' ? 'Kannada' : 'Hindi'} voice is installed on this browser. Reading with the available fallback voice; text remains in ${lang.toUpperCase()}.`,
        );
      } else {
        setVoiceWarning(null);
      }

      window.speechSynthesis.cancel();
      cancelledRef.current = false;
      setPlayback('speaking');

      const speakOne = (idx: number) => {
        if (cancelledRef.current || idx >= list.length) {
          setPlayback('idle');
          setActiveIndex(-1);
          return;
        }
        setActiveIndex(idx);
        const utter = new SpeechSynthesisUtterance(list[idx].text);
        utter.lang = voice?.lang || speechLang;
        if (voice) utter.voice = voice;
        utter.rate = 0.96;
        utter.pitch = 1.0;

        utter.onend = () => {
          if (!cancelledRef.current) speakOne(idx + 1);
        };
        utter.onerror = () => {
          if (!cancelledRef.current) {
            setPlayback('idle');
            setActiveIndex(-1);
            setVoiceWarning(
              'Speech playback encountered a browser audio error. Please read the text below or click Replay.',
            );
          }
        };
        window.speechSynthesis.speak(utter);
      };

      speakOne(startIdx);
    },
    [pickBestVoice, speechSupported],
  );

  const handleStart = (targetMode: VoiceMode) => {
    if (!data) return;
    setMode(targetMode);
    modeRef.current = targetMode;
    const list = targetMode === 'explain' ? data.explanation_sentences : data.sentences;
    speakFromIndex(0, list, data.language, data.speech_lang);
  };

  const handlePause = () => {
    if (!speechSupported || playback !== 'speaking') return;
    try {
      window.speechSynthesis.pause();
      setPlayback('paused');
    } catch {
      stopSpeech();
    }
  };

  const handleResume = () => {
    if (!speechSupported || playback !== 'paused') return;
    try {
      window.speechSynthesis.resume();
      setPlayback('speaking');
    } catch {
      if (data) {
        speakFromIndex(Math.max(0, activeIndex), sentencesRef.current, data.language, data.speech_lang);
      }
    }
  };

  const handleRescanFollowUps = async () => {
    setRescanning(true);
    setError(null);
    try {
      await api.extractReportFollowUps(reportId);
      const refreshed = await api.getReportVoiceSummary(reportId, language);
      setData(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to extract follow-up instructions.');
    } finally {
      setRescanning(false);
    }
  };

  const reminderBadgeClass = (rem: ReminderDTO) => {
    if (rem.display_status === 'Completed') return 'mg-badge-emerald';
    if (rem.display_status === 'Cancelled') return 'mg-badge-neutral';
    if (rem.needs_confirmation || rem.display_status === 'Needs Confirmation') return 'mg-badge-amber';
    if (rem.display_status === 'Due') return 'mg-badge-rose';
    return 'mg-badge-teal';
  };

  return (
    <div
      className="mg-card-dark"
      style={{
        padding: '22px 24px',
        display: 'grid',
        gap: 16,
      }}
    >
      {/* Header & Animated Waveform */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 14,
          flexWrap: 'wrap',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div
            style={{
              width: 46,
              height: 46,
              borderRadius: 14,
              background:
                playback === 'speaking'
                  ? 'linear-gradient(135deg, #22c55e, #176B58)'
                  : 'rgba(220, 239, 232, 0.14)',
              border: '1px solid rgba(220, 239, 232, 0.3)',
              display: 'grid',
              placeItems: 'center',
              color: '#DCEFE8',
            }}
          >
            {playback === 'speaking' ? <Volume2 size={22} /> : <Sparkles size={21} />}
          </div>
          <div>
            <h2 className="font-display" style={{ margin: 0, fontSize: '1.12rem', color: '#F4F1E8' }}>
              {t('exp_voice_title')}
            </h2>
            <div style={{ fontSize: '0.8rem', color: '#A9C8BC' }}>
              Reads your summary aloud in {language === 'kn' ? 'Kannada' : language === 'hi' ? 'Hindi' : 'English'}
            </div>
          </div>
        </div>

        {/* Live Audio Waveform */}
        <div
          aria-hidden="true"
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 4,
            height: 30,
            padding: '0 12px',
            borderRadius: 999,
            background: 'rgba(16, 44, 53, 0.55)',
            border: '1px solid rgba(169, 200, 188, 0.2)',
          }}
        >
          {WAVE_BARS.map((h, i) => (
            <span
              key={i}
              style={{
                width: 3,
                height: playback === 'speaking' ? `${Math.round(h * 20)}px` : '5px',
                borderRadius: 99,
                background: playback === 'speaking' ? '#6EE7B7' : '#A9C8BC',
                opacity: playback === 'speaking' ? 0.95 : 0.45,
                transition: 'height 0.22s ease, opacity 0.22s ease',
              }}
            />
          ))}
        </div>
      </div>

      {/* Simplified Audio Reader Controls: Play, Pause, Resume, Stop */}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <button
          type="button"
          disabled={loading || !data}
          className="mg-btn mg-btn-sm"
          style={{ background: '#DCEFE8', color: '#102C35', fontWeight: 700 }}
          onClick={() => handleStart('summary')}
        >
          <Play size={14} /> {t('exp_voice_play')}
        </button>

        {playback === 'speaking' && (
          <button
            type="button"
            className="mg-btn mg-btn-sm"
            style={{ background: 'rgba(245, 158, 11, 0.2)', color: '#FDE68A' }}
            onClick={handlePause}
          >
            <Pause size={14} /> {t('exp_voice_pause')}
          </button>
        )}

        {playback === 'paused' && (
          <button
            type="button"
            className="mg-btn mg-btn-sm"
            style={{ background: 'rgba(16, 185, 129, 0.24)', color: '#A7F3D0' }}
            onClick={handleResume}
          >
            <Play size={14} /> {t('exp_voice_resume')}
          </button>
        )}

        <button
          type="button"
          disabled={playback === 'idle'}
          className="mg-btn mg-btn-sm"
          style={{
            background: 'rgba(190, 18, 60, 0.22)',
            color: '#FECDD3',
            borderColor: 'rgba(254, 205, 211, 0.28)',
          }}
          onClick={stopSpeech}
        >
          <Square size={13} /> {t('exp_voice_stop')}
        </button>
      </div>

      {/* Browser Voice Fallback Warning */}
      {(voiceWarning || !speechSupported) && (
        <div
          role="status"
          style={{
            padding: '10px 13px',
            borderRadius: 11,
            background: 'rgba(245, 158, 11, 0.16)',
            border: '1px solid rgba(253, 230, 138, 0.3)',
            color: '#FEF3C7',
            fontSize: '0.82rem',
            display: 'flex',
            gap: 8,
            alignItems: 'center',
          }}
        >
          {speechSupported ? <AlertCircle size={15} /> : <VolumeX size={15} />}
          <span>{voiceWarning || 'Browser SpeechSynthesis is unavailable; showing full text transcript.'}</span>
        </div>
      )}

      {error && (
        <div role="alert" style={{ padding: '10px 13px', borderRadius: 11, background: 'rgba(190,18,60,0.22)', color: '#FECDD3', fontSize: '0.84rem' }}>
          {error}
        </div>
      )}

      {/* Sentence-by-sentence Highlighted Transcript */}
      {loading ? (
        <div style={{ fontSize: '0.85rem', color: '#A9C8BC' }}>Loading report voice narration...</div>
      ) : data && activeSentences.length > 0 ? (
        <div
          style={{
            padding: '14px 16px',
            borderRadius: 14,
            background: 'rgba(16, 44, 53, 0.56)',
            border: '1px solid rgba(169, 200, 188, 0.22)',
            maxHeight: 220,
            overflowY: 'auto',
            display: 'flex',
            flexWrap: 'wrap',
            gap: 6,
            lineHeight: 1.65,
            fontSize: '0.89rem',
          }}
        >
          {activeSentences.map((s, idx) => {
            const isActive = idx === activeIndex;
            return (
              <span
                key={s.id}
                style={{
                  padding: isActive ? '2px 7px' : '1px 2px',
                  borderRadius: 7,
                  background: isActive ? '#DCEFE8' : 'transparent',
                  color: isActive ? '#102C35' : '#EAF6F1',
                  fontWeight: isActive ? 700 : 400,
                  transition: 'all 0.18s ease',
                }}
              >
                {s.text}
              </span>
            );
          })}
        </div>
      ) : null}

      {/* Connected Follow-Up Instructions Notification & Cards */}
      {data && (
        <div
          style={{
            padding: '14px 16px',
            borderRadius: 14,
            background: 'rgba(244, 241, 232, 0.96)',
            color: '#102C35',
            display: 'grid',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 700, fontSize: '0.94rem' }}>
              <CalendarClock size={17} color="#176B58" />
              Automatically Extracted Follow-up Instructions
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                type="button"
                disabled={rescanning}
                className="mg-btn mg-btn-secondary mg-btn-sm"
                onClick={() => void handleRescanFollowUps()}
              >
                <RefreshCw size={13} style={rescanning ? { animation: 'spin 1s linear infinite' } : undefined} />
                {rescanning ? 'Scanning...' : 'Re-scan'}
              </button>
              <button
                type="button"
                className="mg-btn mg-btn-primary mg-btn-sm"
                onClick={() => onNavigate('dashboard')}
              >
                View Follow-up Reminders
              </button>
            </div>
          </div>

          {data.notification_message && (
            <div
              role="status"
              style={{
                padding: '9px 12px',
                borderRadius: 10,
                background: '#DCEFE8',
                border: '1px solid rgba(23, 107, 88, 0.25)',
                color: '#173B37',
                fontSize: '0.84rem',
                fontWeight: 600,
                display: 'flex',
                alignItems: 'center',
                gap: 8,
              }}
            >
              <BellRing size={15} color="#176B58" />
              {data.notification_message}
            </div>
          )}

          {data.follow_up_reminders.length === 0 ? (
            <div style={{ fontSize: '0.84rem', color: '#567973' }}>
              No explicit doctor-provided follow-up instructions were detected in this report. MedGuard never invents follow-up dates.
            </div>
          ) : (
            <div style={{ display: 'grid', gap: 8 }}>
              {data.follow_up_reminders.map((rem) => (
                <div
                  key={rem.id}
                  style={{
                    padding: '10px 12px',
                    borderRadius: 11,
                    background: '#ffffff',
                    border: '1px solid rgba(23, 59, 55, 0.12)',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'flex-start',
                    gap: 10,
                    flexWrap: 'wrap',
                  }}
                >
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
                      <strong style={{ fontSize: '0.9rem', color: '#102C35' }}>{rem.title}</strong>
                      {rem.source_type === 'ai_generated' && (
                        <span className="mg-badge mg-badge-teal">AI-generated</span>
                      )}
                      <span className={`mg-badge ${reminderBadgeClass(rem)}`}>
                        {rem.display_status || rem.status}
                      </span>
                    </div>
                    <div style={{ fontSize: '0.78rem', color: '#567973', marginTop: 4 }}>
                      {rem.needs_confirmation
                        ? 'Due date ambiguous — please confirm on Dashboard.'
                        : `Due: ${formatDateTime(rem.scheduled_at)}`}
                      {rem.related_test ? ` • Test: ${rem.related_test}` : ''}
                      {rem.doctor_or_department ? ` • ${rem.doctor_or_department}` : ''}
                    </div>
                    {rem.source_instruction && (
                      <div style={{ fontSize: '0.77rem', color: '#2F5651', marginTop: 3 }}>
                        Instruction: “{rem.source_instruction}”
                      </div>
                    )}
                  </div>
                  {!rem.needs_confirmation && (
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', flexShrink: 0 }}>
                      <button
                        type="button"
                        className="mg-btn mg-btn-secondary mg-btn-sm"
                        onClick={() => void api.downloadReminderIcs(rem.id)}
                      >
                        <CalendarPlus size={13} /> .ics
                      </button>
                      <a
                        href={buildGoogleCalendarUrl(rem)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mg-btn mg-btn-secondary mg-btn-sm"
                      >
                        <ExternalLink size={13} /> Google Cal
                      </a>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
