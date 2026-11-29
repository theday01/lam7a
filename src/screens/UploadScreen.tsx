import { FileVideo, Upload } from 'lucide-react';
import { useState } from 'react';
import type { TranslationBundle } from '../i18n/translations';
import type { DialectId } from '../types/app';

const MAX_BYTES = 2 * 1024 * 1024 * 1024;

interface SelectedFile {
  name: string;
  path: string;
  sizeBytes: number;
}

interface UploadScreenProps {
  t: TranslationBundle;
  dialect: DialectId;
  externalError?: string | null;
  setupRequired?: boolean;
  onChangeDialect: (dialect: DialectId) => void;
  onOpenSettings: () => void;
  onStartProcessing: (req: {
    source: string;
    sourceKind: 'file' | 'youtube';
    label: string;
  }) => void;
}

const DIALECT_IDS: DialectId[] = ['darija', 'msa', 'gulf', 'egyptian', 'levantine'];

function formatBytes(bytes: number): string {
  const mb = bytes / (1024 * 1024);
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`;
  return `${mb.toFixed(1)} MB`;
}

export function UploadScreen({
  t,
  dialect,
  externalError,
  setupRequired,
  onChangeDialect,
  onOpenSettings,
  onStartProcessing,
}: UploadScreenProps) {
  const [selectedFile, setSelectedFile] = useState<SelectedFile | null>(null);
  const [youtubeUrl, setYoutubeUrl] = useState('');
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  const activeError = errorMessage ?? externalError ?? null;

  async function handleBrowseFile(): Promise<void> {
    setErrorMessage(null);
    if (window.lamha) {
      const chosen = await window.lamha.selectVideoFile();
      if (!chosen) return;
      if (chosen.sizeBytes > MAX_BYTES) {
        setErrorMessage(t.upload.overLimitError);
        return;
      }
      setSelectedFile({ name: chosen.name, path: chosen.path, sizeBytes: chosen.sizeBytes });
      setYoutubeUrl('');
      return;
    }
    setSelectedFile({
      name: 'podcast-episode-sample.mp4',
      path: 'podcast-episode-sample.mp4',
      sizeBytes: 64 * 1024 * 1024,
    });
    setYoutubeUrl('');
  }

  function handleDrop(e: React.DragEvent): void {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (!file) return;
    if (file.type && !file.type.startsWith('video/')) {
      setErrorMessage(t.upload.overLimitError);
      return;
    }
    setSelectedFile({ name: file.name, path: (file as { path?: string }).path ?? file.name, sizeBytes: file.size });
    setYoutubeUrl('');
  }

  function handleSubmit(): void {
    setErrorMessage(null);

    if (youtubeUrl.trim()) {
      onStartProcessing({ source: youtubeUrl.trim(), sourceKind: 'youtube', label: youtubeUrl.trim() });
      return;
    }

    if (selectedFile) {
      if (selectedFile.sizeBytes > MAX_BYTES) {
        setErrorMessage(t.upload.overLimitError);
        return;
      }
      onStartProcessing({ source: selectedFile.path, sourceKind: 'file', label: selectedFile.name });
      return;
    }

    setErrorMessage(t.upload.emptyInputError);
  }

  return (
    <div className="upload-container">
      {/* Hero heading */}
      <div className="upload-hero">
        <h2>{t.upload.heading}</h2>
        <p>{t.upload.subheading}</p>
      </div>

      {/* Dropzone */}
      <div
        className={`dropzone${dragging ? ' drag-over' : ''}${selectedFile ? ' has-file' : ''}`}
        role="button"
        tabIndex={0}
        onClick={() => void handleBrowseFile()}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); void handleBrowseFile(); }
        }}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        {selectedFile ? (
          <>
            <FileVideo size={30} color="var(--accent)" />
            <strong style={{ fontSize: 14, color: 'var(--accent)' }}>{selectedFile.name}</strong>
            <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
              {formatBytes(selectedFile.sizeBytes)}
            </span>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={(e) => { e.stopPropagation(); setSelectedFile(null); }}
              style={{ marginTop: 4 }}
            >
              {t.upload.clearFile}
            </button>
          </>
        ) : (
          <>
            <Upload size={30} color="var(--accent)" />
            <strong style={{ fontSize: 15 }}>{t.upload.dropTitle}</strong>
            <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{t.upload.dropHint}</span>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              {t.upload.limitsLine}
            </span>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={(e) => { e.stopPropagation(); void handleBrowseFile(); }}
              style={{ marginTop: 4 }}
            >
              {t.upload.browseButton}
            </button>
          </>
        )}
      </div>

      {/* OR divider */}
      <div className="or-divider">{t.upload.orDivider}</div>

      {/* YouTube URL */}
      <div className="field-group">
        <label className="field-label" htmlFor="youtube-url-input">
          {t.upload.sourceYoutubeTab}
        </label>
        <input
          id="youtube-url-input"
          type="url"
          dir="ltr"
          className="input-field"
          placeholder={t.upload.youtubePlaceholder}
          value={youtubeUrl}
          onChange={(e) => { setYoutubeUrl(e.target.value); setSelectedFile(null); }}
        />
      </div>

      {/* Dialect */}
      <div className="field-group">
        <label className="field-label" htmlFor="dialect-select">
          {t.upload.dialectLabel}
        </label>
        <select
          id="dialect-select"
          className="select-field"
          value={dialect}
          onChange={(e) => onChangeDialect(e.target.value as DialectId)}
        >
          {DIALECT_IDS.map((id) => (
            <option key={id} value={id}>
              {t.upload.dialects[id]}
            </option>
          ))}
        </select>
      </div>

      {/* Error / setup */}
      {activeError && (
        <div
          className="alert-error"
          style={{ display: 'flex', gap: 12, alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap' }}
        >
          <span>{activeError}</span>
          {setupRequired && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={onOpenSettings}
            >
              {t.upload.openSettingsButton}
            </button>
          )}
        </div>
      )}

      {/* Submit */}
      <button type="button" className="btn btn-primary upload-submit-btn" onClick={handleSubmit}>
        {t.upload.startButton}
      </button>
    </div>
  );
}
