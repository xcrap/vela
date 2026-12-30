"""Measure the conditional increments alone, without Ledger's file or scanner work."""
from pathlib import Path
import hashlib
import json
import statistics
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path.cwd()))
from apps import bench
import run

body = """.text
vc_main:
    movz x19, #8, lsl #16
    mov x24, #0
    mov x25, #0
    neg x0, x19
.loop:
    cmp x0, #0
    cinc x25, x25, gt
    cmp x0, #0
    cinc x24, x24, lt
    add x0, x0, #1
    cmp x0, x19
    b.le .loop
    cmp x24, x19
    b.ne vc_trap
    cmp x25, x19
    b.ne vc_trap
    ret
"""

core=Path('packages/vela/bootstrap/core')
with tempfile.TemporaryDirectory() as work:
    folder=Path(work)
    kernel=folder/'kernel.s'
    kernel.write_bytes(b''.join((core/f'{name}.s').read_bytes() for name in
                       ('program','kernel','collections','io','values','checks')))
    source=folder/'probe.s'
    source.write_text(body)
    files=[]
    tools=[]
    for i,linker in enumerate(sys.argv[1:]):
        tools.append(hashlib.sha256(Path(linker).read_bytes()).hexdigest())
        exe=folder/str(i)
        subprocess.run([linker,source,'-o',exe,'--kernel',kernel],check=True)
        exe.chmod(0o700)
        files.append(exe)
    assert len(files)==2
    rows=[]
    for i in range(-2,120):
        row=[0,0]
        for j in (i%2,1-i%2):
            row[j]=bench.measure(files[j],source,b'',process_clock=True)['cpu_ns']
        if i>=0:
            rows.append(row)
    a,b=zip(*rows)
    print(*(statistics.median(c)/1e6 for c in (a,b)),run.compare(b,a,0.05/4),file=sys.stderr)
    print(json.dumps(dict(linkers=tools,cpu_ns=rows),indent=2))
