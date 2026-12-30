import hashlib, json, os, statistics, subprocess, sys
from pathlib import Path

root = Path(__file__).resolve().parent
old, new, pairs, calls, *rows = sys.argv[1:]
bins = [root/d/"trial" for d in (old,new)]
cpus = sorted(os.sched_getaffinity(0))
report = dict(labels=[old,new], cpu=cpus, calls=int(calls), data={}, method='thread CPU ns, one excluded warmup each process, alternate AB then BA, same CPU within pair, total ns across checked calls')
report["sha256"]=[hashlib.sha256(b.read_bytes()).hexdigest() for b in bins]
for name in rows:
    items=[]
    for i in range(int(pairs)):
        os.sched_setaffinity(0,[cpus[i//2 % len(cpus)]])
        runs=[None,None]
        for j in (i%2,1-i%2):
            runs[j]=[int(x) for x in subprocess.check_output([bins[j],name,str(i),calls]).split()]
        assert runs[0][:3]==runs[1][:3]
        items.append(dict(n=runs[0][0],seed=runs[0][1],expected=runs[0][2],cpu_ns=[r[3] for r in runs]))
    samples=[x['cpu_ns'] for x in items]
    report['data'][name]=items
    print(name, *(round(statistics.median(col)/int(calls)/1e6,3) for col in zip(*samples)),
          f"paired {100*(statistics.median(b/a for a,b in samples)-1):+.1f}%",sum(b<a for a,b in samples),file=sys.stderr)
print(json.dumps(report,indent=2))
