// Rust ports of anomalyco/blood v0.0.24 bench/bvr (MIT, see ../../../LICENSE).
// Construct the inputs once per process, as in Blood's --only mode.
mod ast;
mod codec;
mod collections;
mod compute;
mod data;
mod diff;
mod features;
mod scan;

use std::hint::black_box;
use std::time::Instant;

const SEED: u64 = 0xcbf29ce484222325;
const GOLDEN: u64 = 0x9e3779b97f4a7c15;

fn mix(mut x: u64) -> u64 {
    x = (x ^ (x >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94d049bb133111eb);
    x ^ (x >> 31)
}

fn fold(acc: u64, x: u64) -> u64 {
    (acc ^ x).wrapping_mul(0x100000001b3)
}

fn lcg(x: &mut u64) -> u64 {
    *x = x
        .wrapping_mul(6364136223846793005)
        .wrapping_add(1442695040888963407);
    *x
}

fn prepare(row: &str) -> Box<dyn Fn() -> u64> {
    // All fixtures are outside the sampling loop. Protect each input against
    // specialization or reuse by LLVM without putting a barrier in inner loops.
    macro_rules! loaded {
        ($generate:expr, $kernel:path) => {{
            let input = $generate;
            Box::new(move || $kernel(black_box(&input)))
        }};
    }
    macro_rules! sized {
        ($n:expr, $kernel:path) => {
            Box::new(|| $kernel(black_box($n)))
        };
    }
    match row {
        "vec_sum_i64" => loaded!(data::words(4_000_000), data::sum),
        "bytes_eq" => loaded!((data::bytes(1 << 23), data::bytes(1 << 23)), data::equal),
        "str_split_lines" => loaded!(data::text(1 << 22), data::lines),
        "u64_to_str" => loaded!(data::words(4_000_000), data::format),
        "str_to_u64" => loaded!(data::decimals(200_000), data::parse),
        "hex_encode" => loaded!(data::bytes(1 << 21), codec::encode),
        "hex_decode" => loaded!(faster_hex::hex_string(&data::bytes(1 << 21)), codec::decode),
        "json_parse" => loaded!(data::json(20_000), data::parse_json),
        "blake3_16mb" => loaded!(data::bytes(1 << 24), codec::blake3),
        "arena_alloc_20k" => sized!(20_000, collections::arena),
        "interner_100k" => loaded!(collections::keys(100_000), collections::interner),
        "bitset_and" => loaded!(collections::bitsets(10_000_000), collections::bitset_and),
        "map_u64_lookup" => loaded!(collections::map(200_000), collections::lookup),
        "map_str_insert" => loaded!(collections::keys(100_000), collections::insert),
        "diff_10k" => loaded!(diff::texts(10_000), diff::diff),
        "str_push" => sized!(1_000_000, data::push_str),
        "map_count_words" => sized!(2_000_000, collections::count),
        "vec_sort_str" => sized!(51_200, collections::sort_str),
        "str_join" => sized!(200_000, data::join),
        "vec_sort_u64" => sized!(262_144, collections::sort_u64),
        "bytes_push" => sized!(4_000_000, collections::push_bytes),
        "map_insert_u64" => sized!(4_194_304, collections::insert_u64),
        "vec_index_write" => sized!(4_000_000, collections::index_write),
        "vec_push_pop" => sized!(4_000_000, collections::push_pop),
        "vec_push" => sized!(4_000_000, collections::push),
        "heapsort" => sized!(1 << 20, compute::heapsort),
        "nbody" => sized!(2_000_000, compute::nbody),
        "particles" => Box::new(|| compute::particles(black_box(4096), black_box(20_000))),
        "hashmap" => sized!(262_144, compute::hashmap),
        "ast_enum_fold" => loaded!(ast::forest(1000, 100), ast::evaluate),
        "closure_hof_chain" => loaded!(features::numbers(500_000), features::pipeline),
        "fails_propagate" => sized!(200_000, features::fails),
        "service_dispatch" => sized!(2_000_000, features::dispatch),
        "alloc_churn_mixed" => sized!(200_000, features::churn),
        "nested_map_vec_mut" => {
            let keys = features::symbols(2000);
            Box::new(move || features::nested(black_box(&keys), black_box(200_000)))
        }
        "bytes_find_any" => loaded!(scan::source(1 << 23), scan::keywords),
        "utf8_validate_16mb" => loaded!(scan::utf8(1 << 24), scan::validate),
        "f64_parse_and_fmt" => loaded!(codec::floats(100_000), codec::round_trip),
        "wire_varint_codec" => loaded!(codec::records(250_000), codec::wire),
        "zstd_decompress" => loaded!(codec::frame(), codec::decompress),
        "sha256_16mb" => loaded!(data::bytes(1 << 24), codec::sha256),
        _ => panic!("unknown BVR workload {row}"),
    }
}

fn main() {
    let row = std::env::args().nth(1).expect("usage: bvr-rust ROW");
    let run = prepare(&row);
    if std::env::var("BVR_CHECK").as_deref() == Ok("1") {
        println!("ROW {row} {} 0", run());
        return;
    }
    let mut times = [0; 5];
    let mut results = [0; 5];
    for (time, result) in times.iter_mut().zip(&mut results) {
        let start = Instant::now();
        *result = black_box(run());
        *time = start.elapsed().as_nanos();
    }
    assert!(
        results.iter().all(|&x| x == results[0]),
        "{row}: {results:?}"
    );
    times.sort_unstable();
    println!("ROW {row} {} {}", results[0], times[2]);
}

#[cfg(test)]
mod tests {
    #[test]
    fn published_checksums() {
        let mut rows = std::collections::BTreeSet::new();
        for line in include_str!("../../sums.tsv")
            .lines()
            .filter(|s| !s.starts_with('#'))
        {
            let (name, checksum) = line.split_once('\t').unwrap();
            assert!(rows.insert(name));
            assert_eq!(
                super::prepare(name)(),
                checksum.parse::<u64>().unwrap(),
                "{name}"
            );
        }
        assert_eq!(rows.len(), 41);
    }
}
