<?php

declare(strict_types=1);

namespace LamhaProxy;

final class Logger
{
    public function __construct(
        private readonly string $logPath,
        private readonly bool $isProduction,
    ) {
        $dir = dirname($this->logPath);
        if (!is_dir($dir)) {
            mkdir($dir, 0750, true);
        }
    }

    /**
     * @param array<string, mixed> $context
     */
    public function info(string $event, array $context = []): void
    {
        $this->write('INFO', $event, $context);
    }

    /**
     * @param array<string, mixed> $context
     */
    public function warn(string $event, array $context = []): void
    {
        $this->write('WARN', $event, $context);
    }

    /**
     * @param array<string, mixed> $context
     */
    public function error(string $event, array $context = []): void
    {
        $this->write('ERROR', $event, $context);
    }

    public function sanitizeTranscriptPreview(string $text): string
    {
        if ($this->isProduction) {
            return '[REDACTED length=' . mb_strlen($text, 'UTF-8') . ']';
        }
        return mb_substr($text, 0, 120, 'UTF-8');
    }

    /**
     * @param array<string, mixed> $context
     */
    private function write(string $level, string $event, array $context): void
    {
        $entry = [
            'ts' => gmdate('c'),
            'level' => $level,
            'event' => $event,
            'context' => $this->redactContext($context),
        ];
        $line = json_encode($entry, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . "\n";
        file_put_contents($this->logPath, $line, FILE_APPEND | LOCK_EX);
    }

    /**
     * @param array<string, mixed> $context
     * @return array<string, mixed>
     */
    private function redactContext(array $context): array
    {
        $out = [];
        foreach ($context as $k => $v) {
            if (is_string($v) && ($k === 'transcript' || $k === 'text' || $k === 'api_key')) {
                $out[$k] = $this->isProduction ? '[REDACTED]' : mb_substr($v, 0, 120, 'UTF-8');
            } else {
                $out[$k] = $v;
            }
        }
        return $out;
    }
}
