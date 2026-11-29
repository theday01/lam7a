<?php

declare(strict_types=1);

namespace LamhaProxy;

final class LicenseClient
{
    public function __construct(
        private readonly string $baseUrl,
        private readonly string $hmacSecret,
    ) {
    }

    /**
     * Forward atomic free-claim reservation to Cloudflare Worker /claim.
     *
     * @param array<string, mixed> $payload
     * @return array{status: int, body: array<string, mixed>}
     */
    public function createClaim(array $payload, string $clientIp): array
    {
        if ($this->baseUrl === '' || $this->hmacSecret === '') {
            return [
                'status' => 503,
                'body' => ['ok' => false, 'code' => 'LICENSE_SERVICE_UNREACHABLE', 'message' => 'License service not configured'],
            ];
        }

        $path = '/claim';
        $bodyJson = json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) ?: '{}';
        return $this->request('POST', $path, $bodyJson, [
            'Content-Type: application/json',
            'CF-Connecting-IP: ' . $clientIp,
        ]);
    }

    /**
     * Verify an existing claim is active and matches the requested plan. Fail closed on error.
     *
     * @return array{ok: true, plan: string} | array{ok: false, status: int, code: string, message: string}
     */
    public function verifyQuota(string $claimId, string $requestedPlan): array
    {
        if ($claimId === '' || !preg_match('/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i', $claimId)) {
            return [
                'ok' => false,
                'status' => 403,
                'code' => 'INVALID_LICENSE_ID',
                'message' => 'Valid UUID v4 claim_id is required',
            ];
        }

        if ($this->baseUrl === '' || $this->hmacSecret === '') {
            return [
                'ok' => false,
                'status' => 503,
                'code' => 'LICENSE_SERVICE_UNREACHABLE',
                'message' => 'License service unavailable',
            ];
        }

        $resp = $this->request('GET', "/status/{$claimId}", '', []);
        if ($resp['status'] >= 500 || $resp['status'] === 0) {
            return [
                'ok' => false,
                'status' => 503,
                'code' => 'LICENSE_SERVICE_UNREACHABLE',
                'message' => 'License service unreachable (fail-closed)',
            ];
        }

        $body = $resp['body'];
        if ($resp['status'] === 404 || ($body['status'] ?? '') === 'not_found') {
            return [
                'ok' => false,
                'status' => 403,
                'code' => 'LICENSE_NOT_FOUND',
                'message' => 'No active claim found for this license',
            ];
        }

        if (($body['status'] ?? '') !== 'active') {
            return [
                'ok' => false,
                'status' => 403,
                'code' => 'LICENSE_REVOKED',
                'message' => 'License claim is revoked',
            ];
        }

        $serverPlan = (string) ($body['plan'] ?? 'free');
        if ($requestedPlan === 'full' && $serverPlan !== 'full') {
            return [
                'ok' => false,
                'status' => 403,
                'code' => 'PLAN_MISMATCH',
                'message' => 'Claim is restricted to the free plan',
            ];
        }

        return ['ok' => true, 'plan' => $serverPlan];
    }

    /**
     * @param list<string> $extraHeaders
     * @return array{status: int, body: array<string, mixed>}
     */
    private function request(string $method, string $path, string $body, array $extraHeaders): array
    {
        $ts = (string) time();
        $nonce = bin2hex(random_bytes(16));
        $sig = HmacAuth::signCanonical($this->hmacSecret, $ts, $nonce, $method, $path, $body);

        $headers = array_merge([
            "X-Lamha-Timestamp: {$ts}",
            "X-Lamha-Nonce: {$nonce}",
            "X-Lamha-Signature: {$sig}",
        ], $extraHeaders);

        $ch = curl_init($this->baseUrl . $path);
        if ($ch === false) {
            return ['status' => 503, 'body' => ['ok' => false, 'code' => 'LICENSE_SERVICE_UNREACHABLE']];
        }

        curl_setopt_array($ch, [
            CURLOPT_CUSTOMREQUEST => $method,
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_TIMEOUT => 10,
            CURLOPT_CONNECTTIMEOUT => 5,
            CURLOPT_HTTPHEADER => $headers,
        ]);
        if ($method === 'POST') {
            curl_setopt($ch, CURLOPT_POSTFIELDS, $body);
        }

        $raw = curl_exec($ch);
        $status = (int) curl_getinfo($ch, CURLINFO_HTTP_CODE);
        curl_close($ch);

        if ($raw === false || $status === 0) {
            return ['status' => 503, 'body' => ['ok' => false, 'code' => 'LICENSE_SERVICE_UNREACHABLE']];
        }

        $decoded = json_decode((string) $raw, true);
        if (!is_array($decoded)) {
            return ['status' => 502, 'body' => ['ok' => false, 'code' => 'LICENSE_BAD_RESPONSE']];
        }

        return ['status' => $status, 'body' => $decoded];
    }
}
