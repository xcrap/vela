<?php
declare(strict_types=1);
require __DIR__ . '/../input.php';

$data = readText($argv);
$lines = substr_count($data, "\n");
$words = preg_match_all('/[^\x09-\x0D ]+/', $data);
if ($words === false) {
    reject(preg_last_error_msg());
}
echo "lines $lines\nwords $words\nbytes ", strlen($data), "\n";
