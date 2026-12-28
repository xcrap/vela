#include <sqlite3.h>
#include <stdio.h>

int main(int argc, char **argv) {
    if (argc != 2) {
        fputs("usage: balance PATH\n", stderr);
        return 1;
    }
    const char *query = "SELECT count(*) AS entries, coalesce(sum(cents), 0) AS net_cents FROM ledger";
    sqlite3 *db = NULL;
    sqlite3_stmt *stmt = NULL;
    int ok = sqlite3_open_v2(argv[1], &db, SQLITE_OPEN_READONLY, NULL) == SQLITE_OK &&
             sqlite3_prepare_v2(db, query, -1, &stmt, NULL) == SQLITE_OK &&
             sqlite3_step(stmt) == SQLITE_ROW;
    sqlite3_int64 entries = 0, cents = 0;
    if (ok) {
        entries = sqlite3_column_int64(stmt, 0);
        cents = sqlite3_column_int64(stmt, 1);
        ok = sqlite3_step(stmt) == SQLITE_DONE;
    }
    if (!ok) fprintf(stderr, "query failed, %s\n", sqlite3_errmsg(db));
    if (sqlite3_finalize(stmt) != SQLITE_OK) ok = 0;
    if (sqlite3_close(db) != SQLITE_OK) ok = 0;
    if (ok) printf("[{\"entries\":%lld,\"net_cents\":%lld}]\n", entries, cents);
    return !ok;
}
