<?php

declare(strict_types=1);

namespace LamhaProxy;

use PDO;

final class Storage
{
    private PDO $pdo;

    public function __construct(string $dbPath)
    {
        $dir = dirname($dbPath);
        if (!is_dir($dir)) {
            mkdir($dir, 0750, true);
        }

        $this->pdo = new PDO('sqlite:' . $dbPath, null, null, [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
        ]);
        $this->pdo->exec('PRAGMA journal_mode=WAL;');
        $this->pdo->exec('PRAGMA busy_timeout=3000;');
        $this->migrate();
    }

    private function migrate(): void
    {
        $this->pdo->exec(
            'CREATE TABLE IF NOT EXISTS seen_nonces (
                nonce TEXT PRIMARY KEY,
                expires_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_nonces_exp ON seen_nonces(expires_at);

            CREATE TABLE IF NOT EXISTS rate_limits (
                bucket_key TEXT NOT NULL,
                window_start INTEGER NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (bucket_key, window_start)
            );

            CREATE TABLE IF NOT EXISTS usage_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                claim_id TEXT NOT NULL,
                operation TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                duration_sec REAL NOT NULL DEFAULT 0,
                tokens_in INTEGER NOT NULL DEFAULT 0,
                tokens_out INTEGER NOT NULL DEFAULT 0,
                cost_usd REAL NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_ledger_claim ON usage_ledger(claim_id);'
        );
    }

    public function consumeNonce(string $nonce, int $now, int $ttlSec = 300): bool
    {
        // Opportunistically prune expired nonces
        $prune = $this->pdo->prepare('DELETE FROM seen_nonces WHERE expires_at < ?');
        $prune->execute([$now]);

        try {
            $stmt = $this->pdo->prepare('INSERT INTO seen_nonces (nonce, expires_at) VALUES (?, ?)');
            $stmt->execute([$nonce, $now + $ttlSec]);
            return true;
        } catch (\PDOException) {
            return false;
        }
    }

    public function checkRateLimit(string $bucketKey, int $limitPerMinute, int $now): bool
    {
        $windowStart = intdiv($now, 60) * 60;
        $this->pdo->beginTransaction();
        try {
            $upsert = $this->pdo->prepare(
                'INSERT INTO rate_limits (bucket_key, window_start, count)
                 VALUES (?, ?, 1)
                 ON CONFLICT(bucket_key, window_start) DO UPDATE SET count = count + 1'
            );
            $upsert->execute([$bucketKey, $windowStart]);

            $select = $this->pdo->prepare(
                'SELECT count FROM rate_limits WHERE bucket_key = ? AND window_start = ?'
            );
            $select->execute([$bucketKey, $windowStart]);
            $count = (int) ($select->fetchColumn() ?: 0);

            // Prune old windows
            $prune = $this->pdo->prepare('DELETE FROM rate_limits WHERE window_start < ?');
            $prune->execute([$windowStart - 300]);

            $this->pdo->commit();
            return $count <= $limitPerMinute;
        } catch (\Throwable $e) {
            $this->pdo->rollBack();
            throw $e;
        }
    }

    public function recordUsage(
        string $claimId,
        string $operation,
        string $provider,
        string $model,
        float $durationSec,
        int $tokensIn,
        int $tokensOut,
        float $costUsd,
        int $now,
    ): void {
        $stmt = $this->pdo->prepare(
            'INSERT INTO usage_ledger (claim_id, operation, provider, model, duration_sec, tokens_in, tokens_out, cost_usd, created_at)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)'
        );
        $stmt->execute([
            $claimId,
            $operation,
            $provider,
            $model,
            $durationSec,
            $tokensIn,
            $tokensOut,
            $costUsd,
            $now,
        ]);
    }

    /**
     * @return list<array<string, mixed>>
     */
    public function getLedgerForClaim(string $claimId): array
    {
        $stmt = $this->pdo->prepare('SELECT * FROM usage_ledger WHERE claim_id = ? ORDER BY id ASC');
        $stmt->execute([$claimId]);
        return $stmt->fetchAll();
    }
}
