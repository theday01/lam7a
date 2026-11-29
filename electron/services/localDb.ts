import * as fs from 'node:fs';
import * as path from 'node:path';

// eslint-disable-next-line @typescript-eslint/no-require-imports
const { DatabaseSync } = require('node:sqlite') as {
  DatabaseSync: new (path: string) => {
    exec: (sql: string) => void;
    prepare: (sql: string) => {
      run: (...params: unknown[]) => { changes: number };
      get: (...params: unknown[]) => Record<string, unknown> | undefined;
      all: (...params: unknown[]) => Record<string, unknown>[];
    };
    close: () => void;
  };
};

export interface StoredClip {
  id: string;
  projectId: string;
  clipIndex: number;
  title: string;
  hook: string;
  reason: string;
  score: number;
  startSec: number;
  endSec: number;
  captionText: string;
  mp4Path: string;
  assPath: string;
}

export class LocalDatabase {
  private readonly db;

  constructor(userDataPath: string) {
    fs.mkdirSync(userDataPath, { recursive: true });
    const dbPath = path.join(userDataPath, 'lamha.sqlite');
    this.db = new DatabaseSync(dbPath);
    this.migrate();
  }

  private migrate(): void {
    this.db.exec(`
      PRAGMA journal_mode = WAL;
      CREATE TABLE IF NOT EXISTS projects (
        id TEXT PRIMARY KEY,
        source TEXT NOT NULL,
        source_kind TEXT NOT NULL,
        dialect TEXT NOT NULL,
        plan TEXT NOT NULL,
        status TEXT NOT NULL,
        work_dir TEXT NOT NULL,
        created_at INTEGER NOT NULL
      );
      CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        stage TEXT NOT NULL,
        progress INTEGER NOT NULL,
        status TEXT NOT NULL,
        error_code TEXT,
        updated_at INTEGER NOT NULL
      );
      CREATE TABLE IF NOT EXISTS transcripts (
        project_id TEXT PRIMARY KEY,
        dialect TEXT NOT NULL,
        duration_sec REAL NOT NULL,
        transcript_json TEXT NOT NULL,
        created_at INTEGER NOT NULL
      );
      CREATE TABLE IF NOT EXISTS clips (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        clip_index INTEGER NOT NULL,
        title TEXT NOT NULL,
        hook TEXT NOT NULL,
        reason TEXT NOT NULL,
        score REAL NOT NULL,
        start_sec REAL NOT NULL,
        end_sec REAL NOT NULL,
        caption_text TEXT NOT NULL,
        mp4_path TEXT NOT NULL,
        ass_path TEXT NOT NULL,
        updated_at INTEGER NOT NULL
      );
      CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
      );
    `);
  }

  getSetting(key: string): string | null {
    const row = this.db.prepare('SELECT value FROM settings WHERE key = ?').get(key);
    return row ? String(row.value) : null;
  }

  setSetting(key: string, value: string): void {
    this.db
      .prepare(
        'INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value'
      )
      .run(key, value);
  }

  deleteSetting(key: string): void {
    this.db.prepare('DELETE FROM settings WHERE key = ?').run(key);
  }

  createProject(project: {
    id: string;
    source: string;
    sourceKind: string;
    dialect: string;
    plan: string;
    workDir: string;
  }): void {
    this.db
      .prepare(
        'INSERT INTO projects (id, source, source_kind, dialect, plan, status, work_dir, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)'
      )
      .run(
        project.id,
        project.source,
        project.sourceKind,
        project.dialect,
        project.plan,
        'processing',
        project.workDir,
        Math.floor(Date.now() / 1000)
      );
  }

  updateProjectStatus(projectId: string, status: string): void {
    this.db.prepare('UPDATE projects SET status = ? WHERE id = ?').run(status, projectId);
  }

  upsertJobProgress(
    jobId: string,
    projectId: string,
    stage: string,
    progress: number,
    status: string,
    errorCode?: string
  ): void {
    this.db
      .prepare(
        `INSERT INTO jobs (id, project_id, stage, progress, status, error_code, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?)
         ON CONFLICT(id) DO UPDATE SET stage = excluded.stage, progress = excluded.progress, status = excluded.status, error_code = excluded.error_code, updated_at = excluded.updated_at`
      )
      .run(jobId, projectId, stage, progress, status, errorCode ?? null, Math.floor(Date.now() / 1000));
  }

  saveTranscript(projectId: string, dialect: string, durationSec: number, transcriptJson: string): void {
    this.db
      .prepare(
        `INSERT INTO transcripts (project_id, dialect, duration_sec, transcript_json, created_at)
         VALUES (?, ?, ?, ?, ?)
         ON CONFLICT(project_id) DO UPDATE SET transcript_json = excluded.transcript_json`
      )
      .run(projectId, dialect, durationSec, transcriptJson, Math.floor(Date.now() / 1000));
  }

  getTranscriptJson(projectId: string): string | null {
    const row = this.db
      .prepare('SELECT transcript_json FROM transcripts WHERE project_id = ?')
      .get(projectId);
    return row ? String(row.transcript_json) : null;
  }

  saveClip(clip: StoredClip): void {
    this.db
      .prepare(
        `INSERT INTO clips (id, project_id, clip_index, title, hook, reason, score, start_sec, end_sec, caption_text, mp4_path, ass_path, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
         ON CONFLICT(id) DO UPDATE SET caption_text = excluded.caption_text, mp4_path = excluded.mp4_path, ass_path = excluded.ass_path, updated_at = excluded.updated_at`
      )
      .run(
        clip.id,
        clip.projectId,
        clip.clipIndex,
        clip.title,
        clip.hook,
        clip.reason,
        clip.score,
        clip.startSec,
        clip.endSec,
        clip.captionText,
        clip.mp4Path,
        clip.assPath,
        Math.floor(Date.now() / 1000)
      );
  }

  getClipsForProject(projectId: string): StoredClip[] {
    const rows = this.db
      .prepare('SELECT * FROM clips WHERE project_id = ? ORDER BY clip_index ASC')
      .all(projectId);
    return rows.map((r) => ({
      id: String(r.id),
      projectId: String(r.project_id),
      clipIndex: Number(r.clip_index),
      title: String(r.title),
      hook: String(r.hook),
      reason: String(r.reason),
      score: Number(r.score),
      startSec: Number(r.start_sec),
      endSec: Number(r.end_sec),
      captionText: String(r.caption_text),
      mp4Path: String(r.mp4_path),
      assPath: String(r.ass_path),
    }));
  }

  cleanupOldProjects(maxAgeDays = 7): number {
    const cutoff = Math.floor(Date.now() / 1000) - maxAgeDays * 86400;
    const oldRows = this.db
      .prepare('SELECT id, work_dir FROM projects WHERE created_at < ?')
      .all(cutoff);
    let removed = 0;
    for (const row of oldRows) {
      const workDir = String(row.work_dir);
      if (workDir && fs.existsSync(workDir)) {
        fs.rmSync(workDir, { recursive: true, force: true });
      }
      this.db.prepare('DELETE FROM clips WHERE project_id = ?').run(row.id);
      this.db.prepare('DELETE FROM transcripts WHERE project_id = ?').run(row.id);
      this.db.prepare('DELETE FROM jobs WHERE project_id = ?').run(row.id);
      this.db.prepare('DELETE FROM projects WHERE id = ?').run(row.id);
      removed += 1;
    }
    return removed;
  }

  close(): void {
    this.db.close();
  }
}
