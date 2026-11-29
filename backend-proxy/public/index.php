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
use LamhaProxy\LicenseClient;
use LamhaProxy\Logger;
use LamhaProxy\ProxyController;
use LamhaProxy\Storage;
use LamhaProxy\UpstreamClient;

$config = Config::fromEnv();
$storage = new Storage($config->dataDir . '/proxy.sqlite');
$logger = new Logger($config->dataDir . '/proxy.log', $config->appEnv === 'production');
$licenseClient = new LicenseClient($config->licenseServiceUrl, $config->licenseHmacSecret);
$upstream = new UpstreamClient($config);
$controller = new ProxyController($config, $storage, $licenseClient, $upstream, $logger);

$headers = [];
foreach ($_SERVER as $key => $val) {
    if (str_starts_with($key, 'HTTP_')) {
        $name = strtolower(str_replace('_', '-', substr($key, 5)));
        $headers[$name] = (string) $val;
    }
}
if (isset($_SERVER['CONTENT_TYPE'])) {
    $headers['content-type'] = (string) $_SERVER['CONTENT_TYPE'];
}

$method = strtoupper((string) ($_SERVER['REQUEST_METHOD'] ?? 'GET'));
$uriPath = (string) parse_url((string) ($_SERVER['REQUEST_URI'] ?? '/'), PHP_URL_PATH);
$rawBody = (string) file_get_contents('php://input');
$clientIp = (string) ($_SERVER['REMOTE_ADDR'] ?? '0.0.0.0');
$uploadedAudio = isset($_FILES['audio']) && is_array($_FILES['audio']) ? $_FILES['audio'] : null;

$response = $controller->handle(
    method: $method,
    path: $uriPath,
    headers: $headers,
    rawBody: $rawBody,
    clientIp: $clientIp,
    uploadedAudioFile: $uploadedAudio,
    postFields: $_POST,
);

http_response_code($response['status']);
header('Content-Type: application/json; charset=utf-8');
echo json_encode($response['body'], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
