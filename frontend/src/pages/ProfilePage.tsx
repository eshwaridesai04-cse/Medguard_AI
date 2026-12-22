import { FormEvent, useState } from 'react';
import { CheckCircle2, Loader2, UserCog } from 'lucide-react';
import { api } from '../api/client';
import {
  LanguageCode,
  PatientProfile,
  UserPublic,
} from '../types/api';
import { MotionPage } from '../components/ui/DesignSystem';
import { useI18n } from '../i18n/translations';

export function ProfilePage({
  user,
  profile,
  onProfileUpdated,
}: {
  user: UserPublic;
  profile: PatientProfile | null;
  onProfileUpdated: (p: PatientProfile) => void;
}) {
  const { t, setLanguage } = useI18n();
  const [fullName, setFullName] = useState(profile?.full_name || '');
  const [dob, setDob] = useState(profile?.date_of_birth || '');
  const [gender, setGender] = useState(profile?.gender || '');
  const [preferredLanguage, setPreferredLanguage] = useState<LanguageCode>(profile?.preferred_language || 'en');
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSavedMsg(null);
    try {
      const res = await api.updateMe({
        full_name: fullName.trim(),
        date_of_birth: dob ? dob : null,
        gender: gender ? gender.trim() : null,
        preferred_language: preferredLanguage,
      });
      onProfileUpdated(res.profile);
      setLanguage(preferredLanguage);
      setSavedMsg(t('prof_saved'));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update profile.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <MotionPage>
      <div style={{ display: 'grid', gap: 20 }}>
        <div className="mg-card-solid">
          <h1 className="font-display" style={{ margin: 0, fontSize: '1.45rem', display: 'flex', alignItems: 'center', gap: 8 }}>
            <UserCog size={22} color="#176B58" /> {t('prof_title')}
          </h1>
          <p style={{ margin: '4px 0 0', color: 'var(--text-secondary)', fontSize: '0.88rem' }}>
            {t('prof_subtitle')}
          </p>
        </div>

        <div style={{ maxWidth: 680 }}>
          <div className="mg-card">
            <h2 style={{ margin: '0 0 14px', fontSize: '1.1rem' }}>{t('prof_personal')}</h2>

            {savedMsg && (
              <div style={{ padding: '10px 14px', borderRadius: 11, background: 'var(--emerald-soft)', color: 'var(--emerald-600)', marginBottom: 14, display: 'flex', gap: 8, alignItems: 'center', fontWeight: 600, fontSize: '0.88rem' }}>
                <CheckCircle2 size={16} /> {savedMsg}
              </div>
            )}
            {error && (
              <div role="alert" style={{ padding: '10px 14px', borderRadius: 11, background: 'var(--rose-soft)', color: 'var(--rose-600)', marginBottom: 14, fontSize: '0.88rem' }}>
                {error}
              </div>
            )}

            <form onSubmit={handleSave} style={{ display: 'grid', gap: 14 }}>
              <div>
                <label className="mg-label" htmlFor="prof-email">Account Email (Read-Only)</label>
                <input id="prof-email" className="mg-input" value={user.email} disabled />
              </div>

              <div>
                <label className="mg-label" htmlFor="prof-name">Full Name</label>
                <input
                  id="prof-name"
                  className="mg-input"
                  required
                  minLength={2}
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                />
              </div>

              <div className="mg-grid-2" style={{ gap: 12 }}>
                <div>
                  <label className="mg-label" htmlFor="prof-dob">Date of Birth</label>
                  <input id="prof-dob" type="date" className="mg-input" value={dob} onChange={(e) => setDob(e.target.value)} />
                </div>
                <div>
                  <label className="mg-label" htmlFor="prof-gender">Gender (Optional)</label>
                  <select id="prof-gender" className="mg-select" value={gender} onChange={(e) => setGender(e.target.value)}>
                    <option value="">Prefer not to specify</option>
                    <option value="female">Female</option>
                    <option value="male">Male</option>
                    <option value="other">Other</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="mg-label" htmlFor="prof-lang">Default Explanation & Assistant Language</label>
                <select
                  id="prof-lang"
                  className="mg-select"
                  value={preferredLanguage}
                  onChange={(e) => setPreferredLanguage(e.target.value as LanguageCode)}
                >
                  <option value="en">English (en)</option>
                  <option value="kn">ಕನ್ನಡ (Kannada)</option>
                  <option value="hi">हिन्दी (Hindi)</option>
                </select>
              </div>

              <button type="submit" disabled={saving} className="mg-btn mg-btn-primary">
                {saving && <Loader2 size={16} style={{ animation: 'spin 1s linear infinite' }} />}
                {saving ? t('prof_saving') : t('prof_save_btn')}
              </button>
            </form>
          </div>
        </div>
      </div>
    </MotionPage>
  );
}
