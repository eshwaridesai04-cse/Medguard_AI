import { ReactNode, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  Activity,
  BookOpenText,
  BotMessageSquare,
  FileText,
  FileUp,
  Globe,
  LayoutDashboard,
  Lock,
  LogOut,
  Menu,
  ShieldCheck,
  UserCog,
  X,
} from 'lucide-react';
import { MedGuardBrand } from '../ui/DesignSystem';
import { TranslationKey, useI18n } from '../../i18n/translations';
import { LanguageCode, PageRoute, PatientProfile, UserPublic } from '../../types/api';

interface NavEntry {
  route: PageRoute;
  labelKey: TranslationKey;
  icon: ReactNode;
}

const NAV_ENTRIES: NavEntry[] = [
  { route: 'dashboard', labelKey: 'nav_dashboard', icon: <LayoutDashboard size={18} /> },
  { route: 'reports', labelKey: 'nav_reports', icon: <FileText size={18} /> },
  { route: 'upload', labelKey: 'nav_upload', icon: <FileUp size={18} /> },
  { route: 'verification', labelKey: 'nav_verification', icon: <ShieldCheck size={18} /> },
  { route: 'explanation', labelKey: 'nav_explanation', icon: <BookOpenText size={18} /> },
  { route: 'tracking', labelKey: 'nav_tracking', icon: <Activity size={18} /> },
  { route: 'assistant', labelKey: 'nav_assistant', icon: <BotMessageSquare size={18} /> },
  { route: 'privacy', labelKey: 'nav_privacy', icon: <Lock size={18} /> },
  { route: 'profile', labelKey: 'nav_profile', icon: <UserCog size={18} /> },
];

export function AppShell({
  route,
  onNavigate,
  user,
  profile,
  language,
  onLanguageChange,
  onLogout,
  children,
}: {
  route: PageRoute;
  onNavigate: (r: PageRoute) => void;
  user: UserPublic;
  profile: PatientProfile | null;
  language: LanguageCode;
  onLanguageChange: (lang: LanguageCode) => void;
  onLogout: () => void;
  children: ReactNode;
}) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const reduced = useReducedMotion();
  const { t } = useI18n();

  const currentNav = NAV_ENTRIES.find((n) => n.route === route) || NAV_ENTRIES[0];

  const handleSelect = (target: PageRoute) => {
    onNavigate(target);
    setDrawerOpen(false);
  };

  const sidebarContent = (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      {/* Brand Header */}
      <div
        onClick={() => handleSelect('dashboard')}
        style={{
          padding: '4px 8px 18px',
          borderBottom: '1px solid rgba(169, 200, 188, 0.16)',
          marginBottom: 14,
          cursor: 'pointer',
        }}
      >
        <MedGuardBrand dark />
      </div>

      {/* Nav Items */}
      <nav aria-label="Primary Navigation" style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 4 }}>
        {NAV_ENTRIES.map((item) => (
          <button
            key={item.route}
            type="button"
            className={`mg-nav-item ${route === item.route ? 'active' : ''}`}
            onClick={() => handleSelect(item.route)}
          >
            <span style={{ display: 'inline-flex', color: route === item.route ? '#DCEFE8' : undefined }}>
              {item.icon}
            </span>
            <span>{t(item.labelKey)}</span>
          </button>
        ))}
      </nav>

      {/* Bottom Security Card & Logout */}
      <div style={{ paddingTop: 14, borderTop: '1px solid rgba(255,255,255,0.08)', display: 'grid', gap: 10 }}>
        <div
          style={{
            padding: '10px 12px',
            borderRadius: 12,
            background: 'rgba(220, 239, 232, 0.1)',
            border: '1px solid rgba(169, 200, 188, 0.24)',
            fontSize: '0.76rem',
            color: '#DCEFE8',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600, color: '#DCEFE8' }}>
            <Lock size={13} /> {t('private_protected')}
          </div>
          <div style={{ marginTop: 3, fontSize: '0.72rem', color: '#A9C8BC' }}>
            {t('app_workspace')}
          </div>
        </div>

        <button
          type="button"
          className="mg-nav-item"
          onClick={onLogout}
          style={{ color: '#fda4af', background: 'rgba(225, 29, 72, 0.12)' }}
        >
          <LogOut size={17} />
          <span>{t('logout')}</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="mg-shell">
      {/* Desktop Sidebar */}
      <aside className="mg-sidebar mg-sidebar-desktop">{sidebarContent}</aside>

      {/* Mobile Drawer */}
      <AnimatePresence>
        {drawerOpen && (
          <motion.div
            initial={reduced ? { opacity: 1 } : { opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={reduced ? undefined : { opacity: 0 }}
            onClick={() => setDrawerOpen(false)}
            style={{
              position: 'fixed',
              inset: 0,
              zIndex: 60,
              background: 'rgba(9, 21, 38, 0.6)',
              backdropFilter: 'blur(4px)',
              display: 'flex',
            }}
          >
            <motion.aside
              initial={reduced ? false : { x: -270 }}
              animate={{ x: 0 }}
              exit={reduced ? undefined : { x: -270 }}
              transition={{ duration: 0.22 }}
              onClick={(e) => e.stopPropagation()}
              className="mg-sidebar"
              style={{ position: 'relative', height: '100%' }}
            >
              <button
                type="button"
                aria-label="Close menu"
                onClick={() => setDrawerOpen(false)}
                style={{
                  position: 'absolute',
                  top: 16,
                  right: 12,
                  background: 'transparent',
                  border: 'none',
                  color: '#cbd5e1',
                  cursor: 'pointer',
                }}
              >
                <X size={20} />
              </button>
              {sidebarContent}
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Main Content Column */}
      <div className="mg-main-wrap">
        <header className="mg-topbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <button
              type="button"
              aria-label="Open navigation menu"
              className="mg-btn mg-btn-secondary mg-btn-sm mg-mobile-only"
              onClick={() => setDrawerOpen(true)}
            >
              <Menu size={18} />
            </button>
            <div>
              <div style={{ fontSize: '0.72rem', textTransform: 'uppercase', letterSpacing: '0.07em', color: 'var(--teal-600)', fontWeight: 700 }}>
                {t('app_workspace')}
              </div>
              <div className="font-display" style={{ fontSize: '1.08rem', fontWeight: 700 }}>
                {t(currentNav.labelKey)}
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <div
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                background: '#DCEFE8',
                border: '1px solid rgba(23, 59, 55, 0.16)',
                borderRadius: 10,
                padding: '4px 10px',
              }}
            >
              <Globe size={15} color="#176B58" />
              <select
                aria-label="Preferred Language"
                value={language}
                onChange={(e) => onLanguageChange(e.target.value as LanguageCode)}
                style={{
                  border: 'none',
                  background: 'transparent',
                  fontSize: '0.84rem',
                  fontWeight: 600,
                  cursor: 'pointer',
                  outline: 'none',
                  color: 'var(--text-primary)',
                }}
              >
                <option value="en">English (en)</option>
                <option value="kn">ಕನ್ನಡ (kn)</option>
                <option value="hi">हिन्दी (hi)</option>
              </select>
            </div>

            <button
              type="button"
              onClick={() => onNavigate('profile')}
              className="mg-btn mg-btn-secondary mg-btn-sm"
              title="Open Profile & Settings"
              style={{ borderRadius: 999, padding: '5px 12px 5px 6px' }}
            >
              <span
                style={{
                  width: 26,
                  height: 26,
                  borderRadius: 999,
                  background: 'linear-gradient(135deg, #176B58, #164F48)',
                  color: '#F4F1E8',
                  display: 'grid',
                  placeItems: 'center',
                  fontSize: '0.76rem',
                  fontWeight: 700,
                }}
              >
                {(profile?.full_name || user.email).charAt(0).toUpperCase()}
              </span>
              <span style={{ maxWidth: 150, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {profile?.full_name || user.email}
              </span>
            </button>
          </div>
        </header>

        <main className="mg-content">{children}</main>
      </div>
    </div>
  );
}
