"""Build and validate, then optionally compare saved builds. Run from staged checkout."""
from pathlib import Path
import os, subprocess, sys, json, statistics, hashlib

base = Path('.build')
s = base/'slot_reads.vel'
expected = f"379\n138\n{4096*sum(13*i+((i+7)&255) for i in range(1024))}\n".encode()

def check(build):
    for case in ('empty','outside','clear',''):
        p = subprocess.run([build,case], capture_output=True, timeout=15)
        assert p.returncode == (70 if case else 0), (case,p)
        if not case: assert p.stdout == expected, p.stdout

def measure(build):
    with subprocess.Popen([build],stdout=subprocess.PIPE) as p:
        _,status,usage=os.wait4(p.pid,0)
        p.returncode=os.waitstatus_to_exitcode(status)
        assert not p.returncode and p.stdout.read()==expected
    return round(1e9*(usage.ru_utime+usage.ru_stime))

if sys.argv[1]=='build':
    folder=base/sys.argv[2]; folder.mkdir(exist_ok=True)
    subprocess.run(['./vela','build',s,'-o',folder/'reads'], check=True)
    check(folder/'reads')
    print('Correct',folder)
elif sys.argv[1]=='compare':
    builds=[base/name/'reads' for name in sys.argv[2:4]]
    for b in builds: check(b)
    cpus=sorted(os.sched_getaffinity(0)); samples=[]
    for i in range(int(sys.argv[4])):
        os.sched_setaffinity(0,[cpus[(i//2)%len(cpus)]])
        row=[0,0]
        for j in [i%2,1-i%2]: row[j]=measure(builds[j])
        samples.append(row)
    print(json.dumps(dict(cpus=cpus,sha256=[hashlib.sha256(b.read_bytes()).hexdigest() for b in builds],
                          cpu_ns=samples, medians=[statistics.median(c) for c in zip(*samples)]),indent=2))
