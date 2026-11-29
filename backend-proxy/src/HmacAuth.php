<?php

declare(strict_types=1);

namespace LamhaProxy;

final class HmacAuth
{
    public const REPLAY_WINDOW_SEC = 300;

    public static function signCanonical(
        string $secret,
        string $timestamp,
        string $nonce,
        string $method,
        string $path,
        string $bodyBytes,
    ): string {
        $bodyHash = hash('sha256', $bodyBytes);
        $canonical = "{$timestamp}\n{$nonce}\n" . strtoupper($method) . "\n{$path}\n{$bodyHash}";
        return hash_hmac('sha256', $canonical, $secret);
    }

    /**
     * @param array<string, string> $headers Lowercase-keyed headers
     * @return array{ok: true} | array{ok: false, code: string, message: string}
     */
    public static function verifyRequest(
        array $headers,
        string $method,
        string $path,
        string $bodyBytes,
        string $secret,
        Storage $storage,
        int $now,
    ): array {
        if ($secret === '') {
            return ['ok' => false, 'code' => 'SERVER_MISCONFIGURED', 'message' => 'HMAC secret not configured'];
        }

        $ts = $headers['x-lamha-timestamp'] ?? '';
        $nonce = $headers['x-lamha-nonce'] ?? '';
        $sig = strtolower($headers['x-lamha-signature'] ?? '');

        if ($ts === '' || $nonce === '' || $sig === '') {
            return ['ok' => false, 'code' => 'MISSING_AUTH', 'message' => 'Missing HMAC headers'];
        }

        if (!ctype_digit($ts)) {
            return ['ok' => false, 'code' => 'INVALID_TIMESTAMP', 'message' => 'Invalid timestamp'];
        }

        $tsInt = (int) $ts;
        if (abs($now - $tsInt) > self::REPLAY_WINDOW_SEC) {
            return ['ok' => false, 'code' => 'STALE_TIMESTAMP', 'message' => 'Timestamp outside replay window'];
        }

        $expected = self::signCanonical($secret, $ts, $nonce, $method, $path, $bodyBytes);
        if (!hash_equals($expected, $sig)) {
            return ['ok' => false, 'code' => 'INVALID_SIGNATURE', 'message' => 'HMAC signature mismatch'];
        }

        if (!$storage->consumeNonce($nonce, $now, self::REPLAY_WINDOW_SEC)) {
            return ['ok' => false, 'code' => 'REPLAY_DETECTED', 'message' => 'Nonce already used'];
        }

        return ['ok' => true];
    }
}
