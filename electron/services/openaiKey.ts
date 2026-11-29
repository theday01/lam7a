import { safeStorage } from 'electron';
import * as fs from 'node:fs';
import * as path from 'node:path';

const KEY_FILE = 'openai-key.bin';

function keyPath(userDataPath: string): string {
  return path.join(userDataPath, KEY_FILE);
}

export function isValidOpenAiKey(rawKey: string): boolean {
  const key = rawKey.trim();
  return key.startsWith('sk-') && key.length >= 20 && !/\s/.test(key);
}

/**
 * Stores the user's own OpenAI key. On Windows this is DPAPI-encrypted via
 * Electron safeStorage; the plain fallback only exists for systems without an
 * OS keychain, and is never written into SQLite or logs.
 */
export function saveOpenAiKey(userDataPath: string, rawKey: string): void {
  const apiKey = rawKey.trim();
  if (!isValidOpenAiKey(apiKey)) {
    throw new Error('Invalid OpenAI API key');
  }
  const payload = safeStorage.isEncryptionAvailable()
    ? safeStorage.encryptString(apiKey)
    : Buffer.from(apiKey, 'utf-8');
  fs.writeFileSync(keyPath(userDataPath), payload);
}

export function loadOpenAiKey(userDataPath: string): string {
  const file = keyPath(userDataPath);
  if (!fs.existsSync(file)) {
    return '';
  }
  try {
    const raw = fs.readFileSync(file);
    let value = raw.toString('utf-8');
    if (safeStorage.isEncryptionAvailable()) {
      try {
        value = safeStorage.decryptString(raw);
      } catch {
        // Key written before encryption was available.
      }
    }
    const apiKey = value.trim();
    return isValidOpenAiKey(apiKey) ? apiKey : '';
  } catch {
    return '';
  }
}

export function clearOpenAiKey(userDataPath: string): void {
  fs.rmSync(keyPath(userDataPath), { force: true });
}

export function maskOpenAiKey(apiKey: string): string {
  const key = apiKey.trim();
  return key ? `sk-…${key.slice(-4)}` : '';
}
