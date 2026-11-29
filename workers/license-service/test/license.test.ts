import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { describe, it } from 'node:test';
import { fileURLToPath } from 'node:url';
import worker from '../src/index.js';
import type { Env } from '../src/types.js';

const HMAC_SECRET = 'test-license-hmac-secret-phase4';
const ADMIN_TOKEN = 'test-admin-token-phase4';

/**
 * Lightweight D1Database adapter backed by Node 24's built-in SQLite engine.
 * Executes schema.sql directly and runs batch() inside BEGIN...COMMIT/ROLLBACK
 * so UNIQUE constraint atomicity is tested against real SQLite.
 */
function createTestD1(): D1Database {
  const db = new DatabaseSync(':memory:');
  const thisDir = path.dirname(fileURLToPath(import.meta.url));
  const schemaPath = path.resolve(thisDir, '../../schema.sql');
  db.exec(fs.readFileSync(schemaPath, 'utf-8'));

  class MockPrepared {
    private params: unknown[] = [];
    constructor(private sql: string) {}
    bind(...values: unknown[]) {
      this.params = values;
      return this as unknown as D1PreparedStatement;
    }
    async first<T = unknown>(): Promise<T | null> {
      const stmt = db.prepare(this.sql);
      const row = stmt.get(...(this.params as any[])) as T | undefined;
      return row ?? null;
    }
    async all<T = unknown>(): Promise<D1Result<T>> {
      const stmt = db.prepare(this.sql);
      const rows = stmt.all(...(this.params as any[])) as T[];
      return { results: rows, success: true, meta: {} as D1Result['meta'] };
    }
    async run(): Promise<D1Result> {
      const stmt = db.prepare(this.sql);
      const info = stmt.run(...(this.params as any[]));
      return {
        results: [],
        success: true,
        meta: { changes: Number(info.changes) } as D1Result['meta'],
      };
    }
    _execSync(): void {
      const stmt = db.prepare(this.sql);
      stmt.run(...(this.params as any[]));
    }
  }

  return {
    prepare(query: string) {
      return new MockPrepared(query) as unknown as D1PreparedStatement;
    },
    async batch<T = unknown>(statements: D1PreparedStatement[]): Promise<D1Result<T>[]> {
      db.exec('BEGIN IMMEDIATE');
      try {
        const out: D1Result<T>[] = [];
        for (const stmt of statements) {
          (stmt as unknown as MockPrepared)._execSync();
          out.push({ results: [], success: true, meta: {} as D1Result['meta'] });
        }
        db.exec('COMMIT');
        return out;
      } catch (err) {
        db.exec('ROLLBACK');
        throw err;
      }
    },
    async exec(query: string): Promise<D1ExecResult> {
      db.exec(query);
      return { count: 1, duration: 0 };
    },
    async dump(): Promise<ArrayBuffer> {
      return new ArrayBuffer(0);
    },
  } as unknown as D1Database;
}

function sha256Hex(input: string | Uint8Array): string {
  return crypto.createHash('sha256').update(input).digest('hex');
}

function signHeaders(
  method: string,
  pathname: string,
  bodyBytes: Uint8Array,
  options?: { timestamp?: string; nonce?: string; secret?: string },
): Record<string, string> {
  const ts = options?.timestamp ?? String(Math.floor(Date.now() / 1000));
  const nonce = options?.nonce ?? crypto.randomBytes(16).toString('hex');
  const secret = options?.secret ?? HMAC_SECRET;
  const bodyHash = sha256Hex(bodyBytes);
  const canonical = `${ts}\n${nonce}\n${method.toUpperCase()}\n${pathname}\n${bodyHash}`;
  const sig = crypto.createHmac('sha256', secret).update(canonical).digest('hex');
  return {
    'X-Lamha-Timestamp': ts,
    'X-Lamha-Nonce': nonce,
    'X-Lamha-Signature': sig,
  };
}

function makeEnv(db?: D1Database): Env {
  return {
    DB: db ?? createTestD1(),
    HMAC_SECRET,
    ADMIN_TOKEN,
    ENVIRONMENT: 'test',
  };
}

const ctx = {} as ExecutionContext;

describe('Lamha License Service (Phase 4)', () => {
  it('GET /health returns 200', async () => {
    const res = await worker.fetch(new Request('https://license.lamha.test/health'), makeEnv(), ctx);
    assert.equal(res.status, 200);
    const data = (await res.json()) as { ok: boolean; service: string };
    assert.equal(data.ok, true);
    assert.equal(data.service, 'lamha-license');
  });

  it('POST /claim succeeds once and GET /status/:id returns active', async () => {
    const env = makeEnv();
    const claimId = crypto.randomUUID();
    const payload = JSON.stringify({
      claim_id: claimId,
      hardware_id_hash: sha256Hex('hw-1'),
      email_hash: sha256Hex('user1@example.com'),
      plan: 'free',
    });
    const bodyBytes = new TextEncoder().encode(payload);

    const claimReq = new Request('https://license.lamha.test/claim', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'CF-Connecting-IP': '196.12.1.1',
        ...signHeaders('POST', '/claim', bodyBytes),
      },
      body: bodyBytes,
    });

    const claimRes = await worker.fetch(claimReq, env, ctx);
    assert.equal(claimRes.status, 201);
    const claimBody = (await claimRes.json()) as { ok: boolean; claim_id: string; status: string };
    assert.equal(claimBody.ok, true);
    assert.equal(claimBody.claim_id, claimId);

    const statusReq = new Request(`https://license.lamha.test/status/${claimId}`, {
      method: 'GET',
      headers: signHeaders('GET', `/status/${claimId}`, new Uint8Array(0)),
    });
    const statusRes = await worker.fetch(statusReq, env, ctx);
    assert.equal(statusRes.status, 200);
    const statusBody = (await statusRes.json()) as { ok: boolean; status: string; plan: string };
    assert.equal(statusBody.ok, true);
    assert.equal(statusBody.status, 'active');
    assert.equal(statusBody.plan, 'free');
  });

  it('denies second claim with same hardware_id_hash and rolls back email_hash atomically', async () => {
    const env = makeEnv();
    const hwHash = sha256Hex('hw-shared');

    const firstClaimId = crypto.randomUUID();
    const firstBody = new TextEncoder().encode(
      JSON.stringify({
        claim_id: firstClaimId,
        hardware_id_hash: hwHash,
        email_hash: sha256Hex('first@example.com'),
        plan: 'free',
      }),
    );
    const firstRes = await worker.fetch(
      new Request('https://license.lamha.test/claim', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...signHeaders('POST', '/claim', firstBody) },
        body: firstBody,
      }),
      env,
      ctx,
    );
    assert.equal(firstRes.status, 201);

    // Second claim: same hardware ID, NEW email -> must fail FREE_USED and roll back claim + email!
    const secondClaimId = crypto.randomUUID();
    const secondEmailHash = sha256Hex('second@example.com');
    const secondBody = new TextEncoder().encode(
      JSON.stringify({
        claim_id: secondClaimId,
        hardware_id_hash: hwHash,
        email_hash: secondEmailHash,
        plan: 'free',
      }),
    );
    const secondRes = await worker.fetch(
      new Request('https://license.lamha.test/claim', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...signHeaders('POST', '/claim', secondBody) },
        body: secondBody,
      }),
      env,
      ctx,
    );
    assert.equal(secondRes.status, 409);
    const errBody = (await secondRes.json()) as { ok: boolean; code: string };
    assert.equal(errBody.ok, false);
    assert.equal(errBody.code, 'FREE_USED');

    // Verify atomicity: secondClaimId was rolled back and does NOT exist in claims
    const statusRes = await worker.fetch(
      new Request(`https://license.lamha.test/status/${secondClaimId}`, {
        method: 'GET',
        headers: signHeaders('GET', `/status/${secondClaimId}`, new Uint8Array(0)),
      }),
      env,
      ctx,
    );
    assert.equal(statusRes.status, 404);
  });

  it('denies second claim with same email_hash even on a different hardware_id_hash', async () => {
    const env = makeEnv();
    const emailHash = sha256Hex('repeat@example.com');

    const b1 = new TextEncoder().encode(
      JSON.stringify({
        claim_id: crypto.randomUUID(),
        hardware_id_hash: sha256Hex('hw-a'),
        email_hash: emailHash,
      }),
    );
    const r1 = await worker.fetch(
      new Request('https://license.lamha.test/claim', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...signHeaders('POST', '/claim', b1) },
        body: b1,
      }),
      env,
      ctx,
    );
    assert.equal(r1.status, 201);

    const b2 = new TextEncoder().encode(
      JSON.stringify({
        claim_id: crypto.randomUUID(),
        hardware_id_hash: sha256Hex('hw-b'),
        email_hash: emailHash,
      }),
    );
    const r2 = await worker.fetch(
      new Request('https://license.lamha.test/claim', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...signHeaders('POST', '/claim', b2) },
        body: b2,
      }),
      env,
      ctx,
    );
    assert.equal(r2.status, 409);
    const body = (await r2.json()) as { code: string };
    assert.equal(body.code, 'FREE_USED');
  });

  it('allows two different users on the same shared IP (ip_hash is soft signal only)', async () => {
    const env = makeEnv();
    for (const user of ['u1', 'u2']) {
      const body = new TextEncoder().encode(
        JSON.stringify({
          claim_id: crypto.randomUUID(),
          hardware_id_hash: sha256Hex(`hw-${user}`),
          email_hash: sha256Hex(`${user}@example.com`),
        }),
      );
      const res = await worker.fetch(
        new Request('https://license.lamha.test/claim', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'CF-Connecting-IP': '105.66.77.88',
            ...signHeaders('POST', '/claim', body),
          },
          body,
        }),
        env,
        ctx,
      );
      assert.equal(res.status, 201);
    }
  });

  it('rejects invalid HMAC, stale timestamp, and replayed nonce', async () => {
    const env = makeEnv();
    const body = new TextEncoder().encode(
      JSON.stringify({
        claim_id: crypto.randomUUID(),
        hardware_id_hash: sha256Hex('hw-sec'),
        email_hash: sha256Hex('sec@example.com'),
      }),
    );

    // Invalid secret
    const badSig = await worker.fetch(
      new Request('https://license.lamha.test/claim', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...signHeaders('POST', '/claim', body, { secret: 'wrong-secret' }),
        },
        body,
      }),
      env,
      ctx,
    );
    assert.equal(badSig.status, 401);

    // Stale timestamp (10 minutes old)
    const staleTs = String(Math.floor(Date.now() / 1000) - 600);
    const staleRes = await worker.fetch(
      new Request('https://license.lamha.test/claim', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...signHeaders('POST', '/claim', body, { timestamp: staleTs }),
        },
        body,
      }),
      env,
      ctx,
    );
    assert.equal(staleRes.status, 401);
    assert.equal(((await staleRes.json()) as { code: string }).code, 'STALE_TIMESTAMP');

    // Replay nonce
    const fixedNonce = crypto.randomBytes(16).toString('hex');
    const hdrs = signHeaders('POST', '/claim', body, { nonce: fixedNonce });
    const first = await worker.fetch(
      new Request('https://license.lamha.test/claim', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...hdrs },
        body,
      }),
      env,
      ctx,
    );
    assert.equal(first.status, 201);

    const replay = await worker.fetch(
      new Request('https://license.lamha.test/claim', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...hdrs },
        body,
      }),
      env,
      ctx,
    );
    assert.equal(replay.status, 401);
    assert.equal(((await replay.json()) as { code: string }).code, 'REPLAY_DETECTED');
  });

  it('fails closed (HTTP 500 INTERNAL_ERROR) when D1 is unavailable', async () => {
    const brokenDb = {
      prepare() {
        return { bind: () => this };
      },
      async batch() {
        throw new Error('D1 connection lost');
      },
    } as unknown as D1Database;

    const body = new TextEncoder().encode(
      JSON.stringify({
        claim_id: crypto.randomUUID(),
        hardware_id_hash: sha256Hex('hw-fail'),
        email_hash: sha256Hex('fail@example.com'),
      }),
    );
    const res = await worker.fetch(
      new Request('https://license.lamha.test/claim', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...signHeaders('POST', '/claim', body) },
        body,
      }),
      makeEnv(brokenDb),
      ctx,
    );
    assert.equal(res.status, 500);
    const data = (await res.json()) as { ok: boolean; code: string };
    assert.equal(data.ok, false);
    assert.equal(data.code, 'INTERNAL_ERROR');
  });

  it('admin /admin/revoke revokes an active claim and requires bearer token', async () => {
    const env = makeEnv();
    const claimId = crypto.randomUUID();
    const body = new TextEncoder().encode(
      JSON.stringify({
        claim_id: claimId,
        hardware_id_hash: sha256Hex('hw-adm'),
        email_hash: sha256Hex('adm@example.com'),
      }),
    );
    await worker.fetch(
      new Request('https://license.lamha.test/claim', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...signHeaders('POST', '/claim', body) },
        body,
      }),
      env,
      ctx,
    );

    const unauth = await worker.fetch(
      new Request('https://license.lamha.test/admin/revoke', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ claim_id: claimId }),
      }),
      env,
      ctx,
    );
    assert.equal(unauth.status, 403);

    const okRes = await worker.fetch(
      new Request('https://license.lamha.test/admin/revoke', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${ADMIN_TOKEN}`,
        },
        body: JSON.stringify({ claim_id: claimId }),
      }),
      env,
      ctx,
    );
    assert.equal(okRes.status, 200);

    const statusRes = await worker.fetch(
      new Request(`https://license.lamha.test/status/${claimId}`, {
        method: 'GET',
        headers: signHeaders('GET', `/status/${claimId}`, new Uint8Array(0)),
      }),
      env,
      ctx,
    );
    assert.equal(((await statusRes.json()) as { status: string }).status, 'revoked');
  });
});
