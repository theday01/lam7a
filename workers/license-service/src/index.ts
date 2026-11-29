/**
 * Lamha License Service — Cloudflare Worker entry point
 *
 * Endpoints:
 *   POST /claim                 — Create a new free-plan claim (HMAC-signed)
 *   GET  /status/:claim_id      — Query claim status (HMAC-signed)
 *   POST /admin/revoke          — Revoke a claim (admin token)
 *   GET  /admin/claims          — List recent claims (admin token)
 *   GET  /health                — Unauthenticated health check
 */

import { atomicCreateClaim, getClaimStatus, listRecentClaims, revokeClaim } from './db.js';
import { verifyHmacSignature } from './hmac.js';
import type { ClaimRequestBody, ClaimResponse, Env, StatusResponse } from './types.js';

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const HEX64_RE = /^[0-9a-f]{64}$/i;
const MAX_BODY_BYTES = 4096;

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
  });
}

function err(code: string, message: string, status = 400): Response {
  return json({ ok: false, code, message }, status);
}

async function readBody(request: Request): Promise<Uint8Array> {
  const buf = await request.arrayBuffer();
  if (buf.byteLength > MAX_BODY_BYTES) {
    throw new Error('Request body too large');
  }
  return new Uint8Array(buf);
}

async function requireHmac(
  request: Request,
  bodyBytes: Uint8Array,
  secret: string,
): Promise<Response | null> {
  const result = await verifyHmacSignature(request, bodyBytes, secret);
  if (!result.valid) {
    return err(result.code, result.message, 401);
  }
  return null;
}

function requireAdminToken(request: Request, token: string): Response | null {
  const auth = request.headers.get('Authorization') ?? '';
  if (auth !== `Bearer ${token}`) {
    return err('FORBIDDEN', 'Invalid admin token.', 403);
  }
  return null;
}

async function handleClaim(request: Request, env: Env): Promise<Response> {
  let bodyBytes: Uint8Array;
  try {
    bodyBytes = await readBody(request);
  } catch {
    return err('INVALID_REQUEST', 'Request body missing or too large.');
  }

  const authErr = await requireHmac(request, bodyBytes, env.HMAC_SECRET);
  if (authErr) return authErr;

  let body: ClaimRequestBody;
  try {
    body = JSON.parse(new TextDecoder().decode(bodyBytes)) as ClaimRequestBody;
  } catch {
    return err('INVALID_REQUEST', 'Request body is not valid JSON.');
  }

  // Validate required fields
  const { claim_id, hardware_id_hash, email_hash, plan = 'free' } = body;

  if (!claim_id || !UUID_RE.test(claim_id)) {
    return err('INVALID_REQUEST', 'claim_id must be a valid UUID v4.');
  }
  if (!hardware_id_hash || !HEX64_RE.test(hardware_id_hash)) {
    return err('INVALID_REQUEST', 'hardware_id_hash must be a 64-hex SHA-256 digest.');
  }
  if (!email_hash || !HEX64_RE.test(email_hash)) {
    return err('INVALID_REQUEST', 'email_hash must be a 64-hex SHA-256 digest.');
  }
  if (plan !== 'free' && plan !== 'full') {
    return err('INVALID_REQUEST', 'plan must be "free" or "full".');
  }

  // Derive a soft ip_hash from CF-Connecting-IP (never the sole blocker)
  const clientIp = request.headers.get('CF-Connecting-IP') ?? 'unknown';
  const ipHashBuf = await crypto.subtle.digest(
    'SHA-256',
    new TextEncoder().encode('ip:' + clientIp),
  );
  const ipHash = Array.from(new Uint8Array(ipHashBuf))
    .map(b => b.toString(16).padStart(2, '0'))
    .join('');

  const now = Math.floor(Date.now() / 1000);
  const result = await atomicCreateClaim(env.DB, {
    claimId: claim_id,
    plan,
    hardwareIdHash: hardware_id_hash,
    emailHash: email_hash,
    ipHash,
    now,
  });

  if (!result.ok) {
    const status = result.code === 'FREE_USED' ? 409 : 500;
    return json({ ok: false, code: result.code, message: result.message } satisfies ClaimResponse, status);
  }

  return json({
    ok: true,
    claim_id,
    status: 'active',
    plan,
  } satisfies ClaimResponse, 201);
}

async function handleStatus(claimId: string, request: Request, env: Env): Promise<Response> {
  // Status uses a GET body-less signature: body_sha256 = SHA-256 of empty bytes
  const authErr = await requireHmac(request, new Uint8Array(0), env.HMAC_SECRET);
  if (authErr) return authErr;

  if (!UUID_RE.test(claimId)) {
    return err('INVALID_REQUEST', 'claim_id must be a valid UUID v4.');
  }

  const status: StatusResponse = await getClaimStatus(env.DB, claimId);
  return json(status, status.ok ? 200 : 404);
}

async function handleAdminRevoke(request: Request, env: Env): Promise<Response> {
  const authErr = requireAdminToken(request, env.ADMIN_TOKEN);
  if (authErr) return authErr;

  let body: { claim_id: string };
  try {
    body = await request.json() as { claim_id: string };
  } catch {
    return err('INVALID_REQUEST', 'JSON body required.');
  }

  if (!body.claim_id || !UUID_RE.test(body.claim_id)) {
    return err('INVALID_REQUEST', 'claim_id must be a valid UUID v4.');
  }

  const changed = await revokeClaim(env.DB, body.claim_id);
  if (!changed) {
    return json({ ok: false, code: 'NOT_FOUND', message: 'Claim not found or already revoked.' }, 404);
  }
  return json({ ok: true, claim_id: body.claim_id, status: 'revoked' });
}

async function handleAdminList(request: Request, env: Env): Promise<Response> {
  const authErr = requireAdminToken(request, env.ADMIN_TOKEN);
  if (authErr) return authErr;

  const url = new URL(request.url);
  const limit = Math.min(200, parseInt(url.searchParams.get('limit') ?? '50', 10));
  const claims = await listRecentClaims(env.DB, limit);
  return json({ ok: true, count: claims.length, claims });
}

export default {
  async fetch(request: Request, env: Env, _ctx: ExecutionContext): Promise<Response> {
    const url    = new URL(request.url);
    const path   = url.pathname;
    const method = request.method;

    try {
      if (path === '/health' && method === 'GET') {
        return json({ ok: true, service: 'lamha-license', env: env.ENVIRONMENT ?? 'unknown' });
      }

      if (path === '/claim' && method === 'POST') {
        return await handleClaim(request, env);
      }

      const statusMatch = path.match(/^\/status\/([^/]+)$/);
      if (statusMatch && method === 'GET') {
        return await handleStatus(statusMatch[1], request, env);
      }

      if (path === '/admin/revoke' && method === 'POST') {
        return await handleAdminRevoke(request, env);
      }

      if (path === '/admin/claims' && method === 'GET') {
        return await handleAdminList(request, env);
      }

      return json({ ok: false, code: 'NOT_FOUND', message: `${method} ${path} not found.` }, 404);
    } catch (unexpected: unknown) {
      const msg = unexpected instanceof Error ? unexpected.message : String(unexpected);
      console.error('[worker] Unhandled error:', msg);
      return json({ ok: false, code: 'INTERNAL_ERROR', message: 'Internal server error.' }, 500);
    }
  },
} satisfies ExportedHandler<Env>;
