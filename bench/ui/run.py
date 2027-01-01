"""Run four independent elapsed-time harnesses in order on one Apple Silicon host."""
import argparse
import datetime
import json
import os
from pathlib import Path
import platform
import subprocess
from report import PINS, save

ROOT = Path(__file__).resolve().parents[2]


def output(cwd, *args):
    return subprocess.check_output(args,cwd=cwd,text=True).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('peers', type=Path, help='parent directory of the pinned BloodUI, gpui and rune checkouts')
    parser.add_argument('out', type=Path, help='fresh directory for this run')
    args = parser.parse_args()
    peers, out = args.peers.resolve(), args.out.resolve()
    for name, revision in PINS.items():
        cwd = peers/name
        if output(cwd,'git','rev-parse','HEAD') != revision or output(cwd,'git','status','--porcelain'):
            parser.error(f'expected clean {name} at {revision}')
    if out.exists():
        parser.error('choose a fresh output directory')
    out.mkdir(parents=True)
    metadata = dict(arch=platform.machine(), os=platform.mac_ver()[0],
                    machine=output(ROOT,'sysctl','-n','machdep.cpu.brand_string'),
                    blood=output(ROOT,'blood','--version'), rust=output(ROOT,'rustc','+1.101.0','--version'),
                    workspace=output(ROOT,'git','rev-parse','HEAD'),
                    package=output(ROOT/'packages/vela-ui','git','rev-parse','HEAD'),
                    localChanges=bool(output(ROOT,'git','status','--porcelain')), runs=[])
    criterion = out/'criterion'
    env = dict(os.environ, CRITERION_HOME=str(criterion))

    def run(label, cwd, *args):
        print(label,flush=True)
        record = dict(label=label, start=datetime.datetime.now().astimezone().isoformat(),
                      load=os.getloadavg(), exit=None)
        metadata['runs'].append(record)
        with (out/(label+'.log')).open('x') as log:
            result = subprocess.run(args,cwd=cwd,env=env,stdout=log,stderr=subprocess.STDOUT)
        record['exit'] = result.returncode
        (out/'machine.json').write_text(json.dumps(metadata,indent=2)+'\n')
        result.check_returncode()

    run('conformance',peers/'BloodUI','blood','test','-k','GPUI conformance')
    run('blood',peers/'BloodUI','blood','bench','--samples','10','--save',out/'blood.json')
    run('rune',peers/'rune','target/perf/perf-bench','--runs','11','--out',out/'rune.json')
    for test in ('dashboard_table','realistic_ui'):
        run(test,peers/'gpui','cargo','+1.101.0','bench','--locked','-p','gpui_platform',
            '--features','bench-support','--bench',test,'--','--noplot')
    run('vela',ROOT,'./vela','ui','bench','--samples','11','--json',out/'vela.json')
    save(out, criterion)


if __name__ == '__main__':
    main()
