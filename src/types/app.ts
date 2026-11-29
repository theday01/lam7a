export type ScreenId =
  | 'preload'
  | 'upload'
  | 'processing'
  | 'review'
  | 'developer';

export type Locale = 'ar' | 'en' | 'fr';

export type DialectId = 'darija' | 'msa' | 'gulf' | 'egyptian' | 'levantine';

export type PipelineStageId =
  | 'ingest'
  | 'transcribe'
  | 'select_clips'
  | 'captions'
  | 'render';

export type StageStatus = 'pending' | 'running' | 'completed';

export interface PipelineStageState {
  id: PipelineStageId;
  status: StageStatus;
  progress: number;
  detail: string;
}

export interface ClipItem {
  id: string;
  title: string;
  hook: string;
  reason: string;
  score: number;
  startSec: number;
  endSec: number;
  captionText: string;
  mp4Path?: string;
  renderVersion?: number;
  dirty?: boolean;
}
