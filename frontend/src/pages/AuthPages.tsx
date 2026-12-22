import { FormEvent, useState } from 'react';
import { ArrowLeft, CheckCircle2, Eye, EyeOff, Loader2, Lock, ShieldCheck } from 'lucide-react';
import { api, ApiError } from '../api/client';
import { AuthTokenResponse, LanguageCode, PageRoute } from '../types/api';
import { MedGuardBrand, MotionPage } from '../components/ui/DesignSystem';

export function AuthPages({
  mode,
  onSwitchMode,
  onBackLanding,
  onAuthenticated,
}: {
  mode: 'login' | 'register';
  onSwitchMode: (next: 'login' | 'register') => void;
  onBackLanding: (r: PageRoute) => void;
  onAuthenticated: (auth: AuthTokenResponse) => void;
}) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [fullName, setFullName] = useState('');
  const [dob, setDob] = useState('');
  const [preferredLanguage, setPreferredLanguage] = useState<LanguageCode>('en');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const policyChecks = [
    { ok: password.length >= 8, label: '8+ chars' },
    { ok: /[A-Z]/.test(password), label: 'Uppercase' },
    { ok: /[a-z]/.test(password), label: 'Lowercase' },
    { ok: /\d/.test(password), label: 'Number' },
    { ok: /[^A-Za-z0-9\s]/.test(password), label: 'Symbol' },
  ];

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);

    const cleanedEmail = email.trim().toLowerCase();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanedEmail)) {
      setError('Please enter a valid email address.');
      return;
    }

    if (mode === 'register') {
      if (fullName.trim().length < 2) {
        setError('Please enter your full name (at least 2 characters).');
        return;
      }
      if (!policyChecks.every((c) => c.ok)) {
        setError('Please choose a stronger password meeting all 5 requirements below.');
        return;
      }
    }

    setSubmitting(true);
    try {
      const auth =
        mode === 'login'
          ? await api.login({ email: cleanedEmail, password })
          : await api.register({
              email: cleanedEmail,
              password,
              full_name: fullName.trim(),
              date_of_birth: dob ? dob : null,
              preferred_language: preferredLanguage,
            });
      if (mode === 'register') {
        setSuccessMsg('Account created securely! Opening your patient dashboard...');
      }
      onAuthenticated(auth);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409) {
          setError('This email is already registered. Please login instead.');
        } else if (err.status === 0 || err.status === 502 || err.status === 503 || err.status === 504) {
          setError('Cannot reach the MedGuard AI backend server. Ensure FastAPI is running on port 8000.');
        } else if (err.status >= 500) {
          setError(err.message || 'An unexpected server error occurred. Please try again in a moment.');
        } else {
          setError(err.message);
        }
      } else {
        setError(err instanceof Error ? err.message : 'Authentication failed.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <MotionPage>
      <div
        style={{
          minHeight: '100vh',
          display: 'grid',
          placeItems: 'center',
          padding: '28px 16px',
          background: 'linear-gradient(145deg, #102C35 0%, #164F48 48%, #F4F1E8 48%, #DCEFE8 100%)',
        }}
      >
        <div
          style={{
            width: '100%',
            maxWidth: 960,
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(310px, 1fr))',
            borderRadius: 26,
            overflow: 'hidden',
            boxShadow: 'var(--shadow-dark)',
            border: '1px solid rgba(23, 59, 55, 0.16)',
            background: '#F4F1E8',
          }}
        >
          {/* Left Deep Teal Panel */}
          <div
            style={{
              background: 'linear-gradient(160deg, #102C35 0%, #164F48 75%, #176B58 100%)',
              color: '#F4F1E8',
              padding: '36px 32px',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
              gap: 28,
            }}
          >
            <div>
              <button
                type="button"
                className="mg-btn mg-btn-ghost mg-btn-sm"
                onClick={() => onBackLanding('landing')}
                style={{ color: '#A9C8BC', paddingLeft: 0, marginBottom: 22 }}
              >
                <ArrowLeft size={15} /> Back to Home
              </button>

              <MedGuardBrand dark />

              <h1 className="font-display" style={{ margin: '26px 0 12px', fontSize: '1.8rem', lineHeight: 1.18 }}>
                {mode === 'login' ? 'Sign in to your private health vault' : 'Create your encrypted MedGuard account'}
              </h1>
              <p style={{ margin: 0, color: '#DCEFE8', fontSize: '0.92rem' }}>
                Verify lab reports, view clear explanations in English, Kannada, or Hindi, and track biomarkers over time.
              </p>
            </div>

            <div
              className="mg-glass-dark"
              style={{ padding: 16, display: 'grid', gap: 10, fontSize: '0.84rem', color: '#DCEFE8' }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600 }}>
                <ShieldCheck size={16} color="#6EE7B7" /> Argon2id & Session-Scoped JWT
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600 }}>
                <Lock size={16} color="#6EE7B7" /> AES-256-GCM File Encryption + RLS
              </div>
            </div>
          </div>

          {/* Right Form Panel */}
          <div style={{ padding: '36px 32px', background: '#F4F1E8' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 22 }}>
              <h2 className="font-display" style={{ margin: 0, fontSize: '1.4rem', color: '#102C35' }}>
                {mode === 'login' ? 'Patient Login' : 'Register'}
              </h2>
              <button
                type="button"
                className="mg-btn mg-btn-secondary mg-btn-sm"
                onClick={() => {
                  setError(null);
                  onSwitchMode(mode === 'login' ? 'register' : 'login');
                }}
              >
                {mode === 'login' ? 'Create Account' : 'Have an account? Login'}
              </button>
            </div>

            {successMsg && (
              <div
                role="status"
                style={{
                  marginBottom: 16,
                  padding: '11px 14px',
                  borderRadius: 12,
                  background: 'var(--emerald-soft)',
                  border: '1px solid rgba(23, 107, 88, 0.3)',
                  color: 'var(--deep-teal)',
                  fontSize: '0.88rem',
                  fontWeight: 600,
                }}
              >
                {successMsg}
              </div>
            )}

            {error && (
              <div
                role="alert"
                style={{
                  marginBottom: 16,
                  padding: '11px 14px',
                  borderRadius: 12,
                  background: 'var(--rose-soft)',
                  border: '1px solid rgba(190, 18, 60, 0.28)',
                  color: 'var(--rose-600)',
                  fontSize: '0.88rem',
                  fontWeight: 500,
                }}
              >
                {error}
              </div>
            )}

            <form onSubmit={(e) => void handleSubmit(e)} style={{ display: 'grid', gap: 15 }}>
              {mode === 'register' && (
                <div>
                  <label className="mg-label" htmlFor="mg-full-name">Full Name</label>
                  <input
                    id="mg-full-name"
                    className="mg-input"
                    required
                    placeholder="e.g., Asha Kulkarni"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                  />
                </div>
              )}

              <div>
                <label className="mg-label" htmlFor="mg-email">Email Address</label>
                <input
                  id="mg-email"
                  type="email"
                  className="mg-input"
                  required
                  placeholder="patient@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>

              <div>
                <label className="mg-label" htmlFor="mg-password">Password</label>
                <div style={{ position: 'relative' }}>
                  <input
                    id="mg-password"
                    type={showPassword ? 'text' : 'password'}
                    className="mg-input"
                    required
                    placeholder={mode === 'login' ? 'Enter your password' : 'Create a strong password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    style={{ paddingRight: 42 }}
                  />
                  <button
                    type="button"
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    onClick={() => setShowPassword((v) => !v)}
                    style={{
                      position: 'absolute',
                      right: 10,
                      top: '50%',
                      transform: 'translateY(-50%)',
                      border: 'none',
                      background: 'transparent',
                      cursor: 'pointer',
                      color: 'var(--text-muted)',
                    }}
                  >
                    {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                  </button>
                </div>

                {mode === 'register' && (
                  <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {policyChecks.map((c) => (
                      <span
                        key={c.label}
                        className={`mg-badge ${c.ok ? 'mg-badge-emerald' : 'mg-badge-neutral'}`}
                        style={{ fontSize: '0.73rem' }}
                      >
                        <CheckCircle2 size={12} /> {c.label}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              {mode === 'register' && (
                <div className="mg-grid-2">
                  <div>
                    <label className="mg-label" htmlFor="mg-dob">Date of Birth (Optional)</label>
                    <input
                      id="mg-dob"
                      type="date"
                      className="mg-input"
                      value={dob}
                      onChange={(e) => setDob(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mg-label" htmlFor="mg-pref-lang">Preferred Language</label>
                    <select
                      id="mg-pref-lang"
                      className="mg-select"
                      value={preferredLanguage}
                      onChange={(e) => setPreferredLanguage(e.target.value as LanguageCode)}
                    >
                      <option value="en">English (en)</option>
                      <option value="kn">ಕನ್ನಡ (kn)</option>
                      <option value="hi">हिन्दी (hi)</option>
                    </select>
                  </div>
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="mg-btn mg-btn-primary"
                style={{ width: '100%', padding: '12px 18px', marginTop: 4 }}
              >
                {submitting ? (
                  <>
                    <Loader2 size={17} style={{ animation: 'spin 1s linear infinite' }} />
                    {mode === 'login' ? 'Signing in...' : 'Creating vault...'}
                  </>
                ) : mode === 'login' ? (
                  'Login to Vault'
                ) : (
                  'Create Account'
                )}
              </button>
            </form>
          </div>
        </div>
      </div>
    </MotionPage>
  );
}
