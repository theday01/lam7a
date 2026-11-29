<?php

declare(strict_types=1);

namespace LamhaProxy;

final class ProxyController
{
    private const ALLOWED_DIALECTS = ['darija', 'msa', 'gulf', 'egyptian', 'levantine'];
    private const FREE_MAX_DURATION_SEC = 420.0;
    private const FULL_MAX_DURATION_SEC = 7200.0;
    private const MAX_CHUNK_BYTES = 26_214_400; // 25 MiB per audio chunk

    public function __construct(
        private readonly Config $config,
        private readonly Storage $storage,
        private readonly LicenseClient $licenseClient,
        private readonly UpstreamClient $upstream,
        private readonly Logger $logger,
    ) {
    }

    /**
     * @param array<string, string> $headers Lowercase header map
     * @return array{status: int, body: array<string, mixed>}
     */
    public function handle(
        string $method,
        string $path,
        array $headers,
        string $rawBody,
        string $clientIp,
        ?array $uploadedAudioFile = null,
        array $postFields = [],
    ): array {
        $now = time();

        if ($method === 'GET' && $path === '/health') {
            return ['status' => 200, 'body' => ['ok' => true, 'service' => 'lamha-php-proxy']];
        }

        // Per-IP rate limit before expensive checks
        if (!$this->storage->checkRateLimit('ip:' . $clientIp, $this->config->rateLimitPerIpPerMin, $now)) {
            $this->logger->warn('rate_limit_ip', ['ip' => $clientIp, 'path' => $path]);
            return ['status' => 429, 'body' => ['ok' => false, 'code' => 'RATE_LIMITED', 'message' => 'Too many requests from this IP']];
        }

        if ($method === 'POST' && $path === '/claim') {
            return $this->handleClaim($headers, $rawBody, $clientIp, $now);
        }

        if ($method === 'POST' && $path === '/transcribe') {
            return $this->handleTranscribe($headers, $uploadedAudioFile, $postFields, $clientIp, $now);
        }

        if ($method === 'POST' && $path === '/select-clips') {
            return $this->handleSelectClips($headers, $rawBody, $clientIp, $now);
        }

        return ['status' => 404, 'body' => ['ok' => false, 'code' => 'NOT_FOUND', 'message' => 'Endpoint not found']];
    }

    /**
     * @param array<string, string> $headers
     * @return array{status: int, body: array<string, mixed>}
     */
    private function handleClaim(array $headers, string $rawBody, string $clientIp, int $now): array
    {
        $auth = HmacAuth::verifyRequest(
            $headers,
            'POST',
            '/claim',
            $rawBody,
            $this->config->clientHmacSecret,
            $this->storage,
            $now,
        );
        if (!$auth['ok']) {
            return ['status' => 401, 'body' => ['ok' => false, 'code' => $auth['code'], 'message' => $auth['message']]];
        }

        $payload = json_decode($rawBody, true);
        if (!is_array($payload)) {
            return ['status' => 400, 'body' => ['ok' => false, 'code' => 'INVALID_REQUEST', 'message' => 'Invalid JSON body']];
        }

        $resp = $this->licenseClient->createClaim($payload, $clientIp);
        $this->logger->info('claim_forwarded', [
            'status' => $resp['status'],
            'claim_id' => $payload['claim_id'] ?? '',
        ]);
        return $resp;
    }

    /**
     * @param array<string, string> $headers
     * @param array{tmp_name: string, size: int, error: int}|null $uploadedFile
     * @param array<string, mixed> $postFields
     * @return array{status: int, body: array<string, mixed>}
     */
    private function handleTranscribe(
        array $headers,
        ?array $uploadedFile,
        array $postFields,
        string $clientIp,
        int $now,
    ): array {
        if ($uploadedFile === null || ($uploadedFile['error'] ?? UPLOAD_ERR_NO_FILE) !== UPLOAD_ERR_OK) {
            return ['status' => 400, 'body' => ['ok' => false, 'code' => 'MISSING_AUDIO', 'message' => 'Missing audio chunk upload']];
        }

        $tmpPath = (string) $uploadedFile['tmp_name'];
        $size = (int) $uploadedFile['size'];
        if ($size <= 0 || $size > self::MAX_CHUNK_BYTES || !is_file($tmpPath)) {
            return ['status' => 400, 'body' => ['ok' => false, 'code' => 'INVALID_AUDIO_SIZE', 'message' => 'Audio chunk empty or exceeds 25 MB']];
        }

        $audioBytes = (string) file_get_contents($tmpPath);
        $bodyForSig = hash('sha256', $audioBytes, true);

        $auth = HmacAuth::verifyRequest(
            $headers,
            'POST',
            '/transcribe',
            $bodyForSig,
            $this->config->clientHmacSecret,
            $this->storage,
            $now,
        );
        if (!$auth['ok']) {
            return ['status' => 401, 'body' => ['ok' => false, 'code' => $auth['code'], 'message' => $auth['message']]];
        }

        $licenseId = $headers['x-lamha-license-id'] ?? '';
        $plan = ($headers['x-lamha-plan'] ?? 'free') === 'full' ? 'full' : 'free';
        $dialect = (string) ($postFields['dialect'] ?? 'darija');
        if (!in_array($dialect, self::ALLOWED_DIALECTS, true)) {
            return ['status' => 400, 'body' => ['ok' => false, 'code' => 'INVALID_DIALECT', 'message' => 'Unsupported dialect']];
        }

        if (!$this->storage->checkRateLimit('lic:' . $licenseId, $this->config->rateLimitPerLicensePerMin, $now)) {
            return ['status' => 429, 'body' => ['ok' => false, 'code' => 'RATE_LIMITED', 'message' => 'License rate limit exceeded']];
        }

        $quota = $this->licenseClient->verifyQuota($licenseId, $plan);
        if (!$quota['ok']) {
            return ['status' => $quota['status'], 'body' => ['ok' => false, 'code' => $quota['code'], 'message' => $quota['message']]];
        }

        $stt = $this->upstream->transcribeChunk($tmpPath, $dialect);
        if (!$stt['ok']) {
            $this->logger->error('stt_failed', ['claim_id' => $licenseId, 'code' => $stt['code']]);
            return ['status' => $stt['status'], 'body' => ['ok' => false, 'code' => $stt['code'], 'message' => $stt['message']]];
        }

        $maxDuration = $quota['plan'] === 'free' ? self::FREE_MAX_DURATION_SEC : self::FULL_MAX_DURATION_SEC;
        if ($stt['duration_sec'] > $maxDuration) {
            return ['status' => 403, 'body' => ['ok' => false, 'code' => 'OVER_DURATION_LIMIT', 'message' => 'Duration exceeds plan limit']];
        }

        $this->storage->recordUsage(
            claimId: $licenseId,
            operation: 'transcribe',
            provider: 'openai_stt',
            model: $this->config->sttModel,
            durationSec: $stt['duration_sec'],
            tokensIn: 0,
            tokensOut: 0,
            costUsd: $stt['cost_usd'],
            now: $now,
        );

        $this->logger->info('transcribe_ok', [
            'claim_id' => $licenseId,
            'dialect' => $dialect,
            'duration_sec' => $stt['duration_sec'],
            'cost_usd' => $stt['cost_usd'],
            'ip' => $clientIp,
        ]);

        return [
            'status' => 200,
            'body' => [
                'dialect' => $stt['dialect'],
                'duration_sec' => $stt['duration_sec'],
                'words' => $stt['words'],
            ],
        ];
    }

    /**
     * @param array<string, string> $headers
     * @return array{status: int, body: array<string, mixed>}
     */
    private function handleSelectClips(array $headers, string $rawBody, string $clientIp, int $now): array
    {
        $auth = HmacAuth::verifyRequest(
            $headers,
            'POST',
            '/select-clips',
            $rawBody,
            $this->config->clientHmacSecret,
            $this->storage,
            $now,
        );
        if (!$auth['ok']) {
            return ['status' => 401, 'body' => ['ok' => false, 'code' => $auth['code'], 'message' => $auth['message']]];
        }

        $licenseId = $headers['x-lamha-license-id'] ?? '';
        $plan = ($headers['x-lamha-plan'] ?? 'free') === 'full' ? 'full' : 'free';

        if (!$this->storage->checkRateLimit('lic:' . $licenseId, $this->config->rateLimitPerLicensePerMin, $now)) {
            return ['status' => 429, 'body' => ['ok' => false, 'code' => 'RATE_LIMITED', 'message' => 'License rate limit exceeded']];
        }

        $input = json_decode($rawBody, true);
        if (!is_array($input)) {
            return ['status' => 400, 'body' => ['ok' => false, 'code' => 'INVALID_REQUEST', 'message' => 'Invalid JSON payload']];
        }

        $durationSec = (float) ($input['duration_sec'] ?? 0.0);
        $quota = $this->licenseClient->verifyQuota($licenseId, $plan);
        if (!$quota['ok']) {
            return ['status' => $quota['status'], 'body' => ['ok' => false, 'code' => $quota['code'], 'message' => $quota['message']]];
        }

        $maxDuration = $quota['plan'] === 'free' ? self::FREE_MAX_DURATION_SEC : self::FULL_MAX_DURATION_SEC;
        if ($durationSec <= 0 || $durationSec > $maxDuration) {
            return ['status' => 403, 'body' => ['ok' => false, 'code' => 'OVER_DURATION_LIMIT', 'message' => 'Episode duration exceeds plan limit (7 minutes on free plan)']];
        }

        $llm = $this->upstream->selectClips($input);
        if (!$llm['ok']) {
            $this->logger->error('llm_failed', ['claim_id' => $licenseId, 'code' => $llm['code']]);
            return ['status' => $llm['status'], 'body' => ['ok' => false, 'code' => $llm['code'], 'message' => $llm['message']]];
        }

        $this->storage->recordUsage(
            claimId: $licenseId,
            operation: 'select_clips',
            provider: 'openai_llm',
            model: $this->config->llmModel,
            durationSec: $durationSec,
            tokensIn: $llm['tokens_in'],
            tokensOut: $llm['tokens_out'],
            costUsd: $llm['cost_usd'],
            now: $now,
        );

        $this->logger->info('select_clips_ok', [
            'claim_id' => $licenseId,
            'transcript' => (string) ($input['text'] ?? ''),
            'cost_usd' => $llm['cost_usd'],
            'ip' => $clientIp,
        ]);

        return [
            'status' => 200,
            'body' => ['clips' => $llm['clips']],
        ];
    }
}
