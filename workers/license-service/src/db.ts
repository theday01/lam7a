/**
 * D1 data-access layer for the Lamha license service.
 *
 * Atomicity guarantee:
 *   D1 does not expose explicit BEGIN/COMMIT, but db.batch() runs all statements
 *   in a single implicit transaction. If any statement fails (e.g. UNIQUE violation
 *   on identities.identity_hash), the whole batch rolls back and we return FREE_USED.
 */

import type { ClaimRow, IdentityKind, IdentityRow, StatusResponse } from './types.js';

export async function atomicCreateClaim(
  db: D1Database,
  {
    claimId,
    plan,
    hardwareIdHash,
    emailHash,
    ipHash,
    now,
  }: {
    claimId: string;
    plan: 'free' | 'full';
    hardwareIdHash: string;
    emailHash: string;
    ipHash: string;
    now: number;
  },
): Promise<{ ok: true } | { ok: false; code: 'FREE_USED' | 'INTERNAL_ERROR'; message: string }> {
  const insertClaim = db
    .prepare('INSERT INTO claims (claim_id, status, plan, created_at) VALUES (?, ?, ?, ?)')
    .bind(claimId, 'active', plan, now);

  const insertHardware = db
    .prepare('INSERT INTO identities (identity_hash, kind, claim_id, created_at) VALUES (?, ?, ?, ?)')
    .bind(hardwareIdHash, 'hardware_id' satisfies IdentityKind, claimId, now);

  const insertEmail = db
    .prepare('INSERT INTO identities (identity_hash, kind, claim_id, created_at) VALUES (?, ?, ?, ?)')
    .bind(emailHash, 'email' satisfies IdentityKind, claimId, now);

  // ip_hash: soft signal — included in batch for logging but its UNIQUE collision
  // should NOT block the claim. We therefore do an INSERT OR IGNORE for ip_hash.
  const insertIp = db
    .prepare('INSERT OR IGNORE INTO identities (identity_hash, kind, claim_id, created_at) VALUES (?, ?, ?, ?)')
    .bind(ipHash, 'ip_hash' satisfies IdentityKind, claimId, now);

  try {
    await db.batch([insertClaim, insertHardware, insertEmail, insertIp]);
    return { ok: true };
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    // D1 surfaces SQLite UNIQUE violations as errors containing "UNIQUE constraint failed"
    if (msg.includes('UNIQUE constraint failed')) {
      return { ok: false, code: 'FREE_USED', message: 'Free video quota already used for this identity.' };
    }
    // Any other DB error (disk full, corrupted, etc.) — fail safely
    console.error('[license-db] atomicCreateClaim error:', msg);
    return { ok: false, code: 'INTERNAL_ERROR', message: 'Database error during claim creation.' };
  }
}

export async function getClaimStatus(
  db: D1Database,
  claimId: string,
): Promise<StatusResponse> {
  const row = await db
    .prepare('SELECT claim_id, status, plan, created_at FROM claims WHERE claim_id = ?')
    .bind(claimId)
    .first<ClaimRow>();

  if (!row) {
    return { ok: false, claim_id: claimId, status: 'not_found' };
  }

  return {
    ok: true,
    claim_id: row.claim_id,
    status: row.status,
    plan: row.plan,
    created_at: row.created_at,
  };
}

export async function getClaimByIdentityHash(
  db: D1Database,
  identityHash: string,
): Promise<IdentityRow | null> {
  return db
    .prepare('SELECT * FROM identities WHERE identity_hash = ?')
    .bind(identityHash)
    .first<IdentityRow>();
}

export async function revokeClaim(
  db: D1Database,
  claimId: string,
): Promise<boolean> {
  const result = await db
    .prepare("UPDATE claims SET status = 'revoked' WHERE claim_id = ? AND status = 'active'")
    .bind(claimId)
    .run();
  return (result.meta.changes ?? 0) > 0;
}

export async function listRecentClaims(
  db: D1Database,
  limit = 50,
): Promise<ClaimRow[]> {
  const result = await db
    .prepare('SELECT claim_id, status, plan, created_at FROM claims ORDER BY created_at DESC LIMIT ?')
    .bind(limit)
    .all<ClaimRow>();
  return result.results;
}
