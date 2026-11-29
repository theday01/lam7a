#!/usr/bin/env node
/**
 * scripts/prepare-engine-dist.mjs
 *
 * Assembles engine-dist/ before electron-builder runs:
 *   1. Copies lamha-engine.exe from PyInstaller output  (engine/dist/)
 *   2. Copies ffmpeg.exe + ffprobe.exe from C:\ffmpeg\bin\
 *   3. Writes engine-dist/manifest.json with SHA-256 of every binary
 *
 * Usage:
 *   node scripts/prepare-engine-dist.mjs [--ffmpeg-dir <path>]
 *
 * Env overrides:
 *   LAMHA_FFMPEG_DIR   override ffmpeg directory (default C:\ffmpeg\bin)
 *   LAMHA_ENGINE_EXE   override path to lamha-engine.exe
 */
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, copyFileSync, readFileSync, writeFileSync, readdirSync } from 'node:fs';
import { join, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const repoRoot = resolve(__dirname, '..');

// ── Parse CLI args ────────────────────────────────────────────────────────────
const args = process.argv.slice(2);
let ffmpegDirOverride = null;
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--ffmpeg-dir' && args[i + 1]) ffmpegDirOverride = args[++i];
}

const FFMPEG_DIR =
  ffmpegDirOverride ??
  process.env.LAMHA_FFMPEG_DIR ??
  'C:\\ffmpeg\\bin';

const ENGINE_EXE =
  process.env.LAMHA_ENGINE_EXE ??
  join(repoRoot, 'engine', 'dist', 'lamha-engine.exe');

const ENGINE_DIST = join(repoRoot, 'engine-dist');

// ── Helpers ───────────────────────────────────────────────────────────────────
function sha256(filePath) {
  const data = readFileSync(filePath);
  return createHash('sha256').update(data).digest('hex');
}

function copyBinary(src, destDir, label) {
  if (!existsSync(src)) {
    console.error(`[prepare-engine-dist] MISSING ${label}: ${src}`);
    process.exit(1);
  }
  const dest = join(destDir, src.replace(/\\/g, '/').split('/').pop());
  copyFileSync(src, dest);
  const hash = sha256(dest);
  console.log(`  ✓ ${label.padEnd(20)} ${hash.slice(0, 16)}…`);
  return { file: dest.split('\\').pop(), sha256: hash };
}

// ── Main ──────────────────────────────────────────────────────────────────────
mkdirSync(ENGINE_DIST, { recursive: true });
console.log(`\n[prepare-engine-dist] assembling → ${ENGINE_DIST}\n`);

const manifest = { built_at: new Date().toISOString(), sha256: {}, files: [] };

// 1. Python engine EXE
const engineEntry = copyBinary(ENGINE_EXE, ENGINE_DIST, 'lamha-engine.exe');
manifest.files.push(engineEntry);
manifest.sha256[engineEntry.file] = engineEntry.sha256;

// 2. FFmpeg binaries
for (const bin of ['ffmpeg.exe', 'ffprobe.exe']) {
  const entry = copyBinary(join(FFMPEG_DIR, bin), ENGINE_DIST, bin);
  manifest.files.push(entry);
  manifest.sha256[entry.file] = entry.sha256;
}

// 3. Bundled caption fonts (libass needs them next to the engine)
const fontsSrc = join(repoRoot, 'engine', 'fonts');
const fontsDest = join(ENGINE_DIST, 'fonts');
if (!existsSync(fontsSrc)) {
  console.error(`[prepare-engine-dist] MISSING caption fonts: ${fontsSrc}`);
  process.exit(1);
}
mkdirSync(fontsDest, { recursive: true });
for (const entry of readdirSync(fontsSrc)) {
  copyFileSync(join(fontsSrc, entry), join(fontsDest, entry));
  console.log(`  ✓ fonts/${entry}`);
}

// 4. Write manifest
const manifestPath = join(ENGINE_DIST, 'manifest.json');
writeFileSync(manifestPath, JSON.stringify(manifest, null, 2), 'utf-8');
console.log(`\n  ✓ manifest.json written\n`);
console.log(`[prepare-engine-dist] done — ${manifest.files.length} binaries + caption fonts staged.\n`);
