import { CheckCircle2, ExternalLink, FolderOpen, KeyRound, MessageCircle, XCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { TranslationBundle } from '../i18n/translations';
import type { AppInfo } from '../types/electron';
import { openWhatsAppContact } from '../utils/whatsapp';

const OPENAI_KEYS_URL = 'https://platform.openai.com/api-keys';

interface DeveloperScreenProps {
  t: TranslationBundle;
  appInfo: AppInfo | null;
  onRefreshAppInfo: () => void;
}

export function DeveloperScreen({ t, appInfo, onRefreshAppInfo }: DeveloperScreenProps) {
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null);

  const hasKey = appInfo?.hasOpenaiApiKey ?? false;

  useEffect(() => {
    setApiKeyInput('');
  }, [appInfo?.hasOpenaiApiKey]);

  async function handleSave(): Promise<void> {
    if (!window.lamha || !apiKeyInput.trim()) return;
    setSaving(true);
    setNotice(null);
    const res = await window.lamha.saveSettings({
      openaiApiKey: apiKeyInput.trim(),
      crashReportingOptIn: appInfo?.crashReportingOptIn ?? false,
    });
    setSaving(false);
    if (res.ok) {
      setApiKeyInput('');
      setNotice({ kind: 'ok', text: t.developer.savedNotice });
      onRefreshAppInfo();
    } else {
      setNotice({
        kind: 'error',
        text:
          res.code === 'INVALID_OPENAI_KEY'
            ? t.developer.invalidKeyError
            : t.developer.saveFailedError,
      });
    }
  }

  async function handleRemove(): Promise<void> {
    if (!window.lamha) return;
    setSaving(true);
    setNotice(null);
    const res = await window.lamha.saveSettings({ clearOpenaiApiKey: true });
    setSaving(false);
    if (res.ok) {
      setNotice({ kind: 'ok', text: t.developer.keyRemovedNotice });
      onRefreshAppInfo();
    } else {
      setNotice({ kind: 'error', text: t.developer.saveFailedError });
    }
  }

  function openKeyPage(): void {
    void window.lamha?.openExternal(OPENAI_KEYS_URL);
  }

  return (
    <>
      <div className="screen-header">
        <h2>{t.developer.heading}</h2>
      </div>

      {/* Transcription mode + own key */}
      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div style={{ fontSize: 15, fontWeight: 800 }}>{t.developer.modeTitle}</div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 13 }}>
          {hasKey ? (
            <CheckCircle2 size={18} color="var(--accent)" />
          ) : (
            <XCircle size={18} color="var(--text-muted)" />
          )}
          <div>
            <div style={{ fontWeight: 700 }}>
              {hasKey ? t.developer.apiKeyActive : t.developer.keyMissing}
            </div>
            {hasKey && appInfo?.openaiKeyHint && (
              <div dir="ltr" style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                {appInfo.openaiKeyHint}
              </div>
            )}
          </div>
        </div>

        {appInfo?.localAsrAvailable && (
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8, fontSize: 12.5, color: 'var(--accent)', lineHeight: 1.7 }}>
            <CheckCircle2 size={16} style={{ flexShrink: 0, marginTop: 2 }} />
            <span>{t.developer.localModeNotice}</span>
          </div>
        )}

        <p style={{ margin: 0, fontSize: 12.5, lineHeight: 1.8, color: 'var(--text-secondary)' }}>
          {t.developer.costNote}
        </p>

        <div className="field-group">
          <label className="field-label" htmlFor="settings-openai-key">
            <KeyRound size={14} style={{ verticalAlign: 'middle', marginInlineEnd: 6 }} />
            {t.developer.apiKeyLabel}
          </label>
          <input
            id="settings-openai-key"
            type="password"
            dir="ltr"
            className="input-field"
            placeholder={hasKey ? appInfo?.openaiKeyHint || t.developer.apiKeyPlaceholder : t.developer.apiKeyPlaceholder}
            value={apiKeyInput}
            autoComplete="off"
            spellCheck={false}
            onChange={(e) => {
              setApiKeyInput(e.target.value);
              setNotice(null);
            }}
          />
          <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>{t.developer.apiKeyHint}</span>
        </div>

        <div className="row-actions" style={{ alignItems: 'center' }}>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={saving || !apiKeyInput.trim()}
            onClick={() => void handleSave()}
          >
            {t.developer.saveButton}
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={openKeyPage}
          >
            <ExternalLink size={13} />
            <span>{t.developer.getKeyButton}</span>
          </button>
          {hasKey && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={saving}
              onClick={() => void handleRemove()}
            >
              {t.developer.removeKeyButton}
            </button>
          )}
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void window.lamha?.openLogsFolder()}
          >
            <FolderOpen size={13} />
            <span>{t.developer.openLogsButton}</span>
          </button>
        </div>

        {notice && (
          <div style={{ fontSize: 12.5, color: notice.kind === 'ok' ? 'var(--accent)' : '#e5484d' }}>
            {notice.text}
          </div>
        )}
      </div>

      {/* Developer info card */}
      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <div
            style={{
              width: 56,
              height: 56,
              borderRadius: '50%',
              background: 'var(--accent)',
              color: '#ffffff',
              display: 'grid',
              placeItems: 'center',
              fontSize: 22,
              fontWeight: 800,
              flexShrink: 0,
            }}
          >
            م
          </div>
          <div>
            <div style={{ fontSize: 16, fontWeight: 800 }}>{t.developer.devName}</div>
            <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{t.developer.devRole}</div>
          </div>
        </div>

        <p style={{ margin: 0, fontSize: 13, color: 'var(--text-secondary)', lineHeight: 1.7 }}>
          {t.developer.aboutBody}
        </p>

        <div className="kv-table">
          <div className="kv-cell">
            <div className="label">{t.developer.contactEmailLabel}</div>
            <div className="value" dir="ltr">lamha.app.dev@gmail.com</div>
          </div>
          <div className="kv-cell">
            <div className="label">WhatsApp</div>
            <div className="value" dir="ltr">+212 700-979284</div>
          </div>
        </div>

        <button type="button" className="btn btn-secondary" style={{ alignSelf: 'flex-start' }} onClick={() => void openWhatsAppContact()}>
          <MessageCircle size={15} />
          <span>{t.developer.whatsappCta}</span>
        </button>
      </div>

      {/* App info */}
      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <strong style={{ fontSize: 13 }}>{t.developer.environmentTitle}</strong>
        <div className="kv-table">
          <div className="kv-cell">
            <div className="label">{t.developer.appVersionLabel}</div>
            <div className="value">{appInfo?.version ?? '0.1.0'}</div>
          </div>
          <div className="kv-cell">
            <div className="label">{t.developer.platformLabel}</div>
            <div className="value">{appInfo ? `${appInfo.platform} / ${appInfo.arch}` : '—'}</div>
          </div>
          <div className="kv-cell">
            <div className="label">{t.developer.userDataLabel}</div>
            <div className="value">{appInfo?.userDataPath ?? '—'}</div>
          </div>
        </div>
      </div>
    </>
  );
}
