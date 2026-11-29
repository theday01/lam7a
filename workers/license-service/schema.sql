-- Lamha License Service — D1 schema
-- Run: wrangler d1 execute lamha-license-db --local --file=schema.sql

-- A claim is the atomic unit representing one "free video used" event.
-- claim_id is generated client-side as a UUID v4 and sent with the POST /claim request.
CREATE TABLE IF NOT EXISTS claims (
  claim_id   TEXT    PRIMARY KEY,
  status     TEXT    NOT NULL DEFAULT 'active'   CHECK(status IN ('active', 'revoked')),
  plan       TEXT    NOT NULL DEFAULT 'free'     CHECK(plan IN ('free', 'full')),
  created_at INTEGER NOT NULL                    -- Unix epoch seconds
);

-- Each row links one identity signal to one claim.
-- identity_hash is the PK: once a hardware-ID or email hash is committed, it
-- cannot be used for a second claim (UNIQUE enforced by PRIMARY KEY).
-- kind distinguishes the signal type for auditing; it does not relax uniqueness.
-- ip_hash rows use kind='ip_hash' and are soft-logged, never sole blockers.
CREATE TABLE IF NOT EXISTS identities (
  identity_hash TEXT    NOT NULL,
  kind          TEXT    NOT NULL CHECK(kind IN ('hardware_id', 'email', 'ip_hash')),
  claim_id      TEXT    NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
  created_at    INTEGER NOT NULL,
  PRIMARY KEY (identity_hash)        -- one hash → one claim, across all kinds
);

-- Usage ledger (cost tracking; populated by the PHP proxy, read by admin queries)
CREATE TABLE IF NOT EXISTS usage_ledger (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  claim_id    TEXT    NOT NULL,
  operation   TEXT    NOT NULL,      -- 'transcribe' | 'select_clips'
  cost_usd    REAL    NOT NULL DEFAULT 0,
  tokens_in   INTEGER,
  tokens_out  INTEGER,
  created_at  INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_identities_claim  ON identities(claim_id);
CREATE INDEX IF NOT EXISTS idx_ledger_claim      ON usage_ledger(claim_id);
CREATE INDEX IF NOT EXISTS idx_claims_created    ON claims(created_at);
