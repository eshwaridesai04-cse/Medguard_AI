import { useEffect, useState } from 'react';
import { AnimatePresence } from 'framer-motion';
import {
  api,
  getStoredToken,
  registerUnauthorizedHandler,
  setStoredToken,
} from './api/client';
import { AppShell } from './components/layout/AppShell';
import { getStoredLanguage, I18nProvider, setStoredLanguage } from './i18n/translations';
import {
  AuthTokenResponse,
  LanguageCode,
  PageRoute,
  PatientProfile,
  SystemHealthResponse,
  UserPublic,
} from './types/api';
import { LandingPage } from './pages/LandingPage';
import { AuthPages } from './pages/AuthPages';
import { DashboardPage } from './pages/DashboardPage';
import { ReportsPage } from './pages/ReportsPage';
import { UploadReportPage } from './pages/UploadReportPage';
import { VerificationPage } from './pages/VerificationPage';
import { ExplanationPage } from './pages/ExplanationPage';
import { TrackingPage } from './pages/TrackingPage';
import { PrivacyPage } from './pages/PrivacyPage';
import { HealthAssistantPage } from './pages/HealthAssistantPage';
import { ProfilePage } from './pages/ProfilePage';

export function App() {
  const [user, setUser] = useState<UserPublic | null>(null);
  const [profile, setProfile] = useState<PatientProfile | null>(null);
  const [route, setRoute] = useState<PageRoute>('landing');
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [language, setLanguage] = useState<LanguageCode>(() => getStoredLanguage());
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);
  const [systemHealth, setSystemHealth] = useState<SystemHealthResponse | null>(null);

  useEffect(() => {
    registerUnauthorizedHandler(() => {
      setStoredToken(null);
      setUser(null);
      setProfile(null);
      setRoute('login');
    });
    return () => registerUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    api.getHealth().then(setSystemHealth).catch(() => {});
    const token = getStoredToken();
    if (!token) {
      setCheckingAuth(false);
      return;
    }
    api
      .me()
      .then((res) => {
        setUser(res.user);
        setProfile(res.profile);
        const savedLang = res.profile.preferred_language || getStoredLanguage();
        setLanguage(savedLang);
        setStoredLanguage(savedLang);
        setRoute('dashboard');
      })
      .catch(() => {
        setStoredToken(null);
        setRoute('landing');
      })
      .finally(() => setCheckingAuth(false));
  }, []);

  const handleAuthenticated = (auth: AuthTokenResponse) => {
    setStoredToken(auth.access_token);
    setUser(auth.user);
    setProfile(auth.profile);
    if (auth.profile?.preferred_language) {
      setLanguage(auth.profile.preferred_language);
      setStoredLanguage(auth.profile.preferred_language);
    }
    setRoute('dashboard');
  };

  const handleLogout = async () => {
    try {
      await api.logout();
    } catch {
      // Clear local JWT even if network request fails
    }
    setStoredToken(null);
    setUser(null);
    setProfile(null);
    setSelectedReportId(null);
    setRoute('landing');
  };

  const handleLanguageChange = async (nextLang: LanguageCode) => {
    setLanguage(nextLang);
    setStoredLanguage(nextLang);
    if (!user) return;
    try {
      const updated = await api.updateMe({ preferred_language: nextLang });
      setProfile(updated.profile);
    } catch {
      // Preserve immediate UI switch
    }
  };

  const handleSelectReportAndGo = (reportId: string, targetRoute: PageRoute) => {
    setSelectedReportId(reportId);
    setRoute(targetRoute);
  };

  return (
    <I18nProvider language={language} setLanguage={(l) => void handleLanguageChange(l)}>
      <div className="ambient-backdrop" aria-hidden="true" />
      {checkingAuth ? (
        <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', position: 'relative', zIndex: 1 }}>
          <div className="mg-card" style={{ padding: '24px 32px', fontWeight: 600 }}>
            Verifying encrypted patient session...
          </div>
        </div>
      ) : !user ? (
        <AnimatePresence mode="wait">
          {route === 'login' || route === 'register' ? (
            <AuthPages
              key={route}
              mode={route}
              onSwitchMode={(m) => setRoute(m)}
              onBackLanding={(r) => setRoute(r)}
              onAuthenticated={handleAuthenticated}
            />
          ) : (
            <LandingPage key="landing" onNavigate={setRoute} systemHealth={systemHealth} />
          )}
        </AnimatePresence>
      ) : (
        <AppShell
          route={route}
          onNavigate={setRoute}
          user={user}
          profile={profile}
          language={language}
          onLanguageChange={(l) => void handleLanguageChange(l)}
          onLogout={() => void handleLogout()}
        >
          <AnimatePresence mode="wait">
            {route === 'dashboard' && (
              <DashboardPage
                key="dashboard"
                user={user}
                profile={profile}
                onNavigate={setRoute}
                onSelectReport={handleSelectReportAndGo}
              />
            )}
            {route === 'reports' && (
              <ReportsPage key="reports" onNavigate={setRoute} onSelectReport={handleSelectReportAndGo} />
            )}
            {route === 'upload' && (
              <UploadReportPage key="upload" onSelectReport={handleSelectReportAndGo} />
            )}
            {route === 'verification' && (
              <VerificationPage
                key="verification"
                selectedReportId={selectedReportId}
                onSelectReportId={setSelectedReportId}
                onNavigate={setRoute}
              />
            )}
            {route === 'explanation' && (
              <ExplanationPage
                key="explanation"
                selectedReportId={selectedReportId}
                onSelectReportId={setSelectedReportId}
                language={language}
                onLanguageChange={(l) => void handleLanguageChange(l)}
                onNavigate={setRoute}
              />
            )}
            {route === 'tracking' && <TrackingPage key="tracking" onNavigate={setRoute} />}
            {route === 'privacy' && <PrivacyPage key="privacy" />}
            {route === 'assistant' && (
              <HealthAssistantPage
                key="assistant"
                language={language}
                onLanguageChange={(l) => void handleLanguageChange(l)}
              />
            )}
            {route === 'profile' && (
              <ProfilePage key="profile" user={user} profile={profile} onProfileUpdated={setProfile} />
            )}
          </AnimatePresence>
        </AppShell>
      )}
    </I18nProvider>
  );
}

export default App;
