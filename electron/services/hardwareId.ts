import { execFileSync } from 'node:child_process';
import * as crypto from 'node:crypto';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';

export interface DeviceIdentity {
  hardwareIdHash: string;
  salt: string;
  machineSource: string;
}

function readWindowsMachineIds(): { uuid: string; diskSerial: string } {
  if (process.platform !== 'win32') {
    return { uuid: os.hostname(), diskSerial: os.arch() };
  }

  let uuid = '';
  let diskSerial = '';
  try {
    uuid = execFileSync(
      'powershell.exe',
      ['-NoProfile', '-Command', '(Get-CimInstance Win32_ComputerSystemProduct).UUID'],
      { encoding: 'utf-8', timeout: 4000, windowsHide: true }
    ).trim();
  } catch {
    uuid = '';
  }

  try {
    diskSerial = execFileSync(
      'powershell.exe',
      [
        '-NoProfile',
        '-Command',
        '(Get-CimInstance Win32_DiskDrive | Sort-Object Index | Select-Object -First 1).SerialNumber',
      ],
      { encoding: 'utf-8', timeout: 4000, windowsHide: true }
    ).trim();
  } catch {
    diskSerial = '';
  }

  return { uuid, diskSerial };
}

export function sha256Hex(value: string): string {
  return crypto.createHash('sha256').update(value, 'utf-8').digest('hex');
}

export function normalizeAndHashEmail(email: string): string {
  return sha256Hex(email.trim().toLowerCase());
}

/**
 * Generates or loads a transparent, non-hidden device identity in AppData.
 * Note: Replacing hardware/motherboard or resetting a VM ID can yield a new free claim;
 * no hidden files or anti-uninstall persistence are used.
 */
export function getOrCreateDeviceIdentity(userDataPath: string): DeviceIdentity {
  fs.mkdirSync(userDataPath, { recursive: true });
  const identityFile = path.join(userDataPath, 'lamha-device.json');

  if (fs.existsSync(identityFile)) {
    try {
      const parsed = JSON.parse(fs.readFileSync(identityFile, 'utf-8')) as Partial<DeviceIdentity>;
      if (parsed.hardwareIdHash && parsed.salt && parsed.machineSource) {
        return parsed as DeviceIdentity;
      }
    } catch {
      // Fall through to regenerate
    }
  }

  const { uuid, diskSerial } = readWindowsMachineIds();
  const fallback = `${os.hostname()}|${os.cpus()[0]?.model ?? 'cpu'}|${os.platform()}`;
  const rawFingerprint = uuid || diskSerial ? `${uuid}|${diskSerial}` : fallback;
  const machineSource = uuid || diskSerial ? 'wmi_bios_disk' : 'os_fallback';
  const salt = crypto.randomBytes(16).toString('hex');
  const hardwareIdHash = sha256Hex(`${salt}:${rawFingerprint}`);

  const identity: DeviceIdentity = { hardwareIdHash, salt, machineSource };
  fs.writeFileSync(identityFile, JSON.stringify(identity, null, 2), 'utf-8');
  return identity;
}
