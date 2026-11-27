#!/usr/bin/env python3
"""Run only on the original WSL machine. No original files are written."""
import argparse, datetime, hashlib, json, os, platform, shlex, shutil, signal, subprocess, sys, time
from pathlib import Path
from generate import generate
ROOT=Path(__file__).resolve().parent.parent
os.chdir(ROOT)
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('groups',nargs='*',default=['all'],help='E1 ... E12, priority (E9 E10), all')
p.add_argument('--allow-different-machine',action='store_true',help='Label nonmatching hardware; not comparable to original')
a=p.parse_args()
groups=[f'E{i}' for i in range(1,13)] if 'all' in a.groups else ['E9','E10'] if 'priority' in a.groups else [g.upper() for g in a.groups]
if any(g not in [f'E{i}' for i in range(1,13)] for g in groups): p.error('use E1 through E12, priority, or all')
source=ROOT/'src/benchmark.c'
if not source.is_file(): sys.exit('Extract extra_experiments/ alongside src/ and Makefile.')
cpus=os.sched_getaffinity(0)
cpuinfo=Path('/proc/cpuinfo').read_text(); release=platform.release()
if not set(range(8))<=cpus: sys.exit('Required logical CPUs 0-7 not accessible; check WSL configuration. No tests run.')
if ('i7-4790' not in cpuinfo or 'microsoft' not in release.lower() or len(cpus)!=8) and not a.allow_different_machine: sys.exit('Machine differs from archived i7-4790 / WSL2 / 8 CPUs. No tests run. Only override for explicitly separate evidence.')
expected='cc70844b11174b8d54bd7a3dcbbd5cce21510f813ca637b2e1b311cf1d96f8b1'
actual=hashlib.sha256(source.read_bytes()).hexdigest()
if actual!=expected: sys.exit('src/benchmark.c differs from archived source hash. Use the original ZIP, not an edited source.')
out=ROOT/'extra_results'/datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f'); out.mkdir(parents=True)
build=out/'build'; build.mkdir(); commands=out/'commands.jsonl'; results=out/'runs.jsonl'
print('New results:',out,flush=True)
meta={'groups':groups,'source_sha256':actual,'platform':platform.platform(),'cpu_affinity':sorted(cpus),'started':datetime.datetime.now().astimezone().isoformat(),'override':a.allow_different_machine}
(out/'metadata.json').write_text(json.dumps(meta,indent=2))
def run(label,cmd,limit=60):
    cmd=[str(x) for x in cmd]; log=out/(label+'.txt'); log.parent.mkdir(parents=True,exist_ok=True)
    with commands.open('a') as f: f.write(json.dumps({'label':label,'command':cmd})+'\n')
    print(label,flush=True); start=time.monotonic(); status='completed'; rc=None
    with log.open('w') as f:
        f.write('$ '+shlex.join(cmd)+'\n'); f.flush()
        try:
            with subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,start_new_session=True) as proc:
                try: rc=proc.wait(timeout=limit)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL); proc.wait(); status='timeout'
                except KeyboardInterrupt:
                    os.killpg(proc.pid,signal.SIGKILL); proc.wait(); raise
            if rc and status=='completed': status='nonzero' 
        except OSError as e: status='unavailable'; f.write(str(e)+'\n')
        f.write(f'\nRUN_STATUS={status} EXIT_CODE={rc}\n')
    with results.open('a') as f: f.write(json.dumps({'label':label,'status':status,'returncode':rc,'process_elapsed_s':time.monotonic()-start,'log':str(log.relative_to(out))})+'\n')
    return rc==0 and status=='completed'
for label,cmd in [('lscpu',['lscpu']),('lscpu_e',['lscpu','-e']),('uname',['uname','-a']),('gcc',['gcc','--version']),('cacheline',['getconf','LEVEL1_DCACHE_LINESIZE']),('governor',['cat','/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor']),('quota',['cat','/sys/fs/cgroup/cpu.max']),('mem',['free','-h'])]: run('environment/'+label,cmd,10)
shutil.copy2(source,build/'original.c'); shutil.copy2(ROOT/'extra_experiments/generate.py',build/'generate.py'); shutil.copy2(ROOT/'extra_experiments/run.py',build/'run.py'); shutil.copy2(ROOT/'extra_experiments/private_only.c',build/'private_only.c'); shutil.copy2(ROOT/'extra_experiments/race_overlap.c',build/'race_overlap.c'); generate(source,build)
flags=['gcc','-O2','-g','-std=c11','-Wall','-Wextra','-Wno-unused-variable','-pthread']
def compile(name,src,pause=True,asm=False):
    dest=build/(name+('.s' if asm else ''))
    cmd=flags+(['-DUSE_PAUSE'] if pause else [])+(['-S'] if asm else [])+[src,'-o',dest]+([] if asm else ['-lm'])
    if not run('compile/'+name+('_asm' if asm else ''),cmd,60): raise SystemExit(f'Compilation failed: see {out}/compile')
    return dest
b={}
def binary(name):
    if name not in b:
        if name=='private': src=ROOT/'extra_experiments/private_only.c'
        elif name=='overlap': src=ROOT/'extra_experiments/race_overlap.c'
        elif name in ('original','nopause'): src=source
        elif name=='pinned_off': src=build/'pinned.c'
        else: src=build/(name+'.c')
        b[name]=compile(name,src,name not in ('nopause','pinned_off'))
    return b[name]
perf=None
candidates=[os.environ.get('PERF'),'/usr/lib/linux-tools-6.8.0-151/perf',shutil.which('perf')]
for candidate in dict.fromkeys(x for x in candidates if x):
    if run('environment/perf_probe_'+str(candidates.index(candidate)),[candidate,'stat','-e','task-clock,cycles,instructions,cache-misses','--','true'],10):
        perf=candidate; break
meta['perf']=perf; (out/'metadata.json').write_text(json.dumps(meta,indent=2))
locks=['tas','ttas','backoff','ticket','mutex']; rounds=range(1,4)
def bench(label,name='original',mask='0-7',limit=60,counters=False,**kw):
    cmd=['taskset','-c',mask,binary(name)]
    for k,v in kw.items(): cmd += ['--'+k,str(v)]
    if counters and perf:
        dest=out/(label+'.perf'); dest.parent.mkdir(parents=True,exist_ok=True)
        cmd=[perf,'stat','-x,','-e','task-clock,context-switches,cycles,instructions,cache-misses','-o',dest,'--']+cmd
    return run(label,cmd,limit)
def mainbench(label,name='original',mask='0-7',L='serial',N=1,W=9,C=64,iters=5000927,**kw):
    return bench(label,name,mask,mode='bench',lock=L,threads=N,W=W,C=C,iters=iters,**kw)
def fair(label,name='original',mask='0-7',L='ticket',N=2,C=0,**kw):
    return bench(label,name,mask,limit=60,mode='handoff',lock=L,threads=N,C=C,seconds=1,**kw)
for g in groups:
    print('\n=== '+g+' ===',flush=True)
    if g=='E1':
        for r in rounds:
            for C in (16,64):
                for N in (2,4,8):
                    for name in ('original','atomic_total'):
                        mainbench(f'{g}/{name}_C{C}_N{N}_r{r}',name,L='nolock',N=N,W=1,C=C,iters=21652920)
                    for split in (0,1):
                        run(f'{g}/overlap_split{split}_C{C}_N{N}_r{r}',['taskset','-c','0-7',binary('overlap'),N,C,split,200000],60)
    elif g=='E2':
        compile('peterson_on',source,True,True); compile('peterson_off',source,False,True)
        for r in range(1,11):
            for name,variant in [('original','plain'),('original','volatile'),('original','seq_cst'),('nopause','plain'),('nopause','volatile'),('nopause','seq_cst'),('fence','volatile')]:
                bench(f'{g}/{name}_{variant}_r{r}',name,mode='peterson',variant=variant,iters=1000000)
    elif g=='E3':
        compile('ticket_store',build/'ticket_store.c',True,True)
        for r in rounds:
            for L in ['serial']+locks:
                bench(f'{g}/cost_{L}_r{r}','cost','0',mode='cost',lock=L,iters=10000000,counters=True)
                if L!='serial': mainbench(f'{g}/baseline_{L}_r{r}',mask='0')
                mainbench(f'{g}/main_{L}_r{r}',mask='0',L=L)
            bench(f'{g}/cost_ticket_store_r{r}','cost_store','0',mode='cost',lock='ticket',iters=10000000,counters=True)
            for N in (1,2,8):
                mainbench(f'{g}/store_correct_N{N}_r{r}','ticket_store',L='ticket',N=N)
                fair(f'{g}/store_fair_N{N}_r{r}','ticket_store',L='ticket',N=N,C=64)
    elif g=='E4':
        for r in rounds:
            for N in (8,16):
                for name,L in [('fair_trace',L) for L in locks]+[('fair_cap16','backoff'),('fair_cap256','backoff')]:
                    fair(f'{g}/{name}_{L}_N{N}_r{r}',name,L=L,N=N,C=64)
    elif g=='E5':
        for r in rounds:
            for pair in ('0,1','0,2'):
                for name in ('pinned','pinned_off'):
                    mainbench(f'{g}/{name}_{pair}_r{r}',name,pair,L='ttas',N=2,cpu0=0,cpu1=pair[-1],counters=True)
            for N in (8,16):
                for name in ('original','nopause'):
                    mainbench(f'{g}/{name}_N{N}_r{r}',name,L='ttas',N=N,counters=True)
    elif g=='E6':
        for r in rounds:
            for C in (0,16,64,128):
                bench(f'{g}/cal_C{C}_r{r}',mask='0',mode='calibrate',W=1,C=C,count=350000)
                for L in locks:
                    for name in ('original','no_bookkeeping'):
                        fair(f'{g}/{name}_{L}_C{C}_r{r}',name,'0,2',L,C=C,cpu0=0,cpu1=2)
            for L in locks:
                fair(f'{g}/sample_{L}_C64_r{r}','sample_trace','0,2',L,C=64,cpu0=0,cpu1=2)
    elif g=='E7':
        for r in rounds:
            for N in (8,16):
                for L in locks:
                    for name in ('fair_trace','holder_delay'):
                        fair(f'{g}/{name}_{L}_N{N}_r{r}',name,L=L,N=N,C=64)
        # Kernel trace is optional; use a separate probe, never infer success from a missing file.
        schedperf=perf or os.environ.get('PERF') or shutil.which('perf')
        if schedperf and run(f'{g}/sched_probe',[schedperf,'sched','record','-o',out/'E7/probe.data','--','true'],15):
            for N in (8,16):
                for L in locks:
                    label=f'{g}/sched_{L}_N{N}'; path=out/(label+'.data')
                    if run(label,[schedperf,'sched','record','-o',path,'--','taskset','-c','0-7',binary('sample_trace'),'--mode','fair','--lock',L,'--threads',N,'--C',64,'--seconds',1],60): run(label+'_timehist',[schedperf,'sched','timehist','-i',path],60)
        if shutil.which('strace'):
            run(f'{g}/mutex_futex',['strace','-f','-tt','-e','trace=futex','-o',out/'E7/mutex_futex.trace','taskset','-c','0-7',binary('original'),'--mode','fair','--lock','mutex','--threads',16,'--C',64,'--seconds',1],60)
    elif g=='E8':
        for r in rounds:
            for L in locks:
                bench(f'{g}/cal_{L}_r{r}',mode='calibrate',W=9,C=64,count=350000)
                mainbench(f'{g}/serial_{L}_r{r}'); mainbench(f'{g}/main_{L}_r{r}',L=L,N=4)
    elif g in ('E9','E10'):
        for r in rounds:
            pairs=['0,2,4,6','0,1,2,3,4,5,6,7'] if g=='E9' else ['0,1','0,2','0,4','0,6']
            for pair in pairs:
                run(f'{g}/compute_{pair}_r{r}',['taskset','-c',pair,binary('private'),9,5000927,*pair.split(',')],60)
                if g=='E10': fair(f'{g}/handoff_{pair}_r{r}',mask=pair,cpu0=0,cpu1=pair[-1])
            if g=='E10': fair(f'{g}/handoff_unpinned_r{r}',cpu0=-1,cpu1=-1)
    elif g=='E11':
        bench(f'{g}/layout','layout',mask='0',mode='bench',lock='serial',threads=1,W=1,C=64,iters=1)
        run(f'{g}/symbols',['nm','-n',binary('original')],15)
        run(f'{g}/symbols_aligned',['nm','-n',binary('aligned_lock')],15)
        for r in rounds:
            for name in ('original','aligned_lock'):
                mainbench(f'{g}/{name}_ttas_N8_r{r}',name,L='ttas',N=8)
    elif g=='E12':
        run(f'{g}/prediction_hash',['sha256sum','PREDICTIONS.md'],10)
        run(f'{g}/git_history',['git','log','--all','--format=fuller','--','PREDICTIONS.md','src/run_experiments.py','data/main.csv'],15)
        (out/'E12/NOTE.txt').write_text('Original git history or Quera submission receipt must be supplied separately. ZIP timestamps alone cannot prove first-sweep chronology.\n')
meta['finished']=datetime.datetime.now().astimezone().isoformat(); (out/'metadata.json').write_text(json.dumps(meta,indent=2))
# Convert machine-readable output to one flat CSV; preserve all raw text as well.
import csv, re
rows=[]
for line in results.read_text().splitlines():
    rec=json.loads(line); log=out/rec['log']
    for text in log.read_text(errors='replace').splitlines():
        if text.startswith(('RESULT ', 'TRACE_SUMMARY ', 'N=')):
            row={'label':rec['label'],'status':rec['status'],'exit_code':rec['returncode'],'record_type':text.split()[0] if not text.startswith('N=') else 'private_only'}
            row.update(dict(re.findall(r'([A-Za-z_][A-Za-z_0-9]*)=([^\s]+)',text))); rows.append(row)
if rows:
    with (out/'summary.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row))); w.writeheader(); w.writerows(rows)
# Archive only the new evidence, not the existing report/data. Executables are reproducible from generated sources.
import zipfile
archive=out.with_suffix('.zip')
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for f in sorted(out.rglob('*')):
        if f.is_file() and (f.parent!=build or f.suffix in ('.c','.py','.s')): z.write(f,f.relative_to(out.parent))
print('\nEvidence ZIP:',archive,flush=True)
