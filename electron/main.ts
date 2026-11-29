import { app, BrowserWindow, dialog, ipcMain, net, protocol, shell } from 'electron';
import * as crypto from 'node:crypto';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { pathToFileURL } from 'node:url';
import { getOrCreateDeviceIdentity } from './services/hardwareId.js';
import { LocalDatabase } from './services/localDb.js';
import { AppLogger } from './services/logger.js';
import {
  clearOpenAiKey,
  isValidOpenAiKey,
  loadOpenAiKey,
  maskOpenAiKey,
  saveOpenAiKey,
} from './services/openaiKey.js';
import {
  rerenderSingleClip,
  runFullLocalPipeline,
  zipClipsArchive,
  type EngineError,
} from './services/pipelineRunner.js';

const WHATSAPP_CONTACT_URL =
  'https://wa.me/212700979284?text=' +
  encodeURIComponent('مرحباً، لدي استفسار حول تطبيق لمحة.');

const ALLOWED_VIDEO_EXTENSIONS = ['mp4', 'mov', 'mkv', 'webm', 'm4v', 'avi'];
const ALLOWED_EXTERNAL_HOSTS = new Set(['platform.openai.com']);

let mainWindow: BrowserWindow | null = null;
let localDb: LocalDatabase | null = null;
let appLogger: AppLogger | null = null;
let activeProjectWorkDir: string | null = null;
let activeProjectSource: string | null = null;

function isDevMode(): boolean {
  return process.argv.includes('--dev') || Boolean(process.env.VITE_DEV_SERVER_URL);
}

protocol.registerSchemesAsPrivileged([
  {
    scheme: 'lamha-media',
    privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true },
  },
]);

function createMainWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 1024,
    minHeight: 700,
    title: 'Lamha — لمحة',
    frame: true,
    autoHideMenuBar: true,
    backgroundColor: '#0b0e14',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
    },
  });

  mainWindow.once('ready-to-show', () => {
    if (!process.argv.includes('--smoke-test')) {
      mainWindow?.show();
    }
  });

  if (process.argv.includes('--smoke-test')) {
    mainWindow.webContents.once('did-finish-load', async () => {
      const hasRoot = await mainWindow?.webContents.executeJavaScript(
        'Boolean(document.getElementById("root")?.children.length)'
      );
      app.exit(hasRoot ? 0 : 1);
    });
    mainWindow.webContents.once('did-fail-load', () => {
      app.exit(1);
    });
  }

  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));

  mainWindow.webContents.on('will-navigate', (event, url) => {
    const devUrl = process.env.VITE_DEV_SERVER_URL ?? 'http://localhost:5273';
    if (isDevMode() && url.startsWith(devUrl)) {
      return;
    }
    if (url.startsWith('file://')) {
      return;
    }
    event.preventDefault();
  });

  if (isDevMode()) {
    const devUrl = process.env.VITE_DEV_SERVER_URL ?? 'http://localhost:5273';
    void mainWindow.loadURL(devUrl);
  } else {
    void mainWindow.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  }

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

function registerMediaProtocol(projectsRoot: string): void {
  const resolvedRoot = path.resolve(projectsRoot);
  protocol.handle('lamha-media', (request) => {
    const url = new URL(request.url);
    const decodedPath = decodeURIComponent(url.searchParams.get('path') ?? '');
    const target = path.resolve(decodedPath);
    if (!target.startsWith(resolvedRoot) || path.extname(target).toLowerCase() !== '.mp4') {
      return new Response('Forbidden', { status: 403 });
    }
    return net.fetch(pathToFileURL(target).toString());
  });
}

function registerIpcHandlers(): void {
  const userDataPath = app.getPath('userData');
  const projectsRoot = path.join(userDataPath, 'projects');
  fs.mkdirSync(projectsRoot, { recursive: true });

  localDb = new LocalDatabase(userDataPath);
  appLogger = new AppLogger(userDataPath);
  localDb.cleanupOldProjects(7);

  // Migrate a key saved by older builds (plain SQLite) into OS-encrypted storage.
  const legacyKey = localDb.getSetting('openai_api_key');
  if (legacyKey !== null) {
    try {
      if (isValidOpenAiKey(legacyKey) && !loadOpenAiKey(userDataPath)) {
        saveOpenAiKey(userDataPath, legacyKey);
      }
    } catch (err) {
      appLogger.warn('api_key_migration_failed', {
        error: err instanceof Error ? err.message : String(err),
      });
    }
    localDb.deleteSetting('openai_api_key');
  }
  registerMediaProtocol(projectsRoot);

  const device = getOrCreateDeviceIdentity(userDataPath);
  appLogger.info('app_started', {
    version: app.getVersion(),
    machineSource: device.machineSource,
  });

  ipcMain.handle('lamha:get-app-info', () => {
    const apiKey = loadOpenAiKey(userDataPath);
    const devVenvPython = path.join(
      app.getAppPath(),
      '.venv-asr',
      process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python'
    );
    return {
      name: 'Lamha',
      version: app.getVersion(),
      platform: process.platform,
      arch: process.arch,
      isPackaged: app.isPackaged,
      userDataPath,
      logPath: appLogger?.getLogPath() ?? '',
      hasOpenaiApiKey: Boolean(apiKey),
      openaiKeyHint: apiKey ? maskOpenAiKey(apiKey) : '',
      localAsrAvailable: !app.isPackaged && fs.existsSync(devVenvPython),
      crashReportingOptIn: localDb?.getSetting('crash_reporting_opt_in') === 'true',
    };
  });

  ipcMain.handle(
    'lamha:save-settings',
    (
      _ev,
      settings: {
        openaiApiKey?: string;
        clearOpenaiApiKey?: boolean;
        crashReportingOptIn?: boolean;
      }
    ) => {
      try {
        if (settings.clearOpenaiApiKey) {
          clearOpenAiKey(userDataPath);
        } else if (settings.openaiApiKey !== undefined && settings.openaiApiKey.trim()) {
          if (!isValidOpenAiKey(settings.openaiApiKey)) {
            return { ok: false, code: 'INVALID_OPENAI_KEY' };
          }
          saveOpenAiKey(userDataPath, settings.openaiApiKey);
        }
      } catch (err) {
        appLogger?.error('save_api_key_failed', {
          error: err instanceof Error ? err.message : String(err),
        });
        return { ok: false, code: 'API_KEY_STORAGE_FAILED' };
      }

      if (settings.crashReportingOptIn !== undefined) {
        localDb?.setSetting(
          'crash_reporting_opt_in',
          settings.crashReportingOptIn ? 'true' : 'false'
        );
      }
      return { ok: true };
    }
  );

  ipcMain.handle('lamha:open-logs-folder', async () => {
    const logsDir = path.join(userDataPath, 'logs');
    fs.mkdirSync(logsDir, { recursive: true });
    await shell.openPath(logsDir);
    return true;
  });

  ipcMain.handle('lamha:open-whatsapp', async () => {
    const parsed = new URL(WHATSAPP_CONTACT_URL);
    if (parsed.protocol !== 'https:' || parsed.hostname !== 'wa.me') {
      throw new Error('Blocked non-WhatsApp URL');
    }
    await shell.openExternal(WHATSAPP_CONTACT_URL);
    return true;
  });

  ipcMain.handle('lamha:open-external', async (_ev, rawUrl: string) => {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== 'https:' || !ALLOWED_EXTERNAL_HOSTS.has(parsed.hostname)) {
      throw new Error('Blocked external URL');
    }
    await shell.openExternal(parsed.toString());
    return true;
  });

  ipcMain.handle('lamha:select-video-file', async () => {
    if (!mainWindow) {
      return null;
    }
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Select Podcast Video',
      properties: ['openFile'],
      filters: [
        { name: 'Video Files', extensions: ALLOWED_VIDEO_EXTENSIONS },
        { name: 'Audio Files', extensions: ['mp3', 'wav', 'm4a', 'aac', 'flac'] },
      ],
    });

    if (result.canceled || result.filePaths.length === 0) {
      return null;
    }

    const filePath = result.filePaths[0];
    const stats = fs.statSync(filePath);
    return {
      path: filePath,
      name: path.basename(filePath),
      sizeBytes: stats.size,
    };
  });

  ipcMain.handle(
    'lamha:start-pipeline',
    async (
      _ev,
      req: {
        source: string;
        sourceKind: 'file' | 'youtube';
        dialect: string;
      }
    ) => {
      if (!localDb || !appLogger) {
        return { ok: false, outcome: 'ERROR', message: 'Local database not initialized.' };
      }

      // Free build: every user runs on their own OpenAI key, or fully offline
      // with a locally installed ASR engine. No license server, no quota.
      const openaiApiKey = loadOpenAiKey(userDataPath);
      if (openaiApiKey && !isValidOpenAiKey(openaiApiKey)) {
        clearOpenAiKey(userDataPath);
        return {
          ok: false,
          outcome: 'ERROR',
          code: 'INVALID_OPENAI_KEY',
          message: 'The saved OpenAI key is invalid. Add it again in Settings.',
          messageAr: 'مفتاح OpenAI المحفوظ غير صالح. أضفه مرة أخرى من الإعدادات.',
          messageFr: 'La clé OpenAI enregistrée est invalide. Ajoutez-la à nouveau dans les réglages.',
        };
      }

      appLogger.info('processing_mode_selected', {
        mode: openaiApiKey ? 'openai_direct' : 'local_offline',
      });

      const projectId = crypto.randomUUID();
      const workDir = path.join(projectsRoot, projectId);
      activeProjectWorkDir = workDir;
      activeProjectSource = req.source;

      localDb.createProject({
        id: projectId,
        source: req.source,
        sourceKind: req.sourceKind,
        dialect: req.dialect,
        plan: 'full',
        workDir,
      });

      try {
        const clips = await runFullLocalPipeline({
          projectId,
          source: req.source,
          sourceKind: req.sourceKind,
          dialect: req.dialect,
          openaiApiKey: openaiApiKey || undefined,
          workDir,
          isPackaged: app.isPackaged,
          db: localDb,
          logger: appLogger,
          onProgress: (ev) => {
            mainWindow?.webContents.send('lamha:pipeline-event', ev);
          },
        });
        return { ok: true, outcome: 'ACTIVE', projectId, clips };
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Pipeline failed';
        const engineErr = err as EngineError;
        localDb.updateProjectStatus(projectId, 'failed');
        appLogger.error('pipeline_failed', { projectId, error: msg, code: engineErr.code });
        return {
          ok: false,
          outcome: 'ERROR',
          code: engineErr.code,
          message: msg,
          messageAr: engineErr.messageAr,
          messageFr: engineErr.messageFr,
        };
      }
    }
  );

  ipcMain.handle(
    'lamha:rerender-clip',
    async (
      _ev,
      req: { projectId: string; clipId: string; newCaptionText: string }
    ) => {
      if (!localDb || !activeProjectWorkDir || !activeProjectSource) {
        return { ok: false, message: 'No active local project loaded.' };
      }
      const clips = localDb.getClipsForProject(req.projectId);
      const target = clips.find((c) => c.id === req.clipId);
      if (!target) {
        return { ok: false, message: 'Clip not found.' };
      }
      const updated = await rerenderSingleClip({
        projectId: req.projectId,
        clip: target,
        newCaptionText: req.newCaptionText,
        sourcePath: activeProjectSource,
        workDir: activeProjectWorkDir,
        isPackaged: app.isPackaged,
        db: localDb,
      });
      return { ok: true, clip: updated };
    }
  );

  ipcMain.handle('lamha:save-clip', async (_ev, req: { mp4Path: string; defaultName: string }) => {
    if (!mainWindow || !fs.existsSync(req.mp4Path)) {
      return { ok: false };
    }
    const res = await dialog.showSaveDialog(mainWindow, {
      defaultPath: req.defaultName,
      filters: [{ name: 'MP4 Video', extensions: ['mp4'] }],
    });
    if (res.canceled || !res.filePath) {
      return { ok: false };
    }
    fs.copyFileSync(req.mp4Path, res.filePath);
    return { ok: true, savedPath: res.filePath };
  });

  ipcMain.handle('lamha:zip-all', async (_ev, req: { mp4Paths: string[] }) => {
    if (!mainWindow || req.mp4Paths.length === 0) {
      return { ok: false };
    }
    const res = await dialog.showSaveDialog(mainWindow, {
      defaultPath: 'lamha-clips.zip',
      filters: [{ name: 'ZIP Archive', extensions: ['zip'] }],
    });
    if (res.canceled || !res.filePath) {
      return { ok: false };
    }
    const zipPath = await zipClipsArchive({
      mp4Paths: req.mp4Paths,
      destZipPath: res.filePath,
      isPackaged: app.isPackaged,
    });
    return { ok: true, zipPath };
  });
}

const gotSingleInstanceLock = app.requestSingleInstanceLock();
if (!gotSingleInstanceLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore();
      }
      mainWindow.focus();
    }
  });

  void app.whenReady().then(() => {
    registerIpcHandlers();
    createMainWindow();

    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) {
        createMainWindow();
      }
    });
  });

  app.on('window-all-closed', () => {
    localDb?.close();
    if (process.platform !== 'darwin') {
      app.quit();
    }
  });
}
