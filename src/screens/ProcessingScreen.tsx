import { CheckCircle2, Clock, Loader2 } from 'lucide-react';
import type { TranslationBundle } from '../i18n/translations';
import type { PipelineStageState } from '../types/app';

interface ProcessingScreenProps {
  t: TranslationBundle;
  sourceLabel: string;
  stages: PipelineStageState[];
  onCancel: () => void;
}

export function ProcessingScreen({
  t,
  sourceLabel,
  stages,
  onCancel,
}: ProcessingScreenProps) {
  const displayStages = stages.filter((s) =>
    ['ingest', 'transcribe', 'select_clips', 'render'].includes(s.id)
  );

  const doneCount = displayStages.filter((s) => s.status === 'completed').length;
  const overallPercent = Math.round((doneCount / displayStages.length) * 100);

  function stageStatusLabel(status: string): string {
    if (status === 'completed') return t.processing.statusDone;
    if (status === 'running') return t.processing.statusRunning;
    return t.processing.statusPending;
  }

  return (
    <div className="centered-stage">
      <div className="processing-card card">
        {/* Heading */}
        <div style={{ textAlign: 'center' }}>
          <h2 style={{ margin: '0 0 6px', fontSize: 22, fontWeight: 800 }}>
            {t.processing.heading}
          </h2>
          <p style={{ margin: 0, fontSize: 13, color: 'var(--text-secondary)', wordBreak: 'break-all' }}>
            {sourceLabel}
          </p>
        </div>

        {/* Progress bar */}
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, color: 'var(--text-secondary)', marginBottom: 6 }}>
            <span>{t.processing.overallProgress}</span>
            <span>{overallPercent}%</span>
          </div>
          <div className="progress-track">
            <div className="progress-fill" style={{ width: `${overallPercent}%` }} />
          </div>
        </div>

        {/* Stage list */}
        <div className="stage-list">
          {displayStages.map((stage) => {
            const copy = t.processing.stages[stage.id];
            return (
              <div key={stage.id} className={`stage-row ${stage.status}`}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                  {stage.status === 'completed' && <CheckCircle2 size={18} color="#0c6b5d" />}
                  {stage.status === 'running' && (
                    <Loader2 size={18} color="#0c6b5d" className="spin-icon" />
                  )}
                  {stage.status === 'pending' && <Clock size={18} color="#848e98" />}
                  <span style={{ fontSize: 14, fontWeight: 600 }}>{copy.title}</span>
                </div>
                <span
                  style={{
                    fontSize: 12,
                    fontWeight: 700,
                    color:
                      stage.status === 'completed'
                        ? '#0c6b5d'
                        : stage.status === 'running'
                        ? '#0c6b5d'
                        : 'var(--text-muted)',
                  }}
                >
                  {stageStatusLabel(stage.status)}
                </span>
              </div>
            );
          })}
        </div>

        {/* Footer note */}
        <p style={{ margin: 0, fontSize: 12, color: 'var(--text-muted)', textAlign: 'center', lineHeight: 1.6 }}>
          {t.processing.backgroundNote}
        </p>

        {/* Cancel */}
        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onCancel}>
            {t.processing.cancelButton}
          </button>
        </div>
      </div>
    </div>
  );
}
