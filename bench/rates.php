<?php
declare(strict_types=1);

function fee(int $amount): int {
    return $amount < 4000 ? 100 : intdiv(3 * $amount + 99, 100);
}
