import React, { ReactNode, useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  CopyCheck,
  FileSearch,
  HeartPulse,
  ShieldCheck,
  X,
} from 'lucide-react';

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return 'Not scheduled';
  try {
    return new Date(iso).toLocaleString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function MotionPage({ children }: { children: ReactNode }) {
  const reduced = useReducedMotion();
  return (
    <motion.div
      initial={reduced ? false : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      exit={reduced ? undefined : { opacity: 0, y: -8 }}
      transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.div>
  );
}

/** MedGuard AI V2 Logo Emblem with live heartbeat pulse */
export function MedGuardBrand({ dark = false, compact = false }: { dark?: boolean; compact?: boolean }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
      <div
        style={{
          width: compact ? 34 : 40,
          height: compact ? 34 : 40,
          borderRadius: 12,
          background: 'linear-gradient(135deg, #176B58 0%, #164F48 100%)',
          border: '1px solid rgba(220, 239, 232, 0.3)',
          display: 'grid',
          placeItems: 'center',
          boxShadow: '0 8px 18px -6px rgba(16, 44, 53, 0.45)',
          flexShrink: 0,
        }}
      >
        <HeartPulse size={compact ? 18 : 21} className="mg-heartbeat" color="#DCEFE8" />
      </div>
      <div>
        <div
          className="font-display"
          style={{
            fontWeight: 800,
            fontSize: compact ? '0.96rem' : '1.08rem',
            lineHeight: 1.1,
            color: dark ? '#F4F1E8' : '#102C35',
          }}
        >
          MedGuard AI
        </div>
        {!compact && (
          <div style={{ fontSize: '0.7rem', color: dark ? '#A9C8BC' : '#567973', marginTop: 2 }}>
            Verified Health Vault
          </div>
        )}
      </div>
    </div>
  );
}

/** Subtle 3D perspective card surface supporting warm ivory, soft mint, glass, or dark teal */
export function TiltCard({
  children,
  className = '',
  style,
  onClick,
  maxTilt = 5,
  surface = 'glass',
}: {
  children: ReactNode;
  className?: string;
  style?: React.CSSProperties;
  onClick?: () => void;
  maxTilt?: number;
  surface?: 'glass' | 'mint' | 'ivory' | 'dark';
}) {
  const reduced = useReducedMotion();
  const ref = useRef<HTMLDivElement | null>(null);
  const [transform, setTransform] = useState('rotateX(0deg) rotateY(0deg)');

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (reduced || !ref.current) return;
    const rect = ref.current.getBoundingClientRect();
    const px = (e.clientX - rect.left) / rect.width;
    const py = (e.clientY - rect.top) / rect.height;
    const rx = (0.5 - py) * (maxTilt * 2);
    const ry = (px - 0.5) * (maxTilt * 2);
    setTransform(`perspective(900px) rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg) translateZ(4px)`);
  };

  const resetTilt = () => {
    setTransform('perspective(900px) rotateX(0deg) rotateY(0deg) translateZ(0px)');
  };

  const surfaceCls =
    surface === 'mint'
      ? 'mg-card-mint'
      : surface === 'ivory'
        ? 'mg-card-ivory'
        : surface === 'dark'
          ? 'mg-card-dark'
          : 'mg-card';

  return (
    <div
      ref={ref}
      onClick={onClick}
      onMouseMove={handleMouseMove}
      onMouseLeave={resetTilt}
      className={`${surfaceCls} ${className}`}
      style={{
        ...style,
        cursor: onClick ? 'pointer' : style?.cursor,
        transform: reduced ? undefined : transform,
        transition: 'transform 0.18s ease-out, box-shadow 0.24s ease',
      }}
    >
      {children}
    </div>
  );
}

/** Smoothly counts real backend statistics. */
export function AnimatedCounter({ value }: { value: number }) {
  const reduced = useReducedMotion();
  const [display, setDisplay] = useState(reduced ? value : 0);

  useEffect(() => {
    if (reduced) {
      setDisplay(value);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const duration = 520;
    const from = display;
    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      setDisplay(Math.round(from + (value - from) * eased));
      if (progress < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, reduced]);

  return <>{display}</>;
}

export function VerificationBadge({ status }: { status: string }) {
  switch (status) {
    case 'VERIFIED_AGAINST_TRUSTED_SOURCE':
      return (
        <span className="mg-badge mg-badge-emerald">
          <ShieldCheck size={13} /> Verified Original
        </span>
      );
    case 'NO_ISSUE_DETECTED_IN_AVAILABLE_CHECKS':
      return (
        <span className="mg-badge mg-badge-teal">
          <CheckCircle2 size={13} /> Checks Clear
        </span>
      );
    case 'POSSIBLE_INCONSISTENCY':
      return (
        <span className="mg-badge mg-badge-rose">
          <AlertTriangle size={13} /> Needs Verification Review
        </span>
      );
    case 'DUPLICATE_DETECTED':
      return (
        <span className="mg-badge mg-badge-sky">
          <CopyCheck size={13} /> Duplicate Found
        </span>
      );
    case 'NEEDS_MANUAL_REVIEW':
      return (
        <span className="mg-badge mg-badge-amber">
          <FileSearch size={13} /> Confirm Readings
        </span>
      );
    default:
      return (
        <span className="mg-badge mg-badge-neutral">
          <Clock size={13} /> {status.replace(/_/g, ' ')}
        </span>
      );
  }
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div
      style={{
        textAlign: 'center',
        padding: '38px 22px',
        borderRadius: 18,
        border: '1px dashed rgba(23, 107, 88, 0.28)',
        background: 'rgba(220, 239, 232, 0.42)',
      }}
    >
      <div
        style={{
          width: 52,
          height: 52,
          borderRadius: 15,
          background: 'rgba(23, 107, 88, 0.14)',
          color: 'var(--deep-teal)',
          display: 'grid',
          placeItems: 'center',
          margin: '0 auto 12px',
        }}
      >
        {icon}
      </div>
      <h3 style={{ margin: '0 0 6px', fontSize: '1.05rem', color: 'var(--dark-text)' }}>{title}</h3>
      <p style={{ margin: '0 auto 16px', maxWidth: 420, color: 'var(--text-secondary)', fontSize: '0.88rem' }}>
        {description}
      </p>
      {action}
    </div>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
  maxWidth = 620,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  maxWidth?: number;
}) {
  const reduced = useReducedMotion();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          role="dialog"
          aria-modal="true"
          aria-label={title}
          initial={reduced ? { opacity: 1 } : { opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={reduced ? undefined : { opacity: 0 }}
          onClick={onClose}
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 80,
            background: 'rgba(16, 44, 53, 0.62)',
            backdropFilter: 'blur(6px)',
            display: 'grid',
            placeItems: 'center',
            padding: 16,
          }}
        >
          <motion.div
            initial={reduced ? false : { opacity: 0, scale: 0.96, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={reduced ? undefined : { opacity: 0, scale: 0.96, y: 10 }}
            transition={{ duration: 0.2 }}
            onClick={(e) => e.stopPropagation()}
            className="mg-card-ivory"
            style={{
              width: '100%',
              maxWidth,
              maxHeight: '88vh',
              overflowY: 'auto',
              padding: 24,
              background: '#F4F1E8',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
              <h3 style={{ margin: 0, fontSize: '1.1rem', color: 'var(--midnight-teal)' }}>{title}</h3>
              <button type="button" aria-label="Close modal" className="mg-btn mg-btn-ghost mg-btn-sm" onClick={onClose}>
                <X size={18} />
              </button>
            </div>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
