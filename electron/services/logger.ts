import * as fs from 'node:fs';
import * as path from 'node:path';

export class AppLogger {
  private readonly logFile: string;

  constructor(userDataPath: string) {
    const logsDir = path.join(userDataPath, 'logs');
    fs.mkdirSync(logsDir, { recursive: true });
    this.logFile = path.join(logsDir, 'lamha.log');
  }

  getLogPath(): string {
    return this.logFile;
  }

  info(event: string, data?: Record<string, unknown>): void {
    this.write('INFO', event, data);
  }

  warn(event: string, data?: Record<string, unknown>): void {
    this.write('WARN', event, data);
  }

  error(event: string, data?: Record<string, unknown>): void {
    this.write('ERROR', event, data);
  }

  private write(level: string, event: string, data?: Record<string, unknown>): void {
    const line = JSON.stringify({
      ts: new Date().toISOString(),
      level,
      event,
      ...(data ? { data } : {}),
    });
    fs.appendFileSync(this.logFile, line + '\n', 'utf-8');
  }
}
