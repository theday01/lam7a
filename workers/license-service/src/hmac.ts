/**
 * HMAC-SHA256 verification for Lamha desktop → Worker requests.
 *
 * Canonical signed string (each field on its own line):
 *   {timestamp}\n{nonce}\n{method}\n{path}\n{body_sha256_hex}
 *
 * Header names (sent by the PHP proxy and desktop app):
 *   X-Lamha-Timestamp   — Unix epoch seconds (string)
 *   X-Lamha-Nonce       — 32-hex random nonce (must be globally unique)
 *   X-Lamha-Signature   — HMAC-SHA256 hex of the canonical string
 */

export const REPLAY_WINDOW_SEC = 300; // 5 minutes

/** In-memory nonce cache (per Worker isolate). Wraps on restart — acceptable. */
const seenNonces = new Set<string>();

export async function verifyHmacSignature(
  request: Request,
  bodyBytes: Uint8Array,
  secret: string,
): Promise<{ valid: true } | { valid: false; code: string; message: string }> {
  const ts    = request.headers.get('X-Lamha-Timestamp') ?? '';
  const nonce = request.headers.get('X-Lamha-Nonce') ?? '';
  const sig   = request.headers.get('X-Lamha-Signature') ?? '';

  if (!ts || !nonce || !sig) {
    return { valid: false, code: 'INVALID_SIGNATURE', message: 'Missing HMAC headers.' };
  }

  const tsInt = parseInt(ts, 10);
  if (isNaN(tsInt)) {
    return { valid: false, code: 'INVALID_SIGNATURE', message: 'Non-numeric timestamp.' };
  }

  const now = Math.floor(Date.now() / 1000);
  if (Math.abs(now - tsInt) > REPLAY_WINDOW_SEC) {
    return { valid: false, code: 'STALE_TIMESTAMP', message: 'Request timestamp is stale.' };
  }

  if (seenNonces.has(nonce)) {
    return { valid: false, code: 'REPLAY_DETECTED', message: 'Nonce already used.' };
  }

  // Compute expected signature
  const bodyHash = await sha256Hex(bodyBytes);
  const url      = new URL(request.url);
  const canonical = `${ts}\n${nonce}\n${request.method.toUpperCase()}\n${url.pathname}\n${bodyHash}`;

  const keyMaterial = await crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(secret),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign'],
  );
  const sigBytes = await crypto.subtle.sign('HMAC', keyMaterial, new TextEncoder().encode(canonical));
  const expected = bufToHex(sigBytes);

  if (!timingSafeEqual(expected, sig.toLowerCase())) {
    return { valid: false, code: 'INVALID_SIGNATURE', message: 'HMAC signature mismatch.' };
  }

  seenNonces.add(nonce);
  // Prune old nonces periodically to prevent unbounded growth per isolate
  if (seenNonces.size > 50_000) {
    const iter = seenNonces.values();
    for (let i = 0; i < 10_000; i++) seenNonces.delete(iter.next().value as string);
  }

  return { valid: true };
}

export async function sha256Hex(data: Uint8Array | string): Promise<string> {
  const bytes = typeof data === 'string' ? new TextEncoder().encode(data) : data;
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return bufToHex(digest);
}

function bufToHex(buf: ArrayBuffer): string {
  return Array.from(new Uint8Array(buf))
    .map(b => b.toString(16).padStart(2, '0'))
    .join('');
}

/** Constant-time string comparison to prevent timing attacks. */
function timingSafeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}
