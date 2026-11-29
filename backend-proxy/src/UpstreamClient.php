<?php

declare(strict_types=1);

namespace LamhaProxy;

final class UpstreamClient
{
    private const DIALECT_PROMPTS = [
        'darija' => 'Moroccan Darija podcast with occasional French or English terms.',
        'msa' => 'Modern Standard Arabic podcast.',
        'gulf' => 'Gulf Arabic podcast.',
        'egyptian' => 'Egyptian Arabic podcast.',
        'levantine' => 'Levantine Arabic podcast.',
    ];

    public function __construct(private readonly Config $config)
    {
    }

    /**
     * @return array{ok: true, dialect: string, duration_sec: float, words: list<array<string, mixed>>, cost_usd: float}
     *       | array{ok: false, status: int, code: string, message: string}
     */
    public function transcribeChunk(string $wavPath, string $dialect): array
    {
        if ($this->config->sttApiKey === '') {
            return ['ok' => false, 'status' => 503, 'code' => 'STT_NOT_CONFIGURED', 'message' => 'STT API key missing'];
        }

        $cfile = new \CURLFile($wavPath, 'audio/wav', 'chunk.wav');
        $postFields = [
            'file' => $cfile,
            'model' => $this->config->sttModel,
            'language' => 'ar',
            'response_format' => 'verbose_json',
            'timestamp_granularities[]' => 'word',
            'prompt' => self::DIALECT_PROMPTS[$dialect] ?? self::DIALECT_PROMPTS['darija'],
        ];

        $ch = curl_init($this->config->sttApiUrl);
        if ($ch === false) {
            return ['ok' => false, 'status' => 502, 'code' => 'STT_FAILED', 'message' => 'Failed to init cURL'];
        }

        curl_setopt_array($ch, [
            CURLOPT_POST => true,
            CURLOPT_POSTFIELDS => $postFields,
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_TIMEOUT => 120,
            CURLOPT_HTTPHEADER => [
                'Authorization: Bearer ' . $this->config->sttApiKey,
            ],
        ]);

        $raw = curl_exec($ch);
        $status = (int) curl_getinfo($ch, CURLINFO_HTTP_CODE);
        curl_close($ch);

        if ($raw === false || $status >= 400 || $status === 0) {
            return ['ok' => false, 'status' => 502, 'code' => 'STT_UPSTREAM_ERROR', 'message' => 'Upstream STT failed'];
        }

        $decoded = json_decode((string) $raw, true);
        if (!is_array($decoded) || !isset($decoded['words']) || !is_array($decoded['words'])) {
            return ['ok' => false, 'status' => 502, 'code' => 'STT_MALFORMED_RESPONSE', 'message' => 'Upstream STT missing words'];
        }

        $durationSec = (float) ($decoded['duration'] ?? $decoded['duration_sec'] ?? 0.0);
        $words = [];
        foreach ($decoded['words'] as $w) {
            if (!is_array($w) || !isset($w['word'], $w['start'], $w['end'])) {
                continue;
            }
            $words[] = [
                'word' => (string) $w['word'],
                'start' => (float) $w['start'],
                'end' => (float) $w['end'],
                'confidence' => (float) ($w['confidence'] ?? 1.0),
            ];
        }

        $costUsd = ($durationSec / 60.0) * $this->config->sttCostPerMinUsd;
        return [
            'ok' => true,
            'dialect' => $dialect,
            'duration_sec' => $durationSec,
            'words' => $words,
            'cost_usd' => round($costUsd, 6),
        ];
    }

    /**
     * @param array<string, mixed> $input
     * @return array{ok: true, clips: mixed, tokens_in: int, tokens_out: int, cost_usd: float}
     *       | array{ok: false, status: int, code: string, message: string}
     */
    public function selectClips(array $input): array
    {
        if ($this->config->llmApiKey === '') {
            return ['ok' => false, 'status' => 503, 'code' => 'LLM_NOT_CONFIGURED', 'message' => 'LLM API key missing'];
        }

        $dialect = (string) ($input['dialect'] ?? 'darija');
        $durationSec = (float) ($input['duration_sec'] ?? 0.0);
        $text = (string) ($input['text'] ?? '');
        $repairHint = isset($input['repair_hint']) ? "\nPrevious validation error to fix: {$input['repair_hint']}" : '';

        $systemPrompt = 'You are an expert Arabic podcast editor. Return ONLY a JSON object {"clips": [...]} with 5 to 10 non-overlapping vertical clip candidates. Each item must have exact keys: start (number, seconds), end (number, seconds), title (string in Arabic), hook (string in Arabic), score (integer 0-100), reason (string). Each clip must be 20 to 60 seconds long and start/end cleanly at sentence boundaries.';
        $userPrompt = "Dialect: {$dialect}\nEpisode duration: {$durationSec}s{$repairHint}\n\nTranscript:\n{$text}";

        $body = json_encode([
            'model' => $this->config->llmModel,
            'temperature' => 0.3,
            'response_format' => ['type' => 'json_object'],
            'messages' => [
                ['role' => 'system', 'content' => $systemPrompt],
                ['role' => 'user', 'content' => $userPrompt],
            ],
        ], JSON_UNESCAPED_UNICODE);

        $ch = curl_init($this->config->llmApiUrl);
        if ($ch === false) {
            return ['ok' => false, 'status' => 502, 'code' => 'LLM_FAILED', 'message' => 'Failed to init cURL'];
        }

        curl_setopt_array($ch, [
            CURLOPT_POST => true,
            CURLOPT_POSTFIELDS => $body,
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_TIMEOUT => 90,
            CURLOPT_HTTPHEADER => [
                'Content-Type: application/json',
                'Authorization: Bearer ' . $this->config->llmApiKey,
            ],
        ]);

        $raw = curl_exec($ch);
        $status = (int) curl_getinfo($ch, CURLINFO_HTTP_CODE);
        curl_close($ch);

        if ($raw === false || $status >= 400 || $status === 0) {
            return ['ok' => false, 'status' => 502, 'code' => 'LLM_UPSTREAM_ERROR', 'message' => 'Upstream LLM failed'];
        }

        $decoded = json_decode((string) $raw, true);
        $content = $decoded['choices'][0]['message']['content'] ?? null;
        if (!is_string($content)) {
            return ['ok' => false, 'status' => 502, 'code' => 'LLM_MALFORMED_RESPONSE', 'message' => 'Upstream LLM missing message content'];
        }

        $parsedContent = json_decode($content, true);
        $clips = is_array($parsedContent) && isset($parsedContent['clips'])
            ? $parsedContent['clips']
            : $parsedContent;

        $tokensIn = (int) ($decoded['usage']['prompt_tokens'] ?? 0);
        $tokensOut = (int) ($decoded['usage']['completion_tokens'] ?? 0);
        $costUsd = ($tokensIn / 1_000_000.0) * $this->config->llmInputCostPer1MUsd
            + ($tokensOut / 1_000_000.0) * $this->config->llmOutputCostPer1MUsd;

        return [
            'ok' => true,
            'clips' => $clips,
            'tokens_in' => $tokensIn,
            'tokens_out' => $tokensOut,
            'cost_usd' => round($costUsd, 6),
        ];
    }
}
