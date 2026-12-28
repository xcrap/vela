use std::{
    env,
    ffi::{c_char, c_int, c_void, CString},
    process::ExitCode,
    ptr,
};

type Handle = *mut c_void;
const SQLITE_OPEN_READONLY: c_int = 1;
const SQLITE_ROW: c_int = 100;
const SQLITE_DONE: c_int = 101;

#[link(name = "sqlite3")]
extern "C" {
    fn sqlite3_open_v2(
        path: *const c_char,
        db: *mut Handle,
        flags: c_int,
        vfs: *const c_char,
    ) -> c_int;
    fn sqlite3_prepare_v2(
        db: Handle,
        sql: *const c_char,
        len: c_int,
        stmt: *mut Handle,
        tail: *mut *const c_char,
    ) -> c_int;
    fn sqlite3_step(stmt: Handle) -> c_int;
    fn sqlite3_column_int64(stmt: Handle, column: c_int) -> i64;
    fn sqlite3_finalize(stmt: Handle) -> c_int;
    fn sqlite3_close(db: Handle) -> c_int;
}

fn run() -> Result<(), &'static str> {
    let path = env::args()
        .nth(1)
        .filter(|_| env::args().len() == 2)
        .ok_or("usage: balance PATH")?;
    let path = CString::new(path).map_err(|_| "invalid path")?;
    let query = c"SELECT count(*) AS entries, coalesce(sum(cents), 0) AS net_cents FROM ledger";
    let mut db = ptr::null_mut();
    let mut stmt = ptr::null_mut();
    // The paths and SQL are NUL-terminated. Both handles stay live while reading the
    // single result row, then the statement is finalized before closing the database.
    let (entries, cents) = unsafe {
        if sqlite3_open_v2(path.as_ptr(), &mut db, SQLITE_OPEN_READONLY, ptr::null()) != 0 {
            sqlite3_close(db);
            return Err("cannot open database");
        }
        if sqlite3_prepare_v2(db, query.as_ptr(), -1, &mut stmt, ptr::null_mut()) != 0 {
            sqlite3_close(db);
            return Err("expected a ledger table with a cents column");
        }
        let row = if sqlite3_step(stmt) == SQLITE_ROW {
            let entries = sqlite3_column_int64(stmt, 0);
            let cents = sqlite3_column_int64(stmt, 1);
            (sqlite3_step(stmt) == SQLITE_DONE).then_some((entries, cents))
        } else {
            None
        };
        let finish = sqlite3_finalize(stmt);
        let closed = sqlite3_close(db);
        if finish != 0 || closed != 0 {
            return Err("query failed");
        }
        row.ok_or("query failed")?
    };
    println!("[{{\"entries\":{entries},\"net_cents\":{cents}}}]");
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(message) => {
            eprintln!("{message}");
            ExitCode::FAILURE
        }
    }
}
