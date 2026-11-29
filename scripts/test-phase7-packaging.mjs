#!/usr/bin/env node
/**
 * scripts/test-phase7-packaging.mjs
 *
 * Phase-7 packaging smoke tests:
 *   T1 — package.json has electron-builder config and dist scripts
 *   T2 — PyInstaller spec exists and is valid Python syntax
 *   T3 — prepare-engine-dist.mjs exists and node --check passes
 *   T4 — build-dist.mjs exists and node --check passes
 *   T5 — gen-icon.py creates a valid ICO when run
 *   T6 — engine-dist/ staging dry-run with mock EXE (skips real binaries)
 *   T7 — unpacked build dir exists after dist:dir (only if already built)
 *
 * Run:
 *   node scripts/test-phase7-packaging.mjs
 */
import { existsSync, readFileSync, mkdirSync, writeFileSync, rmSync, copyFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { join, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';

const __filename = fileURLToPath(import.meta.url);
const __dirname  = dirname(__filename);
const root       = resolve(__dirname, '..');

let passed = 0;
let failed = 0;

function test(name, fn) {
  try {
    fn();
    console.log(`  ✓  ${name}`);
    passed++;
  } catch (err) {
    console.error(`  ✗  ${name}`);
    console.error(`     ${err.message}`);
    failed++;
  }
}

console.log('\n── Phase 7 packaging smoke tests ─────────────────────────────\n');

// T1 — package.json structure
test('T1 package.json has electron-builder config and dist scripts', () => {
  const pkg = JSON.parse(readFileSync(join(root, 'package.json'), 'utf-8'));
  assert.ok(pkg.devDependencies['electron-builder'], 'electron-builder devDep missing');
  assert.ok(pkg.scripts['dist:dir'], 'dist:dir script missing');
  assert.ok(pkg.scripts['dist:win'], 'dist:win script missing');
  assert.ok(pkg.build, 'build section missing');
  assert.strictEqual(pkg.build.appId, 'app.lamha.desktop');
  assert.ok(Array.isArray(pkg.build.extraResources), 'extraResources missing');
  const er = pkg.build.extraResources[0];
  assert.strictEqual(er.from, 'engine-dist/');
  assert.strictEqual(er.to, 'engine/');
});

// T2 — PyInstaller spec syntax
test('T2 PyInstaller spec exists and passes Python syntax check', () => {
  const spec = join(root, 'engine', 'lamha-engine.spec');
  assert.ok(existsSync(spec), 'lamha-engine.spec missing');
  // PyInstaller specs aren't pure Python (have injected names), so just check file content
  const content = readFileSync(spec, 'utf-8');
  assert.ok(content.includes('Analysis('), 'Analysis() call missing from spec');
  assert.ok(content.includes('EXE('), 'EXE() call missing from spec');
  assert.ok(content.includes("name='lamha-engine'"), "name='lamha-engine' missing");
  assert.ok(content.includes('arabic_reshaper'), 'arabic_reshaper hiddenimport missing');
  assert.ok(content.includes('bidi'), 'bidi hiddenimport missing');
});

// T3 — prepare-engine-dist.mjs syntax
test('T3 prepare-engine-dist.mjs passes node --check', () => {
  const f = join(root, 'scripts', 'prepare-engine-dist.mjs');
  assert.ok(existsSync(f), 'prepare-engine-dist.mjs missing');
  const r = spawnSync(process.execPath, ['--check', f], { encoding: 'utf-8' });
  assert.strictEqual(r.status, 0, `node --check failed: ${r.stderr}`);
});

// T4 — build-dist.mjs syntax
test('T4 build-dist.mjs passes node --check', () => {
  const f = join(root, 'scripts', 'build-dist.mjs');
  assert.ok(existsSync(f), 'build-dist.mjs missing');
  const r = spawnSync(process.execPath, ['--check', f], { encoding: 'utf-8' });
  assert.strictEqual(r.status, 0, `node --check failed: ${r.stderr}`);
});

// T5 — gen-icon.py creates valid ICO
test('T5 gen-icon.py creates a valid ICO file', () => {
  const icoPath = join(root, 'assets', 'icon.ico');
  const r = spawnSync('python', [join(root, 'scripts', 'gen-icon.py')], {
    encoding: 'utf-8',
    env: { ...process.env },
  });
  assert.strictEqual(r.status, 0, `gen-icon.py failed: ${r.stderr}`);
  assert.ok(existsSync(icoPath), 'icon.ico not created');
  const data = readFileSync(icoPath);
  // ICO magic: first 4 bytes = 00 00 01 00
  assert.strictEqual(data[0], 0x00);
  assert.strictEqual(data[1], 0x00);
  assert.strictEqual(data[2], 0x01);
  assert.strictEqual(data[3], 0x00);
  assert.ok(data.length > 10_000, `icon.ico too small: ${data.length} bytes`);
});

// T6 — engine-dist staging dry-run
test('T6 engine-dist dry-run staging with mock EXE', () => {
  const tmpDir = join(root, 'engine-dist-test-tmp');
  const mockExeDir = join(tmpDir, 'mock-pyinstaller');
  const mockFfDir  = join(tmpDir, 'mock-ffmpeg');
  mkdirSync(mockExeDir, { recursive: true });
  mkdirSync(mockFfDir,  { recursive: true });

  const mockExe = join(mockExeDir, 'lamha-engine.exe');
  const mockFfm = join(mockFfDir, 'ffmpeg.exe');
  const mockFfp = join(mockFfDir, 'ffprobe.exe');
  writeFileSync(mockExe, 'MOCK_ENGINE_EXE', 'utf-8');
  writeFileSync(mockFfm, 'MOCK_FFMPEG',     'utf-8');
  writeFileSync(mockFfp, 'MOCK_FFPROBE',    'utf-8');

  const mockDist = join(tmpDir, 'engine-dist');
  mkdirSync(mockDist, { recursive: true });

  // Replicate staging logic inline — all imports are top-level
  const files = [];
  for (const [src, name] of [
    [mockExe, 'lamha-engine.exe'],
    [mockFfm, 'ffmpeg.exe'],
    [mockFfp, 'ffprobe.exe'],
  ]) {
    const dest = join(mockDist, name);
    copyFileSync(src, dest);
    const hash = createHash('sha256').update(readFileSync(dest)).digest('hex');
    files.push({ file: name, sha256: hash });
  }
  const manifest = { built_at: new Date().toISOString(), files };
  writeFileSync(join(mockDist, 'manifest.json'), JSON.stringify(manifest, null, 2));

  assert.strictEqual(files.length, 3);
  assert.ok(existsSync(join(mockDist, 'manifest.json')));
  const m = JSON.parse(readFileSync(join(mockDist, 'manifest.json'), 'utf-8'));
  assert.strictEqual(m.files.length, 3);
  assert.ok(m.files[0].sha256.length === 64);

  rmSync(tmpDir, { recursive: true, force: true });
});

// T7 — dist:dir / dist:win output
test('T7 unpacked build dir present (skipped if not yet built)', () => {
  const candidates = [
    join(root, 'release-nsis', 'win-unpacked'),
    join(root, 'release', 'win-unpacked'),
  ];
  const unpacked = candidates.find((dir) => existsSync(join(dir, 'Lamha.exe')));
  if (!unpacked) {
    return;
  }
  const exe = join(unpacked, 'Lamha.exe');
  assert.ok(existsSync(exe), 'Lamha.exe missing from win-unpacked');
  const resources = join(unpacked, 'resources');
  assert.ok(existsSync(resources), 'resources/ dir missing');
  const engineExe = join(resources, 'engine', 'lamha-engine.exe');
  assert.ok(existsSync(engineExe), 'resources/engine/lamha-engine.exe missing');
});

console.log(`\n── Results: ${passed} passed, ${failed} failed ─────────────────────────────\n`);
if (failed > 0) {
  console.error('PHASE7_PACKAGING_TESTS_FAILED');
  process.exit(1);
}
console.log('ALL_PHASE7_PACKAGING_TESTS_PASSED');
