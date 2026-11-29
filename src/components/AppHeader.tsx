import { Play } from 'lucide-react';
import type { TranslationBundle } from '../i18n/translations';
import type { Locale, ScreenId } from '../types/app';

interface AppHeaderProps {
  t: TranslationBundle;
  locale: Locale;
  onChangeLocale: (locale: Locale) => void;
  activeScreen: ScreenId;
  onNavigate: (screen: ScreenId) => void;
}

const LOCALES: { id: Locale; label: string }[] = [
  { id: 'ar', label: 'عربي' },
  { id: 'en', label: 'English' },
  { id: 'fr', label: 'Français' },
];

export function AppHeader({
  t,
  locale,
  onChangeLocale,
  activeScreen,
  onNavigate,
}: AppHeaderProps) {
  if (activeScreen === 'preload') {
    return null;
  }

  return (
    <header className="app-header">
      <div
        className="brand-cluster"
        role="button"
        tabIndex={0}
        style={{ cursor: activeScreen === 'processing' ? 'default' : 'pointer' }}
        onClick={() => {
          if (activeScreen !== 'processing') {
            onNavigate('upload');
          }
        }}
        onKeyDown={(e) => {
          if ((e.key === 'Enter' || e.key === ' ') && activeScreen !== 'processing') {
            onNavigate('upload');
          }
        }}
      >
        <div className="brand-mark" aria-hidden="true">
          <Play size={16} fill="currentColor" />
        </div>
        <div className="brand-text">
          <h1>{t.brandName}</h1>
          <span>Lamha</span>
        </div>
      </div>

      <div className="header-controls">
        <div className="lang-switcher" role="group" aria-label="Language">
          {LOCALES.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`lang-btn ${locale === item.id ? 'active' : ''}`}
              onClick={() => onChangeLocale(item.id)}
              aria-pressed={locale === item.id}
            >
              {item.label}
            </button>
          ))}
        </div>

        <button
          type="button"
          className={`header-link-btn ${activeScreen === 'upload' || activeScreen === 'review' ? 'active' : ''}`}
          onClick={() => onNavigate('upload')}
          disabled={activeScreen === 'processing'}
        >
          {t.screens.upload}
        </button>

        <button
          type="button"
          className={`header-link-btn ${activeScreen === 'developer' ? 'active' : ''}`}
          onClick={() => onNavigate(activeScreen === 'developer' ? 'upload' : 'developer')}
          disabled={activeScreen === 'processing'}
        >
          {t.header.devButton}
        </button>

      </div>
    </header>
  );
}
