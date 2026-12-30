// Appended to the pinned upstream definitions, without running its speed test.
const fixtures = ensureFixtures(join(HERE, "fixtures"), false);
const expected = readExpected(join(HERE, "expected.tsv"), false);
const dir = process.argv[2];
const ledger = { fixtures: {}, rows: {}, node: process.version, gzip: gzipVersion };
for (const w of WORKLOADS) {
  const b = fixtures[w.fixture];
  if (b.length !== expected[w.id].bytes) throw Error(w.id + " length mismatch");
  ledger.fixtures[w.id] = { sha256: sha256(b), bytes: b.length, checksum: String(expected[w.id].checksum) };
}
// Boundary probes outside the corpus. Compare to the unmodified Rust worker.
function probe(m, name, input) {
  const {ptr,len} = putFixture(m, Buffer.from(input));
  try { return u64(m.ex["b_bench_"+name](ptr,len,0,1)); }
  finally { m.alloc.free(ptr,len); }
}
const reference = loadModule(join(dir, "rust-speed.wasm"), "reference");
for (const profile of ["speed","size","oz"]) {
  const row = ledger.rows[profile] = {};
  for (const language of ["vela","rust","blood"]) {
    const m = loadModule(join(dir,language+"-"+profile+".wasm"),language);
    for (const w of WORKLOADS) {
      const {ptr,len} = putFixture(m,fixtures[w.fixture]);
      try {
        for (const [seed,iter] of [[0,1],[43417,2]]) {
          const value = u64(m.ex[w.export](ptr,len,seed,iter));
          const want = foldFrom(expected[w.id].checksum, BigInt(seed), iter);
          if (value !== want) throw Error([profile,language,w.id,value,want].join(" "));
        }
      } finally { m.alloc.free(ptr,len); }
    }
    if (language === "vela") {
      for (const name of ["csv_parse", "csv_count"]) {
        for (const input of ['\n,', 'a,', ',,\r\n', '"a""b",",",\n', '\r\n\r', '"unterminated']) {
          if (probe(m,name,input) !== probe(reference,name,input))
            throw Error(name+" edge "+JSON.stringify(input));
        }
      }
      if (probe(m,"json_ndjson","{}\n") !== 0xdeadbeefdeadbeefn)
        throw Error("missing required fields accepted");
    }
    const gzip = execFileSync("gzip",["-9","-n","-c"],{input:m.bytes});
    row[language] = {bytes:m.bytes.length, gzip:gzip.length, sha256:sha256(m.bytes)};
    console.log(language,profile,m.bytes.length,gzip.length);
  }
  if (new Set(Object.values(row).map(x=>x.sha256)).size!==3) throw Error('duplicate module');
}
writeFileSync(join(dir,'sizes.json'),JSON.stringify(ledger,null,2)+'\n',{flag:'wx'});
