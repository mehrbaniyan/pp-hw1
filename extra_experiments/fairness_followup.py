#!/usr/bin/env python3
"""Run on the original WSL machine only. Separate builds; never change src or data."""
from pathlib import Path
import argparse, csv, datetime as dt, hashlib, json, os, re, subprocess, zipfile, statistics

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src/benchmark.c'
EXPECTED = 'cc70844b11174b8d54bd7a3dcbbd5cce21510f813ca637b2e1b311cf1d96f8b1'
LOCKS = ('tas','ttas','backoff','ticket','mutex')
TRACK = '''        if(atomic_exchange_explicit(&fair_previous,a->tid,memory_order_relaxed)!=a->tid)
            atomic_fetch_add_explicit(&handoff_transitions,1,memory_order_relaxed);
'''
CHECK = '''    /* Reconstruct exactly from local acquisition counts, outside the timer. */
    shared_t expected = {0};
    for (int i = 0; i < N; ++i) {
        uint64_t n = args[i].count;
        if (n == 0) continue;
        shared_t one = {0};
        if (C == 0) one.total = 1;
        else shared_work(&one, (uint64_t)i + 12345, C);
        expected.total += one.total * n;
        for (int j = 0; j < NBUCKETS; ++j)
            expected.hist[j] += one.hist[j] * n;
        if (one.max_score > expected.max_score)
            expected.max_score = one.max_score;
    }
    int ok = fair_shared.total == expected.total &&
             fair_shared.max_score == expected.max_score;
    uint64_t hist_sum = 0, expected_hist = 0;
    for (int j = 0; j < NBUCKETS; ++j) {
        if (fair_shared.hist[j] != expected.hist[j]) ok = 0;
        hist_sum += fair_shared.hist[j];
        expected_hist += expected.hist[j];
    }
    printf("CHECK ok=%d actual_total=%" PRIu64 " expected_total=%" PRIu64
           " actual_hist=%" PRIu64 " expected_hist=%" PRIu64
           " actual_max=%" PRIu64 " expected_max=%" PRIu64 "\\n",
           ok, fair_shared.total, expected.total, hist_sum, expected_hist,
           fair_shared.max_score, expected.max_score);
'''

def replace_once(s, old, new):
    if s.count(old) != 1:
        raise RuntimeError('Unexpected source structure: ' + old[:80])
    return s.replace(old,new,1)

def variants(s):
    # Only change fairness; keep lock algorithms and timed regions unchanged.
    s = replace_once(s, '    long double jain=(sum>0)?', CHECK+'    long double jain=(sum>0)?')
    s = replace_once(s, '    pthread_mutex_destroy(&L.mutex);return 0;\n}\nstatic volatile uint64_t *false_counters;', '    pthread_mutex_destroy(&L.mutex);return !ok;\n}\nstatic volatile uint64_t *false_counters;')
    return {'tracked':s, 'clean':replace_once(s,TRACK,'')}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('group',choices=['required','optional','all'],nargs='?',default='all')
    args=ap.parse_args()
    s=SRC.read_bytes(); h=hashlib.sha256(s).hexdigest()
    if h != EXPECTED: raise SystemExit('Source hash differs; stop and retain original files.')
    if not set(range(8)).issubset(os.sched_getaffinity(0)): raise SystemExit('Logical CPUs 0–7 must be accessible.')
    cpu=Path('/proc/cpuinfo').read_text()
    if 'i7-4790' not in cpu: raise SystemExit('Not the original i7-4790 host; do not collect measurements.')
    out=ROOT/'fairness_followup_results'/dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f'); out.mkdir(parents=True)
    def record(cmd, name, timeout=60):
        try:
            p=subprocess.run(cmd,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
            status='completed'; rc=p.returncode; stdout=p.stdout; stderr=p.stderr
        except subprocess.TimeoutExpired as e:
            status='timeout';rc=None;stdout=e.stdout or '';stderr=e.stderr or ''
            if isinstance(stdout,bytes):stdout=stdout.decode(errors='replace')
            if isinstance(stderr,bytes):stderr=stderr.decode(errors='replace')
        (out/(name+'.log')).write_text(json.dumps({'command':cmd,'status':status,'returncode':rc,'time':dt.datetime.now().astimezone().isoformat()})+'\nSTDOUT:\n'+stdout+'\nSTDERR:\n'+stderr)
        return status,rc,stdout
    for name,cmd in [('lscpu',['lscpu']),('lscpu_e',['lscpu','-e']),('uname',['uname','-a']),('governor',['cat','/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor']),('gcc',['gcc','--version'])]:record(cmd,name)
    (out/'source_hash.txt').write_text(h+'  src/benchmark.c\n')
    (out/'runner.py').write_bytes(Path(__file__).read_bytes())
    for v,code in variants(s.decode()).items():
        source=out/(v+'.c'); source.write_text(code)
        status,rc,_=record(['gcc','-O2','-g','-std=c11','-Wall','-Wextra','-Wno-unused-variable','-pthread','-DUSE_PAUSE',str(source),'-o',str(out/v),'-lm'],'compile_'+v)
        if rc!=0: raise SystemExit(f'Compilation failed; retain {out}')
    configs=[]
    if args.group in ('required','all'):
        # Same one-second comparison, with and without transition bookkeeping.
        for n in (8,16):
            for lock in LOCKS:
                for v in ('tracked','clean'):
                    configs.append(('fair_control',v,lock,n,64,1,-1,-1))
        for a,b in ((0,1),(0,2),(-1,-1)):
            for v in ('tracked','clean'):
                configs.append(('handoff_control',v,'ticket',2,0,1,a,b))
    if args.group in ('optional','all'):
        # Extra N values test the onset of oversubscription. Reuse H/2H from required batch when available.
        for n in (4,6,8,9,10,12,14,16):
            if args.group=='all' and n in (8,16): continue
            for lock in ('ticket','mutex'): configs.append(('threshold','clean',lock,n,64,1,-1,-1))
        for n in (8,16):
            for seconds in ((5,) if args.group=='all' else (1,5)):
                configs.append(('duration','clean','ticket',n,64,seconds,-1,-1))
    fields=['group','variant','lock','N','C','seconds','cpu0','cpu1','run','status','returncode','ok','time_s','total','min','max','ratio','jain','transitions','csw','task_clock_ms','counts','actual_total','expected_total','actual_hist','expected_hist','actual_max','expected_max','acq_per_second','ns_per_acquisition','log']
    rows=[]
    with (out/'raw.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fields,extrasaction='ignore');writer.writeheader()
        for rep in (1,2,3):
            for i,(group,v,lock,n,c,seconds,a,b) in enumerate(configs):
                mask=f'{a},{b}' if a>=0 else '0-7'
                tag=f'{i:03d}_{group}_{v}_{lock}_N{n}_C{c}_{seconds}s_{a}_{b}_r{rep}'
                cmd=['taskset','-c',mask,str(out/v),'--mode','handoff' if c==0 else 'fair','--lock',lock,'--threads',str(n),'--W','0','--C',str(c),'--seconds',str(seconds),'--cpu0',str(a),'--cpu1',str(b)]
                status,rc,stdout=record(cmd,tag,timeout=60)
                row=dict(group=group,variant=v,lock=lock,N=n,C=c,seconds=seconds,cpu0=a,cpu1=b,run=rep,status=status,returncode=rc,log=tag+'.log')
                for line in stdout.splitlines():
                    if line.startswith(('RESULT ','CHECK ')):row.update(re.findall(r'(\w+)=([^\s]+)',line))
                row['status']='ok' if rc==0 and row.get('ok')=='1' else ('timeout' if status=='timeout' else 'failed')
                if row['status']=='ok' and float(row['time_s'])>0 and int(row['total'])>0:
                    row['acq_per_second']=int(row['total'])/float(row['time_s']);row['ns_per_acquisition']=1e9/row['acq_per_second']
                writer.writerow(row);f.flush();rows.append(row)
                print(tag,row['status'],flush=True)
    # Do not calculate a three-run median unless all three trials completed and passed.
    metrics=('time_s','total','jain','ratio','acq_per_second','ns_per_acquisition','task_clock_ms','csw')
    with (out/'medians.csv').open('w',newline='') as f:
        keys=['group','variant','lock','N','C','seconds','cpu0','cpu1']
        cols=keys+['valid_runs']+[x+'_'+suffix for x in metrics for suffix in ('median','min','max')]
        w=csv.DictWriter(f,cols);w.writeheader()
        for config in configs:
            vals=dict(zip(keys,config)); group=[r for r in rows if all(str(r[k])==str(v) for k,v in vals.items()) and r['status']=='ok']; vals['valid_runs']=len(group)
            if len(group)==3:
                for metric in metrics:
                    x=[float(r[metric]) for r in group if metric in r]
                    if len(x)==3: vals.update({metric+'_median':statistics.median(x),metric+'_min':min(x),metric+'_max':max(x)})
            w.writerow(vals)
    archive=out.with_suffix('.zip')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file():z.write(p,arcname=out.name+'/'+p.name)
    print('Results:',archive)

if __name__=='__main__':main()
