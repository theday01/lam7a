import { spawn } from 'node:child_process';
import * as fs from 'node:fs';
import * as path from 'node:path';
import type { LocalDatabase, StoredClip } from './localDb.js';
import type { AppLogger } from './logger.js';

export interface PipelineProgressEvent {
  stage: 'ingest' | 'transcribe' | 'select_clips' | 'captions' | 'render';
  percent: number;
  detail: string;
}

interface CliJsonLine {
  event: 'progress' | 'result' | 'error';
  stage?: PipelineProgressEvent['stage'];
  percent?: number;
  detail?: string;
  data?: Record<string, unknown>;
  error?: { code?: string; message?: { en?: string; ar?: string; fr?: string } };
}

export interface EngineError extends Error {
  code?: string;
  messageAr?: string;
  messageFr?: string;
}

function venvPython(baseDir: string): string {
  return path.join(
    baseDir,
    '.venv-asr',
    process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python'
  );
}

/**
 * Locate a Python environment that has a local ASR engine installed
 * (faster-whisper / openai-whisper). When one exists the app transcribes
 * offline and never needs an OpenAI key — which is the whole point for the
 * developer's own machine.
 *
 * Order: LAMHA_PYTHON → repo `.venv-asr` → portable `.venv-asr` next to the
 * executable → `.venv-asr` shipped inside resources/engine.
 */
export function findLocalAsrPython(repoRoot: string, isPackaged: boolean): string | null {
  const candidates: Array<string | undefined> = [
    process.env.LAMHA_PYTHON,
    venvPython(repoRoot),
  ];
  if (isPackaged) {
    candidates.push(venvPython(path.join(process.resourcesPath, 'engine')));
    candidates.push(venvPython(path.dirname(process.execPath)));
  }
  for (const candidate of candidates) {
    if (candidate && fs.existsSync(candidate)) {
      return candidate;
    }
  }
  return null;
}

export function hasLocalAsrEngine(isPackaged: boolean): boolean {
  const repoRoot = path.resolve(__dirname, '..', '..');
  return findLocalAsrPython(repoRoot, isPackaged) !== null;
}

function resolveEngineInvocation(isPackaged: boolean): {
  command: string;
  baseArgs: string[];
  env: NodeJS.ProcessEnv;
} {
  if (isPackaged) {
    const engineDir = path.join(process.resourcesPath, 'engine');
    const localPython = findLocalAsrPython(path.resolve(__dirname, '..', '..'), true);
    if (localPython) {
      // Portable offline mode: a bundled/side-loaded ASR environment wins over
      // the engine EXE so the app keeps working with no API key.
      return {
        command: localPython,
        baseArgs: ['-m', 'lamha_engine.cli'],
        env: {
          ...process.env,
          PYTHONPATH: engineDir,
          PYTHONIOENCODING: 'utf-8',
          LAMHA_FFMPEG_DIR: engineDir,
        },
      };
    }
    const exe = path.join(engineDir, 'lamha-engine.exe');
    return {
      command: exe,
      baseArgs: [],
      env: { ...process.env, LAMHA_FFMPEG_DIR: engineDir, PYTHONIOENCODING: 'utf-8' },
    };
  }
  const repoRoot = path.resolve(__dirname, '..', '..');
  const engineDir = path.join(repoRoot, 'engine');
  const python = findLocalAsrPython(repoRoot, false) ?? 'python';
  const devBinDir = path.join(repoRoot, 'engine-dist');
  const devFfmpegDir =
    process.env.LAMHA_FFMPEG_DIR ||
    (fs.existsSync(path.join(devBinDir, process.platform === 'win32' ? 'ffmpeg.exe' : 'ffmpeg'))
      ? devBinDir
      : undefined);
  return {
    command: python,
    baseArgs: ['-m', 'lamha_engine.cli'],
    env: {
      ...process.env,
      PYTHONPATH: engineDir,
      PYTHONIOENCODING: 'utf-8',
      ...(devFfmpegDir ? { LAMHA_FFMPEG_DIR: devFfmpegDir } : {}),
    },
  };
}

function runEngineCli(
  args: string[],
  isPackaged: boolean,
  onProgress: (ev: PipelineProgressEvent) => void,
  timeoutMs = 600_000,
  extraEnv: NodeJS.ProcessEnv = {}
): Promise<Record<string, unknown>> {
  const { command, baseArgs, env } = resolveEngineInvocation(isPackaged);
  return new Promise((resolve, reject) => {
    const child = spawn(command, [...baseArgs, ...args], {
      shell: false,
      windowsHide: true,
      env: { ...env, ...extraEnv },
    });

    let stdoutBuf = '';
    let stderrBuf = '';
    let resultPayload: Record<string, unknown> | null = null;
    let errorPayload: CliJsonLine['error'] | null = null;

    const timer = setTimeout(() => {
      child.kill('SIGTERM');
      reject(new Error('Local engine subprocess timed out.'));
    }, timeoutMs);

    child.stdout.on('data', (chunk: Buffer) => {
      stdoutBuf += chunk.toString('utf-8');
      const lines = stdoutBuf.split(/\r?\n/);
      stdoutBuf = lines.pop() ?? '';
      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed) continue;
        try {
          const parsed = JSON.parse(trimmed) as CliJsonLine;
          if (parsed.event === 'progress' && parsed.stage) {
            onProgress({
              stage: parsed.stage,
              percent: Number(parsed.percent ?? 0),
              detail: String(parsed.detail ?? ''),
            });
          } else if (parsed.event === 'result' && parsed.data) {
            resultPayload = parsed.data;
          } else if (parsed.event === 'error' && parsed.error) {
            errorPayload = parsed.error;
          }
        } catch {
          // Ignore non-JSON lines
        }
      }
    });

    child.stderr.on('data', (chunk: Buffer) => {
      stderrBuf += chunk.toString('utf-8');
    });

    child.on('error', (err) => {
      clearTimeout(timer);
      reject(err);
    });

    child.on('close', (code) => {
      clearTimeout(timer);
      if (code === 0 && resultPayload) {
        resolve(resultPayload);
        return;
      }
      const msg =
        errorPayload?.message?.en ??
        (stderrBuf.trim().slice(-300) || `Engine exited with code ${code}`);
      const error = new Error(msg) as EngineError;
      error.code = errorPayload?.code;
      error.messageAr = errorPayload?.message?.ar;
      error.messageFr = errorPayload?.message?.fr;
      reject(error);
    });
  });
}

export async function runFullLocalPipeline(params: {
  projectId: string;
  source: string;
  sourceKind: 'file' | 'youtube';
  dialect: string;
  openaiApiKey?: string;
  workDir: string;
  isPackaged: boolean;
  db: LocalDatabase;
  logger: AppLogger;
  onProgress: (ev: PipelineProgressEvent) => void;
}): Promise<StoredClip[]> {
  fs.mkdirSync(params.workDir, { recursive: true });
  const outputDir = path.join(params.workDir, 'clips');
  fs.mkdirSync(outputDir, { recursive: true });

  const analyzeArgs = [
    'analyze',
    '--source',
    params.source,
    '--source-kind',
    params.sourceKind,
    '--dialect',
    params.dialect,
    '--work-dir',
    params.workDir,
  ];

  if (!params.openaiApiKey) {
    // No key stored → transcribe fully offline with the local ASR engine.
    // This is the default on the developer's machine and on any build that
    // ships a local ASR environment, so a key is never requested.
    analyzeArgs.push('--proxy-url', 'local://offline', '--local-offline');
  }

  const analyzeRes = await runEngineCli(
    analyzeArgs,
    params.isPackaged,
    (ev) => {
      params.db.upsertJobProgress(
        `${params.projectId}:${ev.stage}`,
        params.projectId,
        ev.stage,
        ev.percent,
        ev.percent >= 100 ? 'completed' : 'running'
      );
      params.onProgress(ev);
    },
    30 * 60_000,
    params.openaiApiKey ? { LAMHA_OPENAI_API_KEY: params.openaiApiKey } : {}
  );

  const ingestData = analyzeRes.ingest as { media: { path: string; duration_sec: number } };
  const transcriptData = analyzeRes.transcript as {
    dialect: string;
    duration_sec: number;
    words: Array<{ word: string; start: number; end: number }>;
  };
  const clipList = analyzeRes.clips as Array<{
    start: number;
    end: number;
    title: string;
    hook: string;
    score: number;
    reason: string;
  }>;

  const transcriptPath = path.join(params.workDir, 'transcript.json');
  const transcriptJsonStr = JSON.stringify(transcriptData);
  fs.writeFileSync(transcriptPath, transcriptJsonStr, 'utf-8');
  params.db.saveTranscript(
    params.projectId,
    transcriptData.dialect,
    transcriptData.duration_sec,
    transcriptJsonStr
  );

  const storedClips: StoredClip[] = [];
  for (let i = 0; i < clipList.length; i++) {
    const c = clipList[i];
    const clipId = `clip_${String(i + 1).padStart(2, '0')}`;
    const clipJsonPath = path.join(params.workDir, `${clipId}.json`);
    fs.writeFileSync(clipJsonPath, JSON.stringify(c), 'utf-8');

    const renderRes = await runEngineCli(
      [
        'render',
        '--source',
        ingestData.media.path,
        '--clip-id',
        clipId,
        '--clip-json',
        clipJsonPath,
        '--transcript-json',
        transcriptPath,
        '--output-dir',
        outputDir,
      ],
      params.isPackaged,
      params.onProgress
    );

    const wordsInClip = formatCaptionText(
      transcriptData.words
        .filter((w) => w.start < c.end && w.end > c.start)
        .map((w) => w.word)
    );

    const stored: StoredClip = {
      id: `${params.projectId}:${clipId}`,
      projectId: params.projectId,
      clipIndex: i,
      title: c.title,
      hook: c.hook,
      reason: c.reason,
      score: c.score,
      startSec: c.start,
      endSec: c.end,
      captionText: wordsInClip || c.hook,
      mp4Path: String(renderRes.output_path),
      assPath: String(renderRes.ass_path),
    };
    params.db.saveClip(stored);
    storedClips.push(stored);
  }

  params.db.updateProjectStatus(params.projectId, 'completed');
  params.logger.info('pipeline_completed', {
    projectId: params.projectId,
    clipCount: storedClips.length,
  });

  return storedClips;
}

const LEADING_PUNCTUATION = /^[.،,؟?!:؛…»)]/;

/** Join ASR tokens without the space-before-punctuation artefact ("مزيان ؟"). */
export function formatCaptionText(tokens: string[]): string {
  let out = '';
  for (const raw of tokens) {
    const token = raw.trim();
    if (!token) continue;
    if (!out) {
      out = token;
    } else if (LEADING_PUNCTUATION.test(token)) {
      out += token;
    } else {
      out += ` ${token}`;
    }
  }
  return out;
}

export async function rerenderSingleClip(params: {
  projectId: string;
  clip: StoredClip;
  newCaptionText: string;
  sourcePath: string;
  workDir: string;
  isPackaged: boolean;
  db: LocalDatabase;
}): Promise<StoredClip> {
  const clipId = params.clip.id.split(':').pop() ?? 'clip_01';
  const clipJsonPath = path.join(params.workDir, `${clipId}.json`);
  const outputDir = path.join(params.workDir, 'clips');

  const res = await runEngineCli(
    [
      'rerender',
      '--source',
      params.sourcePath,
      '--clip-id',
      clipId,
      '--clip-json',
      clipJsonPath,
      '--caption-text',
      params.newCaptionText,
      '--output-dir',
      outputDir,
    ],
    params.isPackaged,
    () => {}
  );

  const updated: StoredClip = {
    ...params.clip,
    captionText: params.newCaptionText,
    mp4Path: String(res.output_path),
    assPath: String(res.ass_path),
  };
  params.db.saveClip(updated);
  return updated;
}

export async function zipClipsArchive(params: {
  mp4Paths: string[];
  destZipPath: string;
  isPackaged: boolean;
}): Promise<string> {
  const res = await runEngineCli(
    ['zip-clips', '--dest-zip', params.destZipPath, ...params.mp4Paths],
    params.isPackaged,
    () => {}
  );
  return String(res.zip_path);
}
