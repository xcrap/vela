<?php
$port = filter_var($argv[1] ?? null, FILTER_VALIDATE_INT);
if ($argc !== 2 || !$port || $port < 1 || $port > 65535) exit(1);
$streams = $totals = $sums = [];
for ($i = 0; $i < 4; ++$i) {
    $stream = stream_socket_client("tcp://127.0.0.1:$port", $errno, $error, 5);
    if (!$stream) exit(1);
    stream_set_blocking($stream, false);
    stream_set_chunk_size($stream, 65536);
    $streams[(int)$stream] = $stream;
    $totals[(int)$stream] = $sums[(int)$stream] = 0;
}
while ($streams) {
    $ready = $streams;
    $write = $except = null;
    if (!stream_select($ready, $write, $except, 5)) exit(1);
    foreach ($ready as $stream) {
        $key = (int)$stream;
        $data = fread($stream, 65536);
        if ($data === false) exit(1);
        $totals[$key] += strlen($data);
        foreach (count_chars($data, 1) as $byte => $count) $sums[$key] += $byte * $count;
        if (feof($stream)) {
            echo "bytes {$totals[$key]}\nsum {$sums[$key]}\n";
            fclose($stream);
            unset($streams[$key]);
        }
    }
}
