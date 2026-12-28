<?php
declare(strict_types=1);
require __DIR__ . '/../input.php';

try {
    $db = new Pdo\Sqlite('sqlite:' . inputPath($argv), options: [
        Pdo\Sqlite::ATTR_OPEN_FLAGS => Pdo\Sqlite::OPEN_READONLY,
    ]);
    $query = 'SELECT count(*) AS entries, coalesce(sum(cents), 0) AS net_cents FROM ledger';
    $rows = $db->query($query)->fetchAll(PDO::FETCH_ASSOC);
    echo json_encode($rows, JSON_THROW_ON_ERROR), "\n";
} catch (Throwable $error) {
    reject($error->getMessage());
}
