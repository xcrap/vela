from pathlib import Path
import sys
sys.path.insert(0,str(Path.cwd()))
from bench.run import KERNELS, BENCH, standalone_object
out=Path('.build',sys.argv[1]).resolve()
out.mkdir(exist_ok=True)
standalone_object(BENCH/"kernels.vel", out/'program.o',['vela_'+name+':uu' for name in KERNELS])
