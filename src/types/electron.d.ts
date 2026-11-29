export interface AppInfo {
  name: string;
  version: string;
  platform: string;
  arch: string;
  isPackaged: boolean;
  userDataPath: string;
  logPath: string;
  hasOpenaiApiKey: boolean;
  openaiKeyHint: string;
  localAsrAvailable: boolean;
  crashReportingOptIn: boolean;
}

export interface SelectedVideoFile {
  path: string;
  name: string;
  sizeBytes: number;
}

export interface PipelineProgressEvent {
  stage: 'ingest' | 'transcribe' | 'select_clips' | 'captions' | 'render';
  percent: number;
  detail: string;
}

export interface LamhaBridge {
  getAppInfo: () => Promise<AppInfo>;
  saveSettings: (settings: {
    openaiApiKey?: string;
    clearOpenaiApiKey?: boolean;
    crashReportingOptIn?: boolean;
  }) => Promise<{ ok: boolean; code?: 'INVALID_OPENAI_KEY' | 'API_KEY_STORAGE_FAILED' }>;
  openLogsFolder: () => Promise<boolean>;
  openWhatsApp: () => Promise<boolean>;
  openExternal: (url: string) => Promise<boolean>;
  selectVideoFile: () => Promise<SelectedVideoFile | null>;
  startPipeline: (req: {
    source: string;
    sourceKind: 'file' | 'youtube';
    dialect: string;
  }) => Promise<{
    ok: boolean;
    outcome: 'ACTIVE' | 'ERROR';
    code?: string;
    projectId?: string;
    clips?: Array<Record<string, unknown>>;
    message?: string;
    messageAr?: string;
    messageFr?: string;
  }>;
  rerenderClip: (req: {
    projectId: string;
    clipId: string;
    newCaptionText: string;
  }) => Promise<{ ok: boolean; clip?: Record<string, unknown>; message?: string }>;
  saveClip: (req: {
    mp4Path: string;
    defaultName: string;
  }) => Promise<{ ok: boolean; savedPath?: string }>;
  zipAll: (req: { mp4Paths: string[] }) => Promise<{ ok: boolean; zipPath?: string }>;
  onPipelineProgress: (cb: (ev: PipelineProgressEvent) => void) => () => void;
}

declare global {
  interface Window {
    lamha?: LamhaBridge;
  }
}

export {};
