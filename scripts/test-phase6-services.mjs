import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import os from 'node:os';
import path from 'node:path';

const require = createRequire(import.meta.url);
const { getOrCreateDeviceIdentity, normalizeAndHashEmail } = require('../dist-electron/services/hardwareId.js');
const { LocalDatabase } = require('../dist-electron/services/localDb.js');

const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'lamha-phase6-'));

try {
  // 1. Hardware ID persistence in visible AppData file
  const dev1 = getOrCreateDeviceIdentity(tmpDir);
  const dev2 = getOrCreateDeviceIdentity(tmpDir);
  assert.equal(dev1.hardwareIdHash.length, 64);
  assert.equal(dev1.hardwareIdHash, dev2.hardwareIdHash);
  assert.ok(fs.existsSync(path.join(tmpDir, 'lamha-device.json')));
  assert.equal(normalizeAndHashEmail('  User@Example.COM ').length, 64);

  // 2. Local SQLite DB
  const db = new LocalDatabase(tmpDir);
  db.setSetting('ui_locale', 'ar');
  assert.equal(db.getSetting('ui_locale'), 'ar');
  db.createProject({
    id: 'proj-1',
    source: 'ep.mp4',
    sourceKind: 'file',
    dialect: 'darija',
    plan: 'full',
    workDir: path.join(tmpDir, 'work'),
  });
  db.saveClip({
    id: 'proj-1:clip_01',
    projectId: 'proj-1',
    clipIndex: 0,
    title: 'عنوان',
    hook: 'خطاف',
    reason: 'سبب',
    score: 92,
    startSec: 1,
    endSec: 25,
    captionText: 'نص تجريبي',
    mp4Path: path.join(tmpDir, 'clip_01.mp4'),
    assPath: path.join(tmpDir, 'clip_01.ass'),
  });
  assert.equal(db.getClipsForProject('proj-1').length, 1);
  db.close();
  console.log('ALL_PHASE6_SERVICE_TESTS_PASSED');
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}
