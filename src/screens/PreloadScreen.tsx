import { Play } from 'lucide-react';
import type { TranslationBundle } from '../i18n/translations';

interface PreloadScreenProps {
  t: TranslationBundle;
  onContinue: () => void;
}

export function PreloadScreen({ t }: PreloadScreenProps) {
  return (
    <div className="centered-stage">
      <div className="preload-minimal">
        <div className="preload-logo-box" aria-hidden="true">
          <Play size={26} fill="currentColor" />
        </div>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
          <h2 style={{ margin: 0, fontSize: 28, fontWeight: 800 }}>{t.brandName}</h2>
          <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>Lamha</span>
        </div>
        <div className="preload-bar-track" role="progressbar" aria-label={t.preload.title}>
          <div className="preload-bar-fill" />
        </div>
        <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--text-primary)' }}>
          {t.preload.title}
        </div>
        <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{t.preload.subtitle}</div>
      </div>
    </div>
  );
}
