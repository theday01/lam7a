<?php

declare(strict_types=1);

namespace LamhaProxy;

final class Config
{
    public function __construct(
        public readonly string $appEnv,
        public readonly string $clientHmacSecret,
        public readonly string $licenseHmacSecret,
        public readonly string $licenseServiceUrl,
        public readonly string $sttApiUrl,
        public readonly string $sttApiKey,
        public readonly string $sttModel,
        public readonly float $sttCostPerMinUsd,
        public readonly string $llmApiUrl,
        public readonly string $llmApiKey,
        public readonly string $llmModel,
        public readonly float $llmInputCostPer1MUsd,
        public readonly float $llmOutputCostPer1MUsd,
        public readonly string $dataDir,
        public readonly int $rateLimitPerLicensePerMin,
        public readonly int $rateLimitPerIpPerMin,
    ) {
    }

    public static function fromEnv(): self
    {
        return new self(
            appEnv: self::env('APP_ENV', 'production'),
            clientHmacSecret: self::env('LAMHA_CLIENT_HMAC_SECRET', ''),
            licenseHmacSecret: self::env('LAMHA_LICENSE_HMAC_SECRET', ''),
            licenseServiceUrl: rtrim(self::env('LAMHA_LICENSE_SERVICE_URL', ''), '/'),
            sttApiUrl: self::env('LAMHA_STT_API_URL', 'https://api.openai.com/v1/audio/transcriptions'),
            sttApiKey: self::env('LAMHA_STT_API_KEY', ''),
            sttModel: self::env('LAMHA_STT_MODEL', 'whisper-1'),
            sttCostPerMinUsd: (float) self::env('LAMHA_STT_COST_PER_MIN_USD', '0.006'),
            llmApiUrl: self::env('LAMHA_LLM_API_URL', 'https://api.openai.com/v1/chat/completions'),
            llmApiKey: self::env('LAMHA_LLM_API_KEY', ''),
            llmModel: self::env('LAMHA_LLM_MODEL', 'gpt-4o-mini'),
            llmInputCostPer1MUsd: (float) self::env('LAMHA_LLM_INPUT_COST_PER_1M_USD', '0.15'),
            llmOutputCostPer1MUsd: (float) self::env('LAMHA_LLM_OUTPUT_COST_PER_1M_USD', '0.60'),
            dataDir: rtrim(self::env('LAMHA_DATA_DIR', sys_get_temp_dir() . '/lamha-proxy'), '/\\'),
            rateLimitPerLicensePerMin: max(1, (int) self::env('LAMHA_RATE_LIMIT_PER_LICENSE_PER_MIN', '30')),
            rateLimitPerIpPerMin: max(1, (int) self::env('LAMHA_RATE_LIMIT_PER_IP_PER_MIN', '60')),
        );
    }

    private static function env(string $key, string $default): string
    {
        $val = getenv($key);
        if ($val === false || $val === '') {
            return $_ENV[$key] ?? $default;
        }
        return (string) $val;
    }
}
