"""Cross-target application checks. Run from an Apple Silicon workspace with Zig and Node."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
UI = ROOT/'packages/vela-ui/desktop'
VELA = ROOT/'vela'

# Supply two events while a caller still owns a vector and a reference to
# its first string. Check that bad input never becomes a Vela string.
APP = r'''
fn take() -> Result { return readFile(arg(1)) }
fn main() {
    items = stringVector()
    push(mut items, take()?)
    title = items[0]
    next = take()
    if !next.ok {
        print(next.error)
        return
    }
    push(mut items, next.value)
    print(title + "/" + items[1])
    print((0 - items.len) + 3)
    last = items[1]
    print(items[last.len])
}
'''
RUN = r'''
const fs = require('node:fs')
const {WASI}=require('node:wasi')
const wasi = new WASI({version:'preview1', returnOnExit:false})
const moduleBytes = fs.readFileSync(process.argv[1])
const instance = new WebAssembly.Instance(new WebAssembly.Module(moduleBytes), {
  wasi_snapshot_preview1: wasi.wasiImport
})
wasi.initialize(instance)
const app = instance.exports
for (const hex of process.argv.slice(2)) {
  if(app.resume_app()!==1) throw Error('expected a suspended read')
  const s = Buffer.from(hex, 'hex')
  const addr = app.provide_input(s.length)
  new Uint8Array(app.memory.buffer,addr,s.length).set(s)
}
if(app.resume_app()!==0) throw Error('expected a completed application')
'''


def invoke(*args, ok=True):
    process = subprocess.run(args,cwd=ROOT,text=True,capture_output=True,timeout=240)
    if (process.returncode == 0) != ok:
        raise AssertionError(f"{args[0]} returned {process.returncode}\n{process.stdout}\n{process.stderr}")
    return process


class Targets(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.source = self.work/'main.vel'
        self.out = self.work/'program'

    def test_resumable(self):
        self.source.write_text(APP)
        invoke(VELA,'build',self.source,'--target','wasm32-vela','-o',self.out)
        def run(payload, ok=True):
            return invoke('node','--no-warnings','-e',RUN,self.out,'olá🌊'.encode().hex(),payload.hex(),ok=ok)
        self.assertEqual(run(b'x').stdout,'olá🌊/x\n1\nx\n')
        self.assertEqual(run(b'').stdout,'olá🌊/\n1\nolá🌊\n')
        for bad in (b'\xff',b'\x00',b'\xe2\x99'):
            self.assertIn('invalid input text',run(bad).stdout)
        self.assertIn('bounds',run(b'xx',False).stderr)

    def test_unsupported_service(self):
        self.source.write_text('fn main() { print(home()) }')
        self.out.write_bytes(b'previous')
        for target in ('wasm32-vela','x86_64-windows-gnu'):
            r = invoke(VELA,'build',self.source,'--target',target,'-o',self.out,ok=False)
            self.assertIn('unsupported application runtime service',r.stderr)
            self.assertEqual(self.out.read_bytes(),b'previous')

    def test_opt_in(self):
        invoke(VELA,'build',UI/'counter.vel','-o',self.out,ok=False)
        self.assertFalse(self.out.exists())
        invoke(VELA,'build',UI/'counter.vel','--package','ui','-o',self.out)
        png = self.work/'counter.png'
        invoke(self.out,'--snapshot',png)
        self.assertEqual(png.read_bytes()[:8],b'\x89PNG\r\n\x1a\n')
        previous = self.out.read_bytes()
        self.source.write_text('extern fn uiWidth(n: u64) -> u64\nfn main() { print(uiWidth(1)) }')
        rejected = invoke(VELA,'build',self.source,'--package','ui','-o',self.out,ok=False)
        self.assertIn('uiWidth',rejected.stderr)
        self.assertEqual(self.out.read_bytes(),previous)


if __name__ == '__main__':
    unittest.main()
