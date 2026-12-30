// Remove linker-only names, preserving every function body and index.
import { readFileSync, writeFileSync } from 'node:fs';
const wasm = readFileSync(process.argv[2]);
const mod = new WebAssembly.Module(wasm);
if (WebAssembly.Module.imports(mod).length) throw Error("unresolved import");
let p = 8;
function leb() {
  let n = 0, shift = 0;
  while (shift <= 28 && p < wasm.length) {
    const b = wasm[p++];
    n += (b & 127) * 2 ** shift;
    if (b < 128) return n;
    shift += 7;
  }
  throw Error("invalid section length");
}
function encode(n) {
  const out = [];
  while (n >= 128) { out.push(128 | (n & 127)); n >>>= 7; }
  return Buffer.from([...out,n]);
}
const hidden = new Set(["runVela", "foldMatch", "provider"]);
while (p < wasm.length) {
  const start = p, id = wasm[p++], size = leb(), stop = p + size;
  if (id !== 7) { p = stop; continue; }
  const count = leb(), keep = [];
  for (let i=0; i<count; i++) {
    const a = p, len = leb(), key = wasm.toString('utf8',p,p+len);
    p += len+1;
    leb();
    if (!hidden.delete(key)) keep.push(wasm.subarray(a,p));
  }
  if (hidden.size || p !== stop) throw Error("unexpected exports");
  const section = Buffer.concat([encode(keep.length),...keep]);
  writeFileSync(process.argv[3],Buffer.concat([wasm.subarray(0,start+1),encode(section.length),section,wasm.subarray(p)]));
  break;
}
if (hidden.size) throw Error("missing exports");
