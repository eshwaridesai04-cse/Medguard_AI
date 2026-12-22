import { FormEvent, useEffect, useState } from 'react';
import {
  AlertTriangle,
  HeartHandshake,
  Lock,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { api } from '../api/client';
import {
  HealthAssistantMessageDTO,
  HealthConversationSummaryDTO,
  LanguageCode,
} from '../types/api';
import { formatDateTime, MotionPage } from '../components/ui/DesignSystem';

const STARTER_PROMPTS: Record<LanguageCode, string[]> = {
  en: [
    'Hey',
    'I have a headache — what causes it and what helps?',
    'What is commonly used for a mild fever?',
    'What are safe hydration and daily wellness habits?',
  ],
  kn: [
    'ನಮಸ್ಕಾರ',
    'ನನಗೆ ಸೌಮ್ಯ ಜ್ವರ ಮತ್ತು ಆಯಾಸ ಇದೆ',
    'ತಲೆನೋವಿಗೆ ಸಾಮಾನ್ಯ ಆರೈಕೆ ಏನು?',
    'ಪ್ಯಾರಸಿಟಮಾಲ್ ಬಗ್ಗೆ ಸಾಮಾನ್ಯ ಮಾಹಿತಿ ನೀಡಿ',
  ],
  hi: [
    'नमस्ते',
    'मुझे हल्का बुखार और थकान है',
    'सिरदर्द के लिए सामान्य देखभाल क्या है?',
    'पैरासिटामोल के बारे में सामान्य जानकारी दें',
  ],
};

const MEDI_GREETING_FALLBACK: Record<LanguageCode, string> = {
  en: "Hey! 😊 How are you feeling today? Tell me what's bothering you — whether it's a fever, cold, cough, headache, or a question about a common medicine. I'm here to help calmly and clearly.",
  kn: 'ನಮಸ್ಕಾರ! 😊 ಇಂದು ನಿಮಗೆ ಹೇಗೆ ಅನಿಸುತ್ತಿದೆ? ಜ್ವರ, ಶೀತ, ಕೆಮ್ಮು, ತಲೆನೋವು ಅಥವಾ ಸಾಮಾನ್ಯ ಔಷಧಿಯ ಬಗ್ಗೆ ಕೇಳಿ — ನಾನು ಸಹಾಯ ಮಾಡಲು ಇಲ್ಲಿದ್ದೇನೆ.',
  hi: 'नमस्ते! 😊 आज आप कैसा महसूस कर रहे हैं? बुखार, सर्दी, खांसी, सिरदर्द या किसी सामान्य दवा के बारे में पूछें — मैं मदद के लिए यहाँ हूँ।',
};

export function HealthAssistantPage({
  language,
  onLanguageChange,
}: {
  language: LanguageCode;
  onLanguageChange: (lang: LanguageCode) => void;
}) {
  const [conversations, setConversations] = useState<HealthConversationSummaryDTO[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<HealthAssistantMessageDTO[]>([]);
  const [input, setInput] = useState('');
  const [usePersonalContext, setUsePersonalContext] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastDisclaimer, setLastDisclaimer] = useState<string | null>(null);

  const loadConversations = async () => {
    try {
      const list = await api.listHealthConversations();
      setConversations(list);
    } catch {
      // Initial empty conversation state
    }
  };

  useEffect(() => {
    void loadConversations();
  }, []);

  const openConversation = async (convId: string) => {
    setError(null);
    try {
      const detail = await api.getHealthConversation(convId);
      setActiveConvId(convId);
      setMessages(detail.messages);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load conversation.');
    }
  };

  const startNewChat = () => {
    setActiveConvId(null);
    setMessages([]);
    setLastDisclaimer(null);
    setError(null);
  };

  const sendMessage = async (textToSend?: string) => {
    const trimmed = (textToSend ?? input).trim();
    if (!trimmed) return;
    setError(null);
    setSending(true);
    if (!textToSend) setInput('');

    const optimisticUser: HealthAssistantMessageDTO = {
      id: `tmp-${Date.now()}`,
      sender_role: 'user',
      content: trimmed,
      language,
      intent: 'pending',
      detected_topic: null,
      is_emergency: false,
      used_personal_context: usePersonalContext,
      safety_check_passed: true,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUser]);

    try {
      const res = await api.chatWithHealthAssistant({
        message: trimmed,
        conversation_id: activeConvId,
        language,
        use_personal_context: usePersonalContext,
      });
      setActiveConvId(res.conversation_id);
      setLastDisclaimer(res.disclaimer);
      const detail = await api.getHealthConversation(res.conversation_id);
      setMessages(detail.messages);
      await loadConversations();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reach Medi right now.');
    } finally {
      setSending(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendMessage();
  };

  const handleDeleteConv = async (convId: string) => {
    setError(null);
    try {
      await api.deleteHealthConversation(convId);
      if (activeConvId === convId) startNewChat();
      await loadConversations();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete conversation.');
    }
  };

  return (
    <MotionPage>
      <div style={{ display: 'grid', gap: 18 }}>
        {/* Header Bar */}
        <div
          className="mg-card-dark"
          style={{
            padding: '18px 22px',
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
                width: 44,
                height: 44,
                borderRadius: 14,
                background: 'linear-gradient(135deg, #DCEFE8, #A9C8BC)',
                color: '#102C35',
                display: 'grid',
                placeItems: 'center',
                boxShadow: '0 8px 20px rgba(0, 0, 0, 0.25)',
              }}
            >
              <HeartHandshake size={23} />
            </div>
            <div>
              <h1 className="font-display" style={{ margin: 0, fontSize: '1.25rem', color: '#F4F1E8' }}>
                Medi – Your Health Assistant
              </h1>
              <div style={{ fontSize: '0.8rem', color: '#A9C8BC' }}>
                Calm everyday health education • Encrypted private chats • Emergency 112 detection
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {(['en', 'kn', 'hi'] as LanguageCode[]).map((code) => (
              <button
                key={code}
                type="button"
                className="mg-btn mg-btn-sm"
                style={{
                  background: language === code ? '#DCEFE8' : 'rgba(220, 239, 232, 0.12)',
                  color: language === code ? '#102C35' : '#F4F1E8',
                  borderColor: 'rgba(169, 200, 188, 0.3)',
                }}
                onClick={() => onLanguageChange(code)}
              >
                {code === 'en' ? 'English' : code === 'kn' ? 'ಕನ್ನಡ' : 'हिन्दी'}
              </button>
            ))}
            <button
              type="button"
              className="mg-btn mg-btn-sm"
              style={{ background: '#176B58', color: '#F4F1E8' }}
              onClick={startNewChat}
            >
              <Plus size={14} /> New Chat
            </button>
          </div>
        </div>

        {/* Workspace Split: Past Encrypted Chats + Chat Window */}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'minmax(230px, 275px) minmax(0, 1fr)',
            gap: 18,
          }}
          className="mg-grid-asym"
        >
          {/* Conversations List */}
          <div className="mg-card-ivory" style={{ padding: 16, display: 'grid', gap: 10, alignContent: 'start' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontWeight: 700, fontSize: '0.88rem', color: '#102C35' }}>Saved Chats</span>
              <span className="mg-badge mg-badge-teal">
                <Lock size={11} /> RLS
              </span>
            </div>

            {conversations.length === 0 ? (
              <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)', padding: '12px 4px' }}>
                Start chatting with Medi — conversations stay private and encrypted.
              </div>
            ) : (
              <div style={{ display: 'grid', gap: 8, maxHeight: 420, overflowY: 'auto' }}>
                {conversations.map((c) => (
                  <div
                    key={c.id}
                    onClick={() => void openConversation(c.id)}
                    style={{
                      padding: '10px 12px',
                      borderRadius: 12,
                      cursor: 'pointer',
                      background: activeConvId === c.id ? '#DCEFE8' : '#ffffff',
                      border: `1px solid ${activeConvId === c.id ? '#176B58' : 'rgba(23, 59, 55, 0.1)'}`,
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 8,
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div
                        style={{
                          fontWeight: 600,
                          fontSize: '0.84rem',
                          color: '#102C35',
                          whiteSpace: 'nowrap',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                        }}
                      >
                        {c.topic_label.replace(/_/g, ' ')}
                      </div>
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                        {c.language.toUpperCase()} • {c.message_count} msgs
                      </div>
                    </div>
                    <button
                      type="button"
                      aria-label="Delete conversation"
                      className="mg-btn mg-btn-ghost mg-btn-sm"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleDeleteConv(c.id);
                      }}
                    >
                      <Trash2 size={14} color="#BE123C" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* Personal Confirmed Context Toggle */}
            <label
              style={{
                marginTop: 6,
                padding: 10,
                borderRadius: 11,
                background: '#DCEFE8',
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                fontSize: '0.78rem',
                fontWeight: 600,
                color: '#102C35',
                cursor: 'pointer',
              }}
            >
              <input
                type="checkbox"
                checked={usePersonalContext}
                onChange={(e) => setUsePersonalContext(e.target.checked)}
              />
              Use confirmed lab history
            </label>
          </div>

          {/* Active Medi Chat Panel */}
          <div
            className="mg-card"
            style={{
              display: 'flex',
              flexDirection: 'column',
              minHeight: 540,
              background: '#ffffff',
              overflow: 'hidden',
            }}
          >
            {/* Scrollable Messages */}
            <div
              style={{
                flex: 1,
                padding: 20,
                overflowY: 'auto',
                display: 'grid',
                gap: 14,
                alignContent: 'start',
                background: 'linear-gradient(180deg, #F4F1E8 0%, #EAF6F1 100%)',
              }}
            >
              {/* Warm Opening Greeting Bubble if fresh */}
              {messages.length === 0 && (
                <div style={{ display: 'grid', gap: 14 }}>
                  <div
                    style={{
                      maxWidth: '82%',
                      padding: '14px 16px',
                      borderRadius: '18px 18px 18px 4px',
                      background: '#DCEFE8',
                      border: '1px solid rgba(23, 107, 88, 0.22)',
                      color: '#102C35',
                      fontSize: '0.94rem',
                      boxShadow: 'var(--shadow-card)',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: '0.8rem', color: '#176B58', marginBottom: 4 }}>
                      <Sparkles size={13} /> Medi
                    </div>
                    {MEDI_GREETING_FALLBACK[language]}
                  </div>

                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {STARTER_PROMPTS[language].map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        className="mg-btn mg-btn-secondary mg-btn-sm"
                        onClick={() => void sendMessage(prompt)}
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((msg) => {
                const isUser = msg.sender_role === 'user';
                return (
                  <div
                    key={msg.id}
                    style={{
                      display: 'flex',
                      justifyContent: isUser ? 'flex-end' : 'flex-start',
                    }}
                  >
                    <div
                      style={{
                        maxWidth: '82%',
                        padding: '13px 16px',
                        borderRadius: isUser ? '18px 18px 4px 18px' : '18px 18px 18px 4px',
                        background: isUser
                          ? 'linear-gradient(135deg, #164F48 0%, #176B58 100%)'
                          : msg.is_emergency
                            ? '#FFF1F2'
                            : '#ffffff',
                        color: isUser ? '#F4F1E8' : '#102C35',
                        border: isUser
                          ? 'none'
                          : msg.is_emergency
                            ? '1.5px solid #BE123C'
                            : '1px solid rgba(23, 59, 55, 0.14)',
                        boxShadow: 'var(--shadow-card)',
                        whiteSpace: 'pre-wrap',
                        fontSize: '0.92rem',
                      }}
                    >
                      {!isUser && (
                        <div
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 6,
                            fontSize: '0.76rem',
                            fontWeight: 700,
                            marginBottom: 6,
                            color: msg.is_emergency ? '#BE123C' : '#176B58',
                          }}
                        >
                          {msg.is_emergency ? <AlertTriangle size={14} /> : <ShieldCheck size={14} />}
                          {msg.is_emergency ? 'Urgent Safety Notice' : 'Medi'}
                        </div>
                      )}
                      <div>{msg.content}</div>
                      <div
                        style={{
                          fontSize: '0.7rem',
                          marginTop: 6,
                          opacity: isUser ? 0.78 : 0.6,
                          textAlign: isUser ? 'right' : 'left',
                        }}
                      >
                        {formatDateTime(msg.created_at)}
                      </div>
                    </div>
                  </div>
                );
              })}

              {sending && (
                <div
                  style={{
                    width: 'fit-content',
                    padding: '12px 16px',
                    borderRadius: '18px 18px 18px 4px',
                    background: '#DCEFE8',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 6,
                  }}
                >
                  <span style={{ fontSize: '0.8rem', fontWeight: 600, color: '#176B58', marginRight: 4 }}>Medi is typing</span>
                  <span className="mg-typing-dot" style={{ animationDelay: '0s' }} />
                  <span className="mg-typing-dot" style={{ animationDelay: '0.2s' }} />
                  <span className="mg-typing-dot" style={{ animationDelay: '0.4s' }} />
                </div>
              )}
            </div>

            {error && (
              <div style={{ padding: '10px 16px', background: 'var(--rose-soft)', color: 'var(--rose-600)', fontSize: '0.84rem' }}>
                {error}
              </div>
            )}

            {/* Composer */}
            <form
              onSubmit={handleSubmit}
              style={{
                padding: '14px 16px',
                borderTop: '1px solid rgba(23, 59, 55, 0.12)',
                background: '#F4F1E8',
                display: 'grid',
                gap: 8,
              }}
            >
              <div style={{ display: 'flex', gap: 10 }}>
                <input
                  className="mg-input"
                  aria-label="Ask Medi a health question"
                  placeholder="Tell Medi how you feel or ask about a common symptom or medicine..."
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  maxLength={950}
                  disabled={sending}
                />
                <button type="submit" disabled={sending || !input.trim()} className="mg-btn mg-btn-primary">
                  <Send size={16} /> Send
                </button>
              </div>
              <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                {lastDisclaimer || 'Educational guidance only — no prescriptions or dosages. Call 112 in India for emergencies.'}
              </div>
            </form>
          </div>
        </div>
      </div>
    </MotionPage>
  );
}
