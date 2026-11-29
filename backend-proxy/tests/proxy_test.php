<?php

declare(strict_types=1);

require_once __DIR__ . '/../src/Config.php';
require_once __DIR__ . '/../src/Logger.php';
require_once __DIR__ . '/../src/Storage.php';
require_once __DIR__ . '/../src/HmacAuth.php';
require_once __DIR__ . '/../src/LicenseClient.php';
require_once __DIR__ . '/../src/UpstreamClient.php';
require_once __DIR__ . '/../src/ProxyController.php';

use LamhaProxy\Config;
use LamhaProxy\HmacAuth;
use LamhaProxy\LicenseClient;
use LamhaProxy\Logger;
use LamhaProxy\ProxyController;
use LamhaProxy\Storage;
use LamhaProxy\UpstreamClient;

function assertSame(mixed $expected, mixed $actual, string $label): void
{
    if ($expected !== $actual) {
        fwrite(STDERR, "FAIL [{$label}]: expected " . var_export($expected, true) . ", got " . var_export($actual, true) . "\n");
        exit(1);
    }
}

$tmpDir = sys_get_temp_dir() . '/lamha_php_test_' . bin2hex(random_bytes(4));
mkdir($tmpDir, 0750, true);

try {
    $clientSecret = 'test-client-secret-phase5';
    $licenseSecret = 'test-license-secret-phase5';

    // Start a tiny local PHP router or mock? We can test Storage, HmacAuth, Logger,
    // fail-closed LicenseClient (unreachable port), and ProxyController rate/HMAC/limits directly.
    $config = new Config(
        appEnv: 'production',
        clientHmacSecret: $clientSecret,
        licenseHmacSecret: $licenseSecret,
        licenseServiceUrl: 'http://127.0.0.1:59999', // intentionally closed port to test fail-closed
        sttApiUrl: 'http://127.0.0.1:59998',
        sttApiKey: 'test-stt-key',
        sttModel: 'whisper-1',
        sttCostPerMinUsd: 0.006,
        llmApiUrl: 'http://127.0.0.1:59998',
        llmApiKey: 'test-llm-key',
        llmModel: 'gpt-4o-mini',
        llmInputCostPer1MUsd: 0.15,
        llmOutputCostPer1MUsd: 0.60,
        dataDir: $tmpDir,
        rateLimitPerLicensePerMin: 5,
        rateLimitPerIpPerMin: 10,
    );

    $storage = new Storage($tmpDir . '/proxy.sqlite');
    $logPath = $tmpDir . '/proxy.log';
    $logger = new Logger($logPath, true);
    $licenseClient = new LicenseClient($config->licenseServiceUrl, $config->licenseHmacSecret);
    $upstream = new UpstreamClient($config);
    $controller = new ProxyController($config, $storage, $licenseClient, $upstream, $logger);

    // 1. Health check
    $health = $controller->handle('GET', '/health', [], '', '127.0.0.1');
    assertSame(200, $health['status'], 'GET /health status');
    assertSame(true, $health['body']['ok'], 'GET /health ok');

    // 2. Missing HMAC rejected
    $noAuth = $controller->handle('POST', '/select-clips', [], '{}', '127.0.0.1');
    assertSame(401, $noAuth['status'], 'missing auth returns 401');

    // 3. Valid HMAC + replay protection
    $claimId = '550e8400-e29b-41d4-a716-446655440000';
    $body = json_encode(['duration_sec' => 120, 'dialect' => 'darija', 'text' => 'كلام سري لا يجب تسجيله']);
    $ts = (string) time();
    $nonce = bin2hex(random_bytes(16));
    $sig = HmacAuth::signCanonical($clientSecret, $ts, $nonce, 'POST', '/select-clips', $body);
    $headers = [
        'x-lamha-timestamp' => $ts,
        'x-lamha-nonce' => $nonce,
        'x-lamha-signature' => $sig,
        'x-lamha-license-id' => $claimId,
        'x-lamha-plan' => 'free',
    ];

    // Since licenseServiceUrl is unreachable, ProxyController MUST fail closed with 503
    $failClosed = $controller->handle('POST', '/select-clips', $headers, $body, '127.0.0.1');
    assertSame(503, $failClosed['status'], 'unreachable license service fails closed 503');
    assertSame('LICENSE_SERVICE_UNREACHABLE', $failClosed['body']['code'], 'fail closed error code');

    // Replaying the exact same nonce MUST be rejected with 401 REPLAY_DETECTED
    $replay = $controller->handle('POST', '/select-clips', $headers, $body, '127.0.0.1');
    assertSame(401, $replay['status'], 'replayed nonce rejected');
    assertSame('REPLAY_DETECTED', $replay['body']['code'], 'replay error code');

    // 4. Usage ledger + production transcript redaction
    $storage->recordUsage($claimId, 'select_clips', 'openai_llm', 'gpt-4o-mini', 120.0, 500, 120, 0.000147, time());
    $rows = $storage->getLedgerForClaim($claimId);
    assertSame(1, count($rows), 'usage_ledger row recorded');
    assertSame('select_clips', $rows[0]['operation'], 'usage_ledger operation');

    $logger->info('select_clips_ok', ['claim_id' => $claimId, 'transcript' => 'كلام سري لا يجب تسجيله']);
    $logContents = (string) file_get_contents($logPath);
    assertSame(false, str_contains($logContents, 'كلام سري'), 'production log redacts transcript');
    assertSame(true, str_contains($logContents, '[REDACTED]'), 'production log contains REDACTED marker');

    // 5. Rate limit enforcement
    for ($i = 0; $i < 10; $i++) {
        $storage->checkRateLimit('ip:10.0.0.9', 10, time());
    }
    $blocked = $storage->checkRateLimit('ip:10.0.0.9', 10, time());
    assertSame(false, $blocked, 'rate limiter blocks 11th request in 10/min bucket');

    echo "ALL_PHP_PROXY_TESTS_PASSED\n";
} finally {
    foreach (glob($tmpDir . '/*') ?: [] as $file) {
        @unlink($file);
    }
    @rmdir($tmpDir);
}
