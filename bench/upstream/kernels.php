<?php
declare(strict_types=1);

// unpack('P*') yields one-based signed integers with the original 64 bits.
const MASK = 0xffffffff;
function compute(string $name, array $words, int $offset, int $n): string {
    $hi = $lo = 0;
    $end = $offset + $n;
    switch ($name) {
        case 'vec_sum_i64':
            for ($i = $offset + 1; $i <= $end; ++$i) {
                $x = $words[$i];
                $lo += $x & MASK;
                $hi = ($hi + ($x >> 32) + ($lo >> 32)) & MASK;
                $lo &= MASK;
            }
            break;
        case 'u64_to_str':
            for ($i = $offset + 1; $i <= $end; ++$i) {
                $s = sprintf('%u', $words[$i]);
                // (acc ^ x) * (2^40 + 435), split before PHP can promote to float.
                $lo ^= strlen($s);
                $hi = ($hi * 435 + ($lo << 8) + (($lo * 435) >> 32)) & MASK;
                $lo = ($lo * 435) & MASK;
                $lo ^= ord($s[0]) + ord($s[-1]);
                $hi = ($hi * 435 + ($lo << 8) + (($lo * 435) >> 32)) & MASK;
                $lo = ($lo * 435) & MASK;
            }
            break;
        case 'vec_index_write':
            $v = array_fill(0, 4096, 0);
            for ($i = 0; $i < $n; ++$i) $v[($i * 7) & 4095] = $i;
            return (string)($v[0] ^ $v[4095]);
        default:
            throw new InvalidArgumentException($name);
    }
    return sprintf('%u', ($hi << 32) | $lo);
}

function cpuNs(): int {
    $r = getrusage();
    return ($r['ru_utime.tv_sec'] + $r['ru_stime.tv_sec']) * 1000000000
         + ($r['ru_utime.tv_usec'] + $r['ru_stime.tv_usec']) * 1000;
}

$words = unpack('P*', file_get_contents($argv[1]));
while (($line = fgets(STDIN)) !== false) {
    [$name, , $offset, $n, $expected, $batch] = explode(' ', trim($line));
    $offset = (int)$offset;
    $n = (int)$n;
    $batch = (int)$batch;
    $wall = $batch ? hrtime(true) : 0;
    $cpu = $batch ? cpuNs() : 0;
    for ($i = 0; $i < max(1, $batch); ++$i) {
        $actual = compute($name, $words, $offset, $n);
        if ($actual !== $expected) {
            fwrite(STDERR, "PHP $name returned $actual, expected $expected\n");
            exit(1);
        }
    }
    if ($batch) {
        $cpu = cpuNs() - $cpu;
        $wall = hrtime(true) - $wall;
    }
    echo "$cpu $wall\n";
    fflush(STDOUT);
}
