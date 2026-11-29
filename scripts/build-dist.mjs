#!/usr/bin/env node
/**
 * scripts/build-dist.mjs
 *
 * Full Phase-7 packaging orchestrator:
 *   1. Runs PyInstaller to produce engine/dist/lamha-engine.exe
 *   2. Assembles engine-dist/ (binaries + manifest)
 *   3. Generates assets/icon.ico if missing
 *   4. Runs `npm run build` (Vite + tsc)
 *   5. Runs electron-builder
 *
 * Usage:
 *   node scripts/build-dist.mjs [--dir]          # unpacked only
 *   node scripts/build-dist.mjs [--win]          # NSIS installer (default)
 *   node scripts/build-dist.mjs [--skip-pyinstaller]
 *   node scripts/build-dist.mjs [--skip-engine-dist]
 */
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const repoRoot = resolve(__dirname, '..');

const args = process.argv.slice(2);
const skipPyInstaller = args.includes('--skip-pyinstaller');
const skipEngineDist  = args.includes('--skip-engine-dist');
const dirOnly         = args.includes('--dir');
const winInstaller    = args.includes('--win') || (!dirOnly);

function run(cmd, cmdArgs, opts = {}) {
  const quotedArgs = cmdArgs.map((a) => (/\s/.test(a) ? `"${a}"` : a));
  console.log(`\n▶  ${cmd} ${quotedArgs.join(' ')}`);
  const result = spawnSync(cmd, quotedArgs, {
    stdio: 'inherit',
    shell: true,
    cwd: opts.cwd ?? repoRoot,
    env: { ...process.env, ...opts.env },
  });
  if (result.status !== 0) {
    console.error(`\n✗  Command failed with exit code ${result.status}`);
    process.exit(result.status ?? 1);
  }
}

// ── Step 0: generate icon if missing ─────────────────────────────────────────
const iconPath = join(repoRoot, 'assets', 'icon.ico');
if (!existsSync(iconPath)) {
  console.log('\n── Step 0: generating assets/icon.ico');
  run('python', [join(repoRoot, 'scripts', 'gen-icon.py')]);
} else {
  console.log('\n── Step 0: assets/icon.ico already exists, skipping');
}

// ── Step 1: PyInstaller ───────────────────────────────────────────────────────
const engineExe = join(repoRoot, 'engine', 'dist', 'lamha-engine.exe');
if (skipPyInstaller && existsSync(engineExe)) {
  console.log('\n── Step 1: --skip-pyinstaller, using existing lamha-engine.exe');
} else {
  console.log('\n── Step 1: PyInstaller → engine/dist/lamha-engine.exe');
  run(
    'pyinstaller',
    ['lamha-engine.spec', '--noconfirm', '--clean'],
    { cwd: join(repoRoot, 'engine') }
  );
  if (!existsSync(engineExe)) {
    console.error('✗  PyInstaller did not produce engine/dist/lamha-engine.exe');
    process.exit(1);
  }
  console.log(`✓  lamha-engine.exe produced`);
}

// ── Step 2: Assemble engine-dist/ ────────────────────────────────────────────
if (skipEngineDist) {
  console.log('\n── Step 2: --skip-engine-dist, skipping');
} else {
  console.log('\n── Step 2: assembling engine-dist/');
  run('node', [join(repoRoot, 'scripts', 'prepare-engine-dist.mjs')]);
}

// ── Step 3: npm run build ─────────────────────────────────────────────────────
console.log('\n── Step 3: npm run build (Vite + tsc)');
run('npm', ['run', 'build']);

// ── Step 4: electron-builder ──────────────────────────────────────────────────
console.log(`\n── Step 4: electron-builder ${dirOnly ? '--dir' : '--win'}`);
run('npx', ['electron-builder', dirOnly ? '--dir' : '--win']);

console.log('\n✓  Build complete. Artifacts in release/');
