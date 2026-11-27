#!/usr/bin/env python3
"""Pre-flight guide for the local agent before running any long benchmarks."""
from pathlib import Path
import os, platform, shutil, subprocess, sys
from run_experiments import find_perf_binary

def call(args):
    try:
        p=subprocess.run(args,capture_output=True,text=True,timeout=15)
        return (p.stdout+p.stderr).strip()
    except Exception as exc:
        return f'UNAVAILABLE: {exc}'

print('PARALLEL PROCESSING HW1 -- HARDWARE PREFLIGHT')
print('Python:',sys.version.split()[0], 'platform:',platform.platform())
print('Allowed CPUs:', sorted(os.sched_getaffinity(0)))
print('H by current affinity:',len(os.sched_getaffinity(0)))
for cmd in [['nproc'],['lscpu'],['lscpu','-e=CPU,CORE,SOCKET,NODE,MAXMHZ,ONLINE'],
            ['getconf','LEVEL1_DCACHE_LINESIZE'],['bash','-lc','cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>&1']]:
    print('\n$',' '.join(cmd),'\n',call(cmd))
for name in ('gcc','make','taskset','perf','python3','lscpu'):
    print(f'{name}: {shutil.which(name) or "MISSING"}')
print('Actual runnable perf binary:',find_perf_binary() or 'NOT FOUND')
for name in ('matplotlib','pandas','numpy'):
    try:
        mod=__import__(name)
        print(f'{name}: installed {getattr(mod,"__version__","")}')
    except ImportError:
        print(f'{name}: MISSING')
print('\nCHECK MANUALLY:')
print('1. Native bare metal, VM, or WSL? Document accurately.')
print('2. Intel hybrid? Identify P-core logical CPU IDs, and use ONLY those with taskset -c.')
print('3. SMT siblings: identical CORE/SOCKET in lscpu -e; cross-core: distinct CORE, same SOCKET.')
print('4. NUMA second socket? If not present, classify comparison as unavailable.')
print('5. Close heavy processes. Choose a stable CPU frequency governor if permitted.')
print('6. Record prediction paragraphs before starting Task 4; do not edit afterward.')
print('7. If perf fails because of permissions, ask the machine owner for safe perf_event_paranoid access; do not invent readings.')
