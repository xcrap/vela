<?php
declare(strict_types=1);

function reject(string $message): never {
    fwrite(STDERR, $message . PHP_EOL);
    exit(1);
}

function inputPath(array $argv): string {
    if (count($argv) !== 2 || !is_file($argv[1])) {
        reject("expected one input file");
    }
    return $argv[1];
}

function readText(array $argv): string {
    $data = file_get_contents(inputPath($argv));
    if ($data === false || str_contains($data, "\0") || preg_match('//u', $data) !== 1) {
        reject("expected NUL-free UTF-8 input");
    }
    return $data;
}
