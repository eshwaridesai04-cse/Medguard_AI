import { motion, useReducedMotion } from 'framer-motion';
import {
  Activity,
  ArrowRight,
  BookOpenText,
  BotMessageSquare,
  CheckCircle2,
  Database,
  FileSearch,
  FileUp,
  Globe,
  Lock,
  ShieldCheck,
} from 'lucide-react';
import { PageRoute, SystemHealthResponse } from '../types/api';
import { MedGuardBrand, MotionPage, TiltCard } from '../components/ui/DesignSystem';
import { HeroHealthScene } from '../components/three/HeroHealthScene';
import { useI18n } from '../i18n/translations';

export function LandingPage({
  onNavigate,
  systemHealth,
}: {
  onNavigate: (r: PageRoute) => void;
  systemHealth: SystemHealthResponse | null;
}) {
  const reduced = useReducedMotion();
  const { language, setLanguage, t } = useI18n();

  const features = [
    {
      icon: <FileSearch size={22} />,
      title: 'Report Verification',
      text: 'Detects duplicates, missing ranges, and inconsistencies using cryptographic & rule checks.',
    },
    {
      icon: <Activity size={22} />,
      title: 'Longitudinal Tracking',
      text: 'Visualizes confirmed lab trends across visits using each lab’s printed reference range.',
    },
    {
      icon: <BookOpenText size={22} />,
      title: 'Multilingual Clarity',
      text: 'Translates complex blood test terms into calm English, Kannada, and Hindi summaries.',
    },
    {
      icon: <BotMessageSquare size={22} />,
      title: 'Medi Health Assistant',
      text: 'Friendly symptom & wellness education with urgent 112 safety detection — zero prescriptions.',
    },
  ];

  const steps = [
    { num: '01', title: 'Upload Securely', desc: 'PDF, JPG, or PNG encrypted immediately with AES-256-GCM.' },
    { num: '02', title: 'Verify & Confirm', desc: 'OCR extracts tests; confirm uncertain values before tracking.' },
    { num: '03', title: 'Track & Understand', desc: 'Explore interactive graphs, translations, and consent controls.' },
  ];

  return (
    <MotionPage>
      <div style={{ minHeight: '100vh', background: 'var(--warm-ivory)' }}>
        {/* Deep Teal Sticky Navigation */}
        <header
          style={{
            position: 'sticky',
            top: 0,
            zIndex: 40,
            background: 'rgba(16, 44, 53, 0.94)',
            backdropFilter: 'blur(16px)',
            borderBottom: '1px solid rgba(169, 200, 188, 0.16)',
          }}
        >
          <div
            style={{
              maxWidth: 1260,
              margin: '0 auto',
              padding: '14px 24px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 16,
              flexWrap: 'wrap',
            }}
          >
            <MedGuardBrand dark compact />
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              {systemHealth && (
                <span
                  className="mg-badge"
                  style={{
                    background: 'rgba(220, 239, 232, 0.12)',
                    color: systemHealth.database.connected ? '#DCEFE8' : '#FDE68A',
                    border: '1px solid rgba(169, 200, 188, 0.25)',
                  }}
                >
                  <Database size={13} />
                  {systemHealth.database.connected ? 'Vault Online' : 'Check DB'}
                </span>
              )}
              <select
                aria-label="Language"
                value={language}
                onChange={(e) => setLanguage(e.target.value as 'en' | 'kn' | 'hi')}
                style={{
                  background: 'rgba(220,239,232,0.12)',
                  color: '#DCEFE8',
                  border: '1px solid rgba(169,200,188,0.28)',
                  borderRadius: 9,
                  padding: '6px 8px',
                  fontSize: '0.82rem',
                  fontWeight: 600,
                }}
              >
                <option value="en" style={{ color: '#102C35' }}>English</option>
                <option value="kn" style={{ color: '#102C35' }}>ಕನ್ನಡ</option>
                <option value="hi" style={{ color: '#102C35' }}>हिन्दी</option>
              </select>
              <button
                type="button"
                className="mg-btn mg-btn-ghost"
                style={{ color: '#DCEFE8' }}
                onClick={() => onNavigate('login')}
              >
                {t('login')}
              </button>
              <button
                type="button"
                className="mg-btn mg-btn-primary"
                onClick={() => onNavigate('register')}
              >
                {t('get_started')} <ArrowRight size={16} />
              </button>
            </div>
          </div>
        </header>

        {/* Midnight Teal 3D Hero Section */}
        <section
          style={{
            background: 'linear-gradient(145deg, #102C35 0%, #164F48 62%, #176B58 100%)',
            color: '#F4F1E8',
            padding: '54px 24px 72px',
            position: 'relative',
            overflow: 'hidden',
          }}
        >
          <div
            style={{
              maxWidth: 1260,
              margin: '0 auto',
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(310px, 1fr))',
              gap: 38,
              alignItems: 'center',
            }}
          >
            <motion.div
              initial={reduced ? false : { opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45 }}
            >
              <span
                className="mg-badge"
                style={{
                  background: 'rgba(220, 239, 232, 0.14)',
                  color: '#DCEFE8',
                  border: '1px solid rgba(169, 200, 188, 0.28)',
                  marginBottom: 18,
                }}
              >
                <ShieldCheck size={14} /> Privacy-First Patient Intelligence
              </span>

              <h1
                className="font-display"
                style={{
                  fontSize: 'clamp(2.1rem, 4.4vw, 3.45rem)',
                  lineHeight: 1.08,
                  margin: '0 0 18px',
                  fontWeight: 800,
                  color: '#F4F1E8',
                }}
              >
                Verify Reports. Track Trends. Own Your Data.
              </h1>

              <p
                style={{
                  fontSize: '1.08rem',
                  color: '#DCEFE8',
                  maxWidth: 530,
                  margin: '0 0 28px',
                }}
              >
                Understand lab results in English, Kannada, or Hindi with encrypted storage and patient-controlled consent.
              </p>

              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="mg-btn"
                  style={{
                    background: '#DCEFE8',
                    color: '#102C35',
                    padding: '13px 24px',
                    fontSize: '0.96rem',
                    fontWeight: 700,
                  }}
                  onClick={() => onNavigate('register')}
                >
                  Get Started <ArrowRight size={17} />
                </button>
                <button
                  type="button"
                  className="mg-btn"
                  style={{
                    background: 'rgba(16, 44, 53, 0.55)',
                    color: '#F4F1E8',
                    borderColor: 'rgba(220, 239, 232, 0.34)',
                    padding: '13px 22px',
                  }}
                  onClick={() => onNavigate('login')}
                >
                  Patient Login
                </button>
              </div>

              <div
                style={{
                  display: 'flex',
                  gap: 20,
                  flexWrap: 'wrap',
                  marginTop: 28,
                  color: '#A9C8BC',
                  fontSize: '0.84rem',
                  fontWeight: 600,
                }}
              >
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <Lock size={15} color="#DCEFE8" /> AES-256-GCM Encryption
                </span>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <CheckCircle2 size={15} color="#DCEFE8" /> PostgreSQL RLS
                </span>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <Globe size={15} color="#DCEFE8" /> EN / KN / HI
                </span>
              </div>
            </motion.div>

            {/* Real Interactive Three.js 3D Healthcare Shield */}
            <motion.div
              initial={reduced ? false : { opacity: 0, scale: 0.94 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: 0.55 }}
            >
              <HeroHealthScene />
            </motion.div>
          </div>
        </section>

        {/* Soft Mint Feature Cards */}
        <section style={{ maxWidth: 1260, margin: '0 auto', padding: '56px 24px 32px' }}>
          <div style={{ marginBottom: 26 }}>
            <div style={{ fontSize: '0.78rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.08em', color: '#176B58' }}>
              Core Capabilities
            </div>
            <h2 className="font-display" style={{ margin: '6px 0 0', fontSize: '1.8rem', color: '#102C35' }}>
              Built for calm clarity and strict privacy
            </h2>
          </div>

          <div className="mg-grid-4">
            {features.map((f) => (
              <TiltCard key={f.title} surface="mint" style={{ padding: 22 }}>
                <div
                  style={{
                    width: 44,
                    height: 44,
                    borderRadius: 13,
                    background: 'linear-gradient(135deg, #164F48, #176B58)',
                    color: '#DCEFE8',
                    display: 'grid',
                    placeItems: 'center',
                    marginBottom: 14,
                  }}
                >
                  {f.icon}
                </div>
                <h3 className="font-display" style={{ margin: '0 0 8px', fontSize: '1.05rem', color: '#102C35' }}>
                  {f.title}
                </h3>
                <p style={{ margin: 0, fontSize: '0.88rem', color: '#2F5651' }}>{f.text}</p>
              </TiltCard>
            ))}
          </div>
        </section>

        {/* Compact How It Works on Warm Ivory */}
        <section style={{ maxWidth: 1260, margin: '0 auto', padding: '24px 24px 48px' }}>
          <div className="mg-card-ivory" style={{ padding: '30px 28px', background: '#DCEFE8' }}>
            <h2 className="font-display" style={{ margin: '0 0 20px', fontSize: '1.45rem', color: '#102C35' }}>
              How MedGuard Works
            </h2>
            <div className="mg-grid-3">
              {steps.map((s) => (
                <div
                  key={s.num}
                  style={{
                    background: '#F4F1E8',
                    borderRadius: 16,
                    padding: 20,
                    border: '1px solid rgba(23, 59, 55, 0.1)',
                  }}
                >
                  <div
                    className="font-mono"
                    style={{ fontSize: '0.82rem', fontWeight: 700, color: '#176B58', marginBottom: 6 }}
                  >
                    STEP {s.num}
                  </div>
                  <div className="font-display" style={{ fontWeight: 700, fontSize: '1.02rem', color: '#102C35', marginBottom: 6 }}>
                    {s.title}
                  </div>
                  <div style={{ fontSize: '0.86rem', color: '#2F5651' }}>{s.desc}</div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Privacy & Security Banner */}
        <section style={{ maxWidth: 1260, margin: '0 auto', padding: '0 24px 56px' }}>
          <div
            className="mg-card-dark"
            style={{
              padding: '32px 28px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 24,
              flexWrap: 'wrap',
            }}
          >
            <div style={{ maxWidth: 680 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#A9C8BC', fontSize: '0.82rem', fontWeight: 700 }}>
                <Lock size={15} /> PATIENT-OWNED SECURITY
              </div>
              <h3 className="font-display" style={{ margin: '8px 0 8px', fontSize: '1.45rem', color: '#F4F1E8' }}>
                Row-Level Security & Revocable Family Consent
              </h3>
              <p style={{ margin: 0, color: '#DCEFE8', fontSize: '0.92rem' }}>
                Every report and conversation is encrypted at rest and isolated in PostgreSQL per patient session. Share read-only access when needed and revoke anytime.
              </p>
            </div>
            <button
              type="button"
              className="mg-btn"
              style={{ background: '#DCEFE8', color: '#102C35', fontWeight: 700, padding: '12px 22px' }}
              onClick={() => onNavigate('register')}
            >
              <FileUp size={17} /> Create Patient Vault
            </button>
          </div>
        </section>

        {/* Compact Footer */}
        <footer
          style={{
            background: '#102C35',
            color: '#A9C8BC',
            padding: '22px 24px',
            borderTop: '1px solid rgba(169, 200, 188, 0.16)',
          }}
        >
          <div
            style={{
              maxWidth: 1260,
              margin: '0 auto',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 12,
              flexWrap: 'wrap',
              fontSize: '0.82rem',
            }}
          >
            <span style={{ color: '#F4F1E8', fontWeight: 600 }}>MedGuard AI — Academic Prototype</span>
            <span>Educational support only — not a certified medical diagnostic or prescribing device.</span>
          </div>
        </footer>
      </div>
    </MotionPage>
  );
}
