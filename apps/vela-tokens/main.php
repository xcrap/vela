<?php
declare(strict_types=1);
require __DIR__ . '/../input.php';

$doc = json_decode(readText($argv), false, 128);
if (!is_array($doc->entries ?? null)) {
    reject("expected an entries array");
}
$messages = $tokens = $micros = 0;
foreach ($doc->entries as $row) {
    foreach (['input', 'output', 'cacheRead', 'cacheWrite', 'messageCount'] as $key) {
        if (!is_int($row->$key ?? null) || $row->$key < 0) {
            reject("invalid $key");
        }
    }
    $cost = $row->cost ?? null;
    if ((!is_float($cost) && !is_int($cost)) || $cost < 0 || $cost > 1000000) {
        reject("invalid cost");
    }
    $tokens += $row->input + $row->output + $row->cacheRead + $row->cacheWrite;
    $messages += $row->messageCount;
    $micros += (int)($cost * 1000000 + 0.5);
    if (!is_int($tokens) || !is_int($messages) || !is_int($micros)) {
        reject("report total overflow");
    }
}
printf("models %d\nmessages %d\ntokens %d\ncost_usd %d.%06d\n",
    count($doc->entries), $messages, $tokens, intdiv($micros, 1000000), $micros % 1000000);
