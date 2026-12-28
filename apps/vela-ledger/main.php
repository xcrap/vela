<?php
declare(strict_types=1);
require __DIR__ . '/../input.php';

$data = readText($argv);
$entries = $credits = $debits = $balance = 0;
$offset = 0;
while ($offset < strlen($data)) {
    ++$entries;
    if (preg_match('/\G([+-]?[0-9]{1,18})(?:\r?\n|\z)/', $data, $match, 0, $offset) !== 1) {
        reject("invalid amount on line $entries");
    }
    $offset += strlen($match[0]);
    $cents = (int)$match[1];
    $credits += $cents > 0;
    $debits += $cents < 0;
    $balance += $cents;
    if (!is_int($balance)) {
        reject("balance overflow on line $entries");
    }
}
echo "entries $entries\ncredits $credits\ndebits $debits\nnet_cents $balance\n";
