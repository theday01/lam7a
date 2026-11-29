import { useCallback, useEffect, useState } from 'react';
import { AppHeader } from './components/AppHeader';
import { SAMPLE_CLIPS, SAMPLE_STAGES } from './data/sampleClips';
import { TRANSLATIONS } from './i18n/translations';
import { DeveloperScreen } from './screens/DeveloperScreen';
import { PreloadScreen } from './screens/PreloadScreen';
import { ProcessingScreen } from './screens/ProcessingScreen';
import { ReviewScreen } from './screens/ReviewScreen';
import { UploadScreen } from './screens/UploadScreen';
import type {
  ClipItem,
  DialectId,
  Locale,
  PipelineStageId,
  PipelineStageState,
  ScreenId,
} from './types/app';
import type { AppInfo } from './types/electron';

const LOCALE_STORAGE_KEY = 'lamha.locale';

const SETUP_ERROR_CODES = new Set(['TRANSCRIPTION_ENGINE_MISSING', 'INVALID_OPENAI_KEY']);

function readInitialLocale(): Locale {
  const saved = window.localStorage.getItem(LOCALE_STORAGE_KEY);
  if (saved === 'ar' || saved === 'en' || saved === 'fr') {
    return saved;
  }
  return 'ar';
}

function createInitialStages(): PipelineStageState[] {
  return [
    { id: 'ingest', status: 'pending', progress: 0, detail: 'Waiting' },
    { id: 'transcribe', status: 'pending', progress: 0, detail: 'Waiting' },
    { id: 'select_clips', status: 'pending', progress: 0, detail: 'Waiting' },
    { id: 'captions', status: 'pending', progress: 0, detail: 'Waiting' },
    { id: 'render', status: 'pending', progress: 0, detail: 'Waiting' },
  ];
}

const STAGE_ORDER: PipelineStageId[] = [
  'ingest',
  'transcribe',
  'select_clips',
  'captions',
  'render',
];

export function App() {
  const [locale, setLocale] = useState<Locale>(readInitialLocale);
  const [screen, setScreen] = useState<ScreenId>('preload');
  const [dialect, setDialect] = useState<DialectId>('darija');
  const [sourceLabel, setSourceLabel] = useState<string>('podcast-episode-sample.mp4');
  const [stages, setStages] = useState<PipelineStageState[]>(SAMPLE_STAGES);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [clips, setClips] = useState<ClipItem[]>(SAMPLE_CLIPS);
  const [appInfo, setAppInfo] = useState<AppInfo | null>(null);
  const [setupRequired, setSetupRequired] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const t = TRANSLATIONS[locale];

  const refreshAppInfo = useCallback(() => {
    if (!window.lamha) return;
    void window.lamha.getAppInfo().then(setAppInfo);
  }, []);

  useEffect(() => {
    document.documentElement.lang = locale;
    document.documentElement.dir = t.dir;
    window.localStorage.setItem(LOCALE_STORAGE_KEY, locale);
  }, [locale, t.dir]);

  useEffect(() => {
    refreshAppInfo();
  }, [refreshAppInfo]);

  useEffect(() => {
    if (!window.lamha) return;
    return window.lamha.onPipelineProgress((ev) => {
      const targetIdx = STAGE_ORDER.indexOf(ev.stage);
      setStages((prev) =>
        prev.map((s) => {
          const idx = STAGE_ORDER.indexOf(s.id);
          if (idx < targetIdx) {
            return { ...s, status: 'completed', progress: 100 };
          }
          if (idx === targetIdx) {
            return {
              ...s,
              status: ev.percent >= 100 ? 'completed' : 'running',
              progress: ev.percent,
              detail: ev.detail,
            };
          }
          return s;
        })
      );
    });
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setScreen((current) => (current === 'preload' ? 'upload' : current));
    }, 450);
    return () => window.clearTimeout(timer);
  }, []);

  async function handleStartProcessing(req: {
    source: string;
    sourceKind: 'file' | 'youtube';
    label: string;
  }): Promise<void> {
    setUploadError(null);
    setSetupRequired(false);
    setSourceLabel(req.label);

    if (!window.lamha) {
      setStages(SAMPLE_STAGES);
      setScreen('processing');
      return;
    }

    setStages(createInitialStages());
    setScreen('processing');

    const res = await window.lamha.startPipeline({
      source: req.source,
      sourceKind: req.sourceKind,
      dialect,
    });

    if (!res.ok) {
      const localized =
        locale === 'ar' ? res.messageAr : locale === 'fr' ? res.messageFr : undefined;
      setUploadError(localized ?? res.message ?? 'Processing failed.');
      setSetupRequired(SETUP_ERROR_CODES.has(res.code ?? ''));
      setScreen('upload');
      refreshAppInfo();
      return;
    }

    if (res.projectId && Array.isArray(res.clips)) {
      setProjectId(res.projectId);
      setClips(
        res.clips.map((c) => ({
          id: String(c.id),
          title: String(c.title),
          hook: String(c.hook),
          reason: String(c.reason),
          score: Number(c.score),
          startSec: Number(c.startSec),
          endSec: Number(c.endSec),
          captionText: String(c.captionText),
          mp4Path: c.mp4Path ? String(c.mp4Path) : undefined,
          renderVersion: 1,
        }))
      );
      setScreen('review');
    }
  }

  function handleUpdateClipCaption(clipId: string, captionText: string): void {
    setClips((prev) =>
      prev.map((clip) => (clip.id === clipId ? { ...clip, captionText, dirty: true } : clip))
    );
  }

  function handleClipRerendered(clipId: string, mp4Path: string): void {
    setClips((prev) =>
      prev.map((clip) =>
        clip.id === clipId
          ? { ...clip, mp4Path, dirty: false, renderVersion: (clip.renderVersion ?? 0) + 1 }
          : clip
      )
    );
  }

  return (
    <div className="app-shell">
      <AppHeader
        t={t}
        locale={locale}
        onChangeLocale={setLocale}
        activeScreen={screen}
        onNavigate={setScreen}
      />

      <main className="main-content">
        {screen === 'preload' && (
          <PreloadScreen t={t} onContinue={() => setScreen('upload')} />
        )}

        {screen === 'upload' && (
          <UploadScreen
            t={t}
            dialect={dialect}
            externalError={uploadError}
            setupRequired={setupRequired}
            onChangeDialect={setDialect}
            onOpenSettings={() => {
              setUploadError(null);
              setSetupRequired(false);
              setScreen('developer');
            }}
            onStartProcessing={(req) => void handleStartProcessing(req)}
          />
        )}

        {screen === 'processing' && (
          <ProcessingScreen
            t={t}
            sourceLabel={sourceLabel}
            stages={stages}
            onCancel={() => setScreen('upload')}
          />
        )}

        {screen === 'review' && (
          <ReviewScreen
            t={t}
            projectId={projectId}
            clips={clips}
            onUpdateClipCaption={handleUpdateClipCaption}
            onClipRerendered={handleClipRerendered}
            onNewEpisode={() => setScreen('upload')}
          />
        )}

        {screen === 'developer' && (
          <DeveloperScreen
            t={t}
            appInfo={appInfo}
            onRefreshAppInfo={refreshAppInfo}
          />
        )}
      </main>
    </div>
  );
}
export default App;
