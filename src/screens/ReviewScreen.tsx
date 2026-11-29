import { Archive, Download, Film, RefreshCw } from 'lucide-react';
import { useState } from 'react';
import type { TranslationBundle } from '../i18n/translations';
import type { ClipItem } from '../types/app';

interface ReviewScreenProps {
  t: TranslationBundle;
  projectId: string | null;
  clips: ClipItem[];
  onUpdateClipCaption: (clipId: string, captionText: string) => void;
  onClipRerendered: (clipId: string, mp4Path: string) => void;
  onNewEpisode: () => void;
}

export function ReviewScreen({
  t,
  projectId,
  clips,
  onUpdateClipCaption,
  onClipRerendered,
  onNewEpisode,
}: ReviewScreenProps) {
  const [selectedId, setSelectedId] = useState<string>(clips[0]?.id ?? '');
  const [rerendering, setRerendering] = useState(false);
  const [rerenderFeedback, setRerenderFeedback] = useState<string | null>(null);

  const selectedClip = clips.find((c) => c.id === selectedId) ?? clips[0];
  if (!selectedClip) return null;

  const durationSec = Math.round(selectedClip.endSec - selectedClip.startSec);
  const previewWords = selectedClip.captionText.trim().split(/\s+/).slice(0, 4);
  const allMp4Paths = clips.map((c) => c.mp4Path).filter((p): p is string => Boolean(p));

  async function handleRerender(): Promise<void> {
    if (!projectId || !window.lamha || !selectedClip.mp4Path) {
      setRerenderFeedback(t.review.rerenderSavedNote);
      return;
    }
    setRerendering(true);
    setRerenderFeedback(null);
    try {
      const res = await window.lamha.rerenderClip({
        projectId,
        clipId: selectedClip.id,
        newCaptionText: selectedClip.captionText,
      });
      if (res.ok && res.clip?.mp4Path) {
        onClipRerendered(selectedClip.id, String(res.clip.mp4Path));
        setRerenderFeedback(t.review.rerenderSavedNote);
      } else {
        setRerenderFeedback(res.message ?? 'Re-render failed');
      }
    } finally {
      setRerendering(false);
    }
  }

  async function handleSaveClip(): Promise<void> {
    if (!window.lamha || !selectedClip.mp4Path) return;
    await window.lamha.saveClip({
      mp4Path: selectedClip.mp4Path,
      defaultName: `${selectedClip.id.split(':').pop() ?? 'clip'}.mp4`,
    });
  }

  async function handleZipAll(): Promise<void> {
    if (!window.lamha || allMp4Paths.length === 0) return;
    await window.lamha.zipAll({ mp4Paths: allMp4Paths });
  }

  return (
    <>
      {/* Header row */}
      <div className="row-actions" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 22, fontWeight: 800 }}>{t.review.heading}</h2>
          <p style={{ margin: 0, fontSize: 13, color: 'var(--text-secondary)' }}>
            {t.review.clipsCountLabel}: {clips.length}
          </p>
        </div>
        <div className="row-actions">
          <button type="button" className="btn btn-secondary btn-sm" onClick={onNewEpisode}>
            {t.review.newEpisodeButton}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={allMp4Paths.length === 0}
            onClick={() => void handleZipAll()}
          >
            <Archive size={15} />
            <span>{t.review.zipAllButton}</span>
          </button>
        </div>
      </div>


      {/* 3-column layout */}
      <div className="review-grid-3col">
        {/* Left: clip list */}
        <aside className="card" style={{ padding: 16 }}>
          <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 12, color: 'var(--text-secondary)' }}>
            {t.review.clipsCountLabel} ({clips.length})
          </div>
          <div className="clip-list">
            {clips.map((clip, idx) => (
              <button
                key={clip.id}
                type="button"
                className={`clip-item ${clip.id === selectedClip.id ? 'selected' : ''}`}
                onClick={() => { setSelectedId(clip.id); setRerenderFeedback(null); }}
              >
                <div className="clip-thumb-mini" />
                <div style={{ flex: 1, textAlign: 'start' }}>
                  <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 2 }}>
                    #{idx + 1} {clip.title}
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                    {Math.round(clip.endSec - clip.startSec)}s • {clip.score}%
                  </div>
                </div>
              </button>
            ))}
          </div>
        </aside>

        {/* Center: 9:16 player */}
        <section className="card" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14 }}>
          {selectedClip.mp4Path ? (
            <video
              key={`${selectedClip.mp4Path}-${selectedClip.renderVersion ?? 0}`}
              className="vertical-preview-frame"
              style={{ padding: 0, objectFit: 'cover' }}
              controls
              src={`lamha-media://clip?path=${encodeURIComponent(selectedClip.mp4Path)}&v=${selectedClip.renderVersion ?? 0}`}
            />
          ) : (
            <div className="vertical-preview-frame">
              <span style={{ fontSize: 11, color: 'rgba(255,255,255,0.5)', background: 'rgba(255,255,255,0.08)', padding: '4px 10px', borderRadius: 999 }}>
                {t.review.aspectBadge}
              </span>
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}>
                <Film size={28} color="#0c6b5d" />
                <span style={{ fontSize: 12, color: 'rgba(255,255,255,0.5)' }}>
                  {t.review.previewPlaceholder}
                </span>
              </div>
              <div className="preview-caption-overlay">
                {previewWords.map((word, index) => (
                  <span key={`${word}-${index}`} className={index === 1 ? 'highlight' : undefined}>
                    {word}{' '}
                  </span>
                ))}
              </div>
            </div>
          )}
          <div style={{ width: '100%', maxWidth: 290, textAlign: 'center' }}>
            <div style={{ fontSize: 14, fontWeight: 700 }}>{selectedClip.title}</div>
            <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
              {t.review.durationLabel}: {durationSec}s
            </div>
          </div>
        </section>

        {/* Right: caption editor */}
        <aside className="card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div style={{ fontSize: 14, fontWeight: 800 }}>{t.review.captionEditorLabel}</div>
          <div className="field-group">
            <textarea
              id="caption-editor-textarea"
              rows={6}
              className="textarea-field"
              value={selectedClip.captionText}
              onChange={(e) => { onUpdateClipCaption(selectedClip.id, e.target.value); setRerenderFeedback(null); }}
            />
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{t.review.captionEditorHint}</span>
          </div>

          {rerenderFeedback && (
            <div className="limits-banner" style={{ borderColor: 'var(--accent-soft-border)' }}>
              {rerenderFeedback}
            </div>
          )}

          <button
            type="button"
            className="btn btn-primary"
            disabled={rerendering}
            onClick={() => void handleRerender()}
          >
            <RefreshCw size={14} />
            <span>{t.review.rerenderClipButton}</span>
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            disabled={!selectedClip.mp4Path}
            onClick={() => void handleSaveClip()}
          >
            <Download size={14} />
            <span>{t.review.saveClipButton}</span>
          </button>
        </aside>
      </div>
    </>
  );
}
