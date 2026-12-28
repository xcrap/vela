<?php
declare(strict_types=1);
require __DIR__ . '/rates.php';

// Keep overflowing unsigned arithmetic in two 32-bit limbs. GMP only bridges
// decimal input/output and handles rare out-of-range unsigned source values.
const MASK = 0xffffffff;
function decimal(int $high, int $low): string {
    return gmp_strval(gmp_init($high) * 4294967296 + $low);
}

final class Motion {
    public function __construct(public int $position, public int $velocity) {}
}

final class Packet {
    public function __construct(public int $sensor, public int $total) {}
}

function decodePacket(string $data, int $start): ?Packet {
    if (strlen($data) - $start < 32 || ord($data[$start]) === 255) return null;
    $total = 0;
    for ($i = $start + 1; $i < $start + 32; ++$i) $total += ord($data[$i]);
    return new Packet(ord($data[$start]), $total);
}

function compute(string $name, int $n, int $high, int $low): string {
    switch ($name) {
        case 'fib':
            $nextHigh = 0;
            $nextLow = 1;
            for ($i = 0; $i < $n; ++$i) {
                $sum = $low + $nextLow;
                $carry = ($high + $nextHigh + ($sum >> 32)) & MASK;
                $high = $nextHigh;
                $low = $nextLow;
                $nextHigh = $carry;
                $nextLow = $sum & MASK;
            }
            return decimal($high, $low);
        case 'lcg':
            for ($i = 0; $i < $n; ++$i) {
                $product = $low * 1664525 + 1013904223;
                $high = ($high * 1664525 + ($product >> 32)) & MASK;
                $low = $product & MASK;
            }
            return decimal($high, $low);
        case 'remainder':
            if ($n === 0) return decimal($high, $low);
            // After step zero every state is below 4352.
            $first = (gmp_init($high) * 4294967296 + $low) * 1009;
            $state = gmp_intval(($first & gmp_init("18446744073709551615")) % 257);
            for ($i = 1; $i < $n; ++$i)
                $state = ($state * 1009 + $i) % (($i & 4095) + 257);
            return (string)$state;
        case 'hailstone':
            $x = ($low & 65535) + 1;
            $hits = 0;
            for ($i = 0; $i < $n; ++$i) {
                if ($x === 1) {
                    $x = ($i & 65535) + 2;
                    ++$hits;
                } else {
                    $x = ($x & 1) ? $x * 3 + 1 : $x >> 1;
                }
            }
            return (string)($x + $hits);
        case 'strings':
            $score = 0;
            $seed = ($high << 32) | $low;
            if ($seed >= 0 && $seed <= PHP_INT_MAX - $n) {
                for ($i = 0; $i < $n; ++$i) {
                    $label = 'Açores / ' . ($seed + $i);
                    $score += strlen($label) + (int)str_contains($label, '17');
                }
            } else {
                $wide = gmp_init(decimal($high, $low));
                $mask = gmp_init("18446744073709551615");
                for ($i = 0; $i < $n; ++$i) {
                    $label = 'Açores / ' . (($wide + $i) & $mask);
                    $score += strlen($label) + (int)str_contains($label, '17');
                }
            }
            return (string)$score;
        case 'structs':
            $state = new Motion($low, $low & 65535);
            // Velocity needs only bits 9 through 24. A low limb plus at most
            // 65535 per step fits a signed int for all supported replay lengths.
            for ($i = 0; $i < $n; ++$i) {
                $state->velocity = ($state->velocity + 17 + ($state->position >> 9)) & 65535;
                $state->position += $state->velocity;
            }
            return decimal(($high + ($state->position >> 32)) & MASK,
                           ($state->position & MASK) ^ $state->velocity);
        case 'heap':
            $size = 256 << ($low & 7);
            $bins = str_repeat("\0", $size);
            for ($i = 0; $i < $n; ++$i) {
                $low = ($low * 1103515245 + 12345) & MASK;
                $idx = ($low >> 16) & ($size - 1);
                $bins[$idx] = chr((ord($bins[$idx]) + 1) & 255);
            }
            $hi = $lo = 0;
            for ($i = 0; $i < $size; ++$i) {
                $lo = $lo * 257 + ord($bins[$i]);
                $hi = ($hi * 257 + ($lo >> 32)) & MASK;
                $lo &= MASK;
            }
            return decimal($hi, $lo);
        case 'modules':
            $total = 0;
            for ($i = 0; $i < $n; ++$i) $total += fee(($low + $i * 7919) & 32767);
            return (string)$total;
        case 'signed':
            $position = $travel = 0;
            for ($i = 0; $i < $n; ++$i) {
                $low = ($low * 1664525 + 1013904223) & MASK;
                $target = ($low >> 16) - 32768;
                $delta = intdiv($target - $position, 8);
                $position += $delta;
                $travel += abs($delta);
            }
            return (string)$travel;
        case 'smooth':
            $level = 0.0;
            $score = 0;
            for ($i = 0; $i < $n; ++$i) {
                $low = ($low * 1664525 + 1013904223) & MASK;
                $sample = (float)($low >> 16);
                $level += ($sample - $level) * 0.125;
                $score += (int)($level * 65536.0);
            }
            return (string)$score;
        case 'window':
            $size = 16 << ($low & 7);
            $ringLo = array_fill(0, $size, 0);
            $ringHi = array_fill(0, $size, 0);
            $sumHi = $sumLo = $scoreHi = $scoreLo = 0;
            for ($i = 0; $i < $n; ++$i) {
                $low = $low * 1664525 + 1013904223;
                $high = ($high * 1664525 + ($low >> 32)) & MASK;
                $low &= MASK;
                $slot = $i & ($size - 1);
                $sumLo += $low - $ringLo[$slot];
                $sumHi = ($sumHi + $high - $ringHi[$slot] + ($sumLo >> 32)) & MASK;
                $sumLo &= MASK;
                $ringLo[$slot] = $low;
                $ringHi[$slot] = $high;
                $scoreLo += $sumLo;
                $scoreHi = ($scoreHi + $sumHi + ($scoreLo >> 32)) & MASK;
                $scoreLo &= MASK;
            }
            return decimal($scoreHi, $scoreLo);
        case 'counts':
            $counts = [];
            $hi = $lo = 0;
            for ($i = 0; $i < $n; ++$i) {
                $low = ($low * 1664525 + 1013904223) & MASK;
                $key = 'Açores / ' . (($low >> 16) & 511);
                $count = $counts[$key] = ($counts[$key] ?? 0) + 1;
                $lo = $lo * 31 + $count;
                $hi = ($hi * 31 + ($lo >> 32)) & MASK;
                $lo &= MASK;
            }
            $lo += count($counts);
            return decimal(($hi + ($lo >> 32)) & MASK, $lo & MASK);
        case 'packets':
            $data = str_repeat("\0", $n);
            for ($i = 0; $i < $n; ++$i) {
                $low = ($low * 1664525 + 1013904223) & MASK;
                $data[$i] = chr(($low >> 16) & 255);
            }
            $hi = $lo = 0;
            for ($start = 0; $start < $n; $start += 32) {
                $p = decodePacket($data, $start);
                $token = $p === null ? 1 : 2 + ($p->sensor << 13) + $p->total;
                $lo = $lo * 31 + $token;
                $hi = ($hi * 31 + ($lo >> 32)) & MASK;
                $lo &= MASK;
            }
            return decimal($hi, $lo);
        default:
            throw new InvalidArgumentException("Unknown kernel");
    }
}

function cpuNs(): int {
    $usage = getrusage();
    return ($usage['ru_utime.tv_sec'] + $usage['ru_stime.tv_sec']) * 1000000000
         + ($usage['ru_utime.tv_usec'] + $usage['ru_stime.tv_usec']) * 1000;
}

while (($line = fgets(STDIN)) !== false) {
    [$name, $round, $steps, $seed, $expected] = explode(' ', trim($line));
    $n = (int)$steps;
    $value = gmp_init($seed, 10);
    $high = gmp_intval($value >> 32);
    $low = gmp_intval($value & MASK);
    $wall = hrtime(true);
    $cpu = cpuNs();
    $actual = compute($name, $n, $high, $low);
    if ($actual !== $expected) {
        fwrite(STDERR, "PHP $name returned $actual, expected $expected\n");
        exit(1);
    }
    $cpu = cpuNs() - $cpu;
    $wall = hrtime(true) - $wall;
    echo "$name $round 1 $cpu $wall\n";
    fflush(STDOUT);
}
