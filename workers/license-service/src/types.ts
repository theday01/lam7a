/** Shared TypeScript types for the Lamha license service Worker. */

export interface Env {
  DB: D1Database;
  HMAC_SECRET: string;
  ADMIN_TOKEN: string;
  ENVIRONMENT?: string;
}

export interface ClaimRow {
  claim_id: string;
  status: 'active' | 'revoked';
  plan: 'free' | 'full';
  created_at: number;
}

export interface IdentityRow {
  identity_hash: string;
  kind: 'hardware_id' | 'email' | 'ip_hash';
  claim_id: string;
  created_at: number;
}

export type IdentityKind = IdentityRow['kind'];

/** Body expected from POST /claim */
export interface ClaimRequestBody {
  claim_id: string;      // UUID v4, client-generated
  hardware_id_hash: string;  // SHA-256(salt + hardware_id), hex
  email_hash: string;        // SHA-256(normalized_email), hex
  plan?: 'free' | 'full';
  client_version?: string;
}

/** Successful /claim response */
export interface ClaimSuccess {
  ok: true;
  claim_id: string;
  status: 'active';
  plan: 'free' | 'full';
}

/** Error responses */
export interface ClaimError {
  ok: false;
  code: 'FREE_USED' | 'INVALID_REQUEST' | 'INVALID_SIGNATURE' |
        'STALE_TIMESTAMP' | 'REPLAY_DETECTED' | 'INTERNAL_ERROR';
  message: string;
}

export type ClaimResponse = ClaimSuccess | ClaimError;

/** GET /status response */
export interface StatusResponse {
  ok: boolean;
  claim_id: string;
  status: 'active' | 'revoked' | 'not_found';
  plan?: 'free' | 'full';
  created_at?: number;
}
