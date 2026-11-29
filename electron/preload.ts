import { contextBridge, ipcRenderer } from 'electron';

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

const lamhaApi = {
  getAppInfo: (): Promise<AppInfo> => ipcRenderer.invoke('lamha:get-app-info'),
  saveSettings: (settings: {
    openaiApiKey?: string;
    clearOpenaiApiKey?: boolean;
    crashReportingOptIn?: boolean;
  }): Promise<{ ok: boolean; code?: 'INVALID_OPENAI_KEY' | 'API_KEY_STORAGE_FAILED' }> =>
    ipcRenderer.invoke('lamha:save-settings', settings),
  openLogsFolder: (): Promise<boolean> => ipcRenderer.invoke('lamha:open-logs-folder'),
  openWhatsApp: (): Promise<boolean> => ipcRenderer.invoke('lamha:open-whatsapp'),
  openExternal: (url: string): Promise<boolean> => ipcRenderer.invoke('lamha:open-external', url),
  selectVideoFile: (): Promise<SelectedVideoFile | null> =>
    ipcRenderer.invoke('lamha:select-video-file'),
  startPipeline: (req: {
    source: string;
    sourceKind: 'file' | 'youtube';
    dialect: string;
  }): Promise<{
    ok: boolean;
    outcome: 'ACTIVE' | 'ERROR';
    code?: string;
    projectId?: string;
    clips?: Array<Record<string, unknown>>;
    message?: string;
    messageAr?: string;
    messageFr?: string;
  }> => ipcRenderer.invoke('lamha:start-pipeline', req),
  rerenderClip: (req: {
    projectId: string;
    clipId: string;
    newCaptionText: string;
  }): Promise<{ ok: boolean; clip?: Record<string, unknown>; message?: string }> =>
    ipcRenderer.invoke('lamha:rerender-clip', req),
  saveClip: (req: { mp4Path: string; defaultName: string }): Promise<{ ok: boolean; savedPath?: string }> =>
    ipcRenderer.invoke('lamha:save-clip', req),
  zipAll: (req: { mp4Paths: string[] }): Promise<{ ok: boolean; zipPath?: string }> =>
    ipcRenderer.invoke('lamha:zip-all', req),
  onPipelineProgress: (cb: (ev: PipelineProgressEvent) => void): (() => void) => {
    const listener = (_event: Electron.IpcRendererEvent, payload: PipelineProgressEvent) => cb(payload);
    ipcRenderer.on('lamha:pipeline-event', listener);
    return () => ipcRenderer.removeListener('lamha:pipeline-event', listener);
  },
};

contextBridge.exposeInMainWorld('lamha', lamhaApi);
