#!/usr/bin/env python3
"""Repeat only the six main-sweep ticket cases with a timed-region alarm."""
import csv
import datetime as dt
import difflib
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_SHA = 'cc70844b11174b8d54bd7a3dcbbd5cce21510f813ca637b2e1b311cf1d96f8b1'
CASES = [('0.5', 1, 22728971), ('0.1', 9, 4986545)]
FLAGS = ['-O2', '-g', '-std=c11', '-Wall', '-Wextra', '-Wno-unused-variable', '-pthread', '-DUSE_PAUSE']
EVENTS = 'task-clock,cycles,instructions,cache-misses'
MASK = '0,1,2,3,4,5,6,7'
MARKER = 'PARALLEL_TIMEOUT: SIGALRM (60 s timed-region limit)'
FIELDS = ['F','lock','N','W','C','iters','run','status','timeout_source','return_code',
          'process_wall_s','time_s','ok','region_start_marker','region_end_marker',
          'alarm_marker','perf_used','log']


def sha(data):
    return hashlib.sha256(data).hexdigest()


def timestamp():
    return dt.datetime.now().astimezone().isoformat()


def patched(source):
    # Every anchor must occur exactly once in the verified archived source.
    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise RuntimeError('Unexpected source anchor: ' + repr(old))
        source = source.replace(old, new, 1)
    replace('#include <sched.h>\n', '#include <sched.h>\n#include <signal.h>\n')
    replace('static int benchmark(void) {', '''/* Separate diagnostic: stop the entire process if the timed region stalls.
   write() and _exit() are async-signal-safe; do not call printf in a handler. */
static void region_timeout_handler(int signo) {
    (void)signo;
    static const char msg[] = "PARALLEL_TIMEOUT: SIGALRM (60 s timed-region limit)\\n";
    (void)write(STDERR_FILENO, msg, sizeof(msg)-1);
    _exit(124);
}
static void install_region_alarm(void) {
    struct sigaction sa = {0};
    sa.sa_handler = region_timeout_handler;
    sigemptyset(&sa.sa_mask);
    if (sigaction(SIGALRM, &sa, NULL) != 0) {
        perror("sigaction SIGALRM"); exit(2);
    }
    sigset_t mask;
    sigemptyset(&mask);
    sigaddset(&mask, SIGALRM);
    int rc = pthread_sigmask(SIG_UNBLOCK, &mask, NULL);
    if (rc != 0) {
        fprintf(stderr, "pthread_sigmask: %s\\n", strerror(rc)); exit(2);
    }
}
static int benchmark(void) {''')
    replace('    locks_init();\n    pthread_barrier_init(&ready_barrier,NULL,(unsigned)N+1);\n    atomic_store(&go_signal,false); atomic_store(&finished,0);',
            '    install_region_alarm();\n    locks_init();\n    pthread_barrier_init(&ready_barrier,NULL,(unsigned)N+1);\n    atomic_store(&go_signal,false); atomic_store(&finished,0);')
    replace('    double t0=now_sec();\n    atomic_store_explicit(&go_signal,true,memory_order_release);',
            '    fputs("TIMED_REGION_START: deadline=60 s\\n", stderr);\n    fflush(stderr);\n    double t0=now_sec();\n    alarm(60);\n    atomic_store_explicit(&go_signal,true,memory_order_release);')
    replace('    for(int i=0;i<N;i++) pthread_join(threads[i],NULL);\n    double elapsed=now_sec()-t0;\n    getrusage(RUSAGE_SELF,&after);',
            '    for(int i=0;i<N;i++) pthread_join(threads[i],NULL);\n    double elapsed=now_sec()-t0;\n    alarm(0);\n    getrusage(RUSAGE_SELF,&after);\n    fprintf(stderr, "TIMED_REGION_END: elapsed_s=%.9f\\n", elapsed);')
    return source


def capture(cmd, timeout=10):
    try:
        p = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e) + '\n'


def run_case(cmd):
    start = time.monotonic()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, errors='replace', start_new_session=True, env={**os.environ, 'LC_ALL':'C'})
    watchdog = False
    try:
        out, err = p.communicate(timeout=75)
    except subprocess.TimeoutExpired:
        watchdog = True
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, err = p.communicate()
    except BaseException:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.communicate()
        raise
    return p.returncode, out, err, time.monotonic()-start, watchdog


def classify(rc, out, err, watchdog, W, iters):
    alarm_hit = MARKER in err
    start = 'TIMED_REGION_START:' in err
    end = 'TIMED_REGION_END:' in err
    results = [l for l in out.splitlines() if l.startswith('RESULT ')]
    values = dict(re.findall(r'(\w+)=([^\s]+)', results[0])) if len(results)==1 else {}
    elapsed = values.get('time_s','')
    ok = values.get('ok','')
    if watchdog:
        status, why = 'timeout', 'external_watchdog'
    elif alarm_hit and start and not end and not results:
        # A perf wrapper may propagate a different return code; the C marker is decisive.
        status, why = 'timeout', 'internal_alarm'
    elif alarm_hit:
        status, why = 'error', 'inconsistent_alarm_output'
    elif start and end and values:
        try:
            correct_config = (values['mode']=='bench' and values['lock']=='ticket' and
                              int(values['N'])==16 and int(values['W'])==W and
                              int(values['C'])==64 and int(values['iters'])==iters)
            seconds = float(elapsed)
            if not correct_config or not (seconds >= 0 and seconds < float('inf')):
                status, why = 'error', 'invalid_result'
            elif seconds > 60:
                status, why = 'timeout', 'completed_over_limit'
            elif rc==0 and ok=='1' and int(values['total'])==iters and int(values['hist_sum'])==iters*64:
                status, why = 'ok', ''
            else:
                status, why = 'incorrect' if ok=='0' else 'error', ''
        except (ValueError, KeyError):
            status, why = 'error', 'invalid_result'
    else:
        status, why = 'error', 'no_completed_result'
    return dict(status=status,timeout_source=why,time_s=elapsed,ok=ok,
                region_start_marker=int(start),region_end_marker=int(end),alarm_marker=int(alarm_hit))


def main():
    if len(sys.argv) != 1 and sys.argv[1:] != ['--no-perf']:
        sys.exit('Usage: python3 extra_experiments/timeout_followup.py [--no-perf]')
    source_path = ROOT/'src/benchmark.c'
    if not source_path.is_file():
        sys.exit('Cannot find original src/benchmark.c in project root.')
    original_bytes = source_path.read_bytes()
    # Accept a CRLF-only conversion on Windows, but no actual source change.
    canonical = original_bytes.replace(b'\r\n', b'\n')
    if sha(canonical) != EXPECTED_SHA:
        sys.exit('Source hash mismatch. Use the unchanged homework benchmark.c; no runs started.')
    if not sys.platform.startswith('linux') or not shutil.which('taskset'):
        sys.exit('Run from Linux/WSL with taskset installed.')
    allowed = sorted(os.sched_getaffinity(0))
    rc, lscpu = capture(['lscpu'])
    if rc or 'i7-4790' not in lscpu or allowed != list(range(8)):
        sys.exit('CPU model or accessible CPU mask differs from the main sweep; no runs started.')
    cc = shutil.which('gcc')
    if not cc:
        sys.exit('gcc not found. Install build-essential in WSL.')
    parent = ROOT/'timeout_followup_results'
    outdir = parent/dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    outdir.mkdir(parents=True, exist_ok=False)
    (outdir/'logs').mkdir()
    (outdir/'environment').mkdir()
    (outdir/'build').mkdir()
    meta = dict(started_local=timestamp(), source_sha256=sha(original_bytes),
                canonical_source_sha256=sha(canonical), expected_main_source_sha256=EXPECTED_SHA,
                platform=platform.platform(), allowed_cpu_ids=allowed, mask=MASK,
                main_workloads=[dict(F=f,W=w,C=64,iters=i,N=16,repetitions=3) for f,w,i in CASES],
                deadline_s=60, external_watchdog_s=75,
                note='Separate diagnostic only; original source/data not changed. Workloads from all six archived main-sweep timeout logs.')
    (outdir/'environment/lscpu.txt').write_text(lscpu)
    for name, cmd in [('lscpu-e',['lscpu','-e']),('uname',['uname','-a']),('gcc',[cc,'--version']),
                      ('governor',['cat','/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor']),
                      ('affinity',['taskset','-pc',str(os.getpid())]),('cache_line',['getconf','LEVEL1_DCACHE_LINESIZE'])]:
        code, txt = capture(cmd)
        (outdir/'environment'/f'{name}.txt').write_text(f'COMMAND: {shlex.join(cmd)}\nEXIT: {code}\n{txt}')
    source = canonical.decode('utf-8')
    new_source = patched(source)
    generated = outdir/'build/benchmark_timeout.c'
    generated.write_text(new_source)
    (outdir/'build/timeout_region.patch').write_text(''.join(difflib.unified_diff(source.splitlines(True),new_source.splitlines(True),fromfile='src/benchmark.c',tofile='benchmark_timeout.c')))
    shutil.copy2(Path(__file__), outdir/'timeout_followup.py')
    meta['generated_source_sha256'] = sha(generated.read_bytes())
    binary = outdir/'build/benchmark_timeout'
    compile_cmd = [cc,*FLAGS,str(generated),'-o',str(binary),'-pthread','-lm']
    meta['compile_command'] = compile_cmd
    rows=[]
    exit_status=0
    try:
        rc, txt = capture(compile_cmd, timeout=60)
        (outdir/'build/compile.log').write_text(f'COMMAND: {shlex.join(compile_cmd)}\nEXIT: {rc}\n{txt}')
        if rc:
            raise RuntimeError('Compilation failed; see build/compile.log')
        meta['binary_sha256'] = sha(binary.read_bytes())
        perf = None
        if '--no-perf' not in sys.argv:
            candidates = [os.environ.get('PERF'),os.environ.get('HW1_PERF_BIN'),'/usr/lib/linux-tools-6.8.0-151/perf',shutil.which('perf')]
            candidates = list(dict.fromkeys(c for c in candidates if c and os.path.isfile(c) and os.access(c,os.X_OK)))
            for j, candidate in enumerate(candidates):
                cmd = [candidate,'stat','-x,','-e',EVENTS,'--','true']
                code, txt = capture(cmd)
                (outdir/'environment'/f'perf_probe_{j}.txt').write_text(f'COMMAND: {shlex.join(cmd)}\nEXIT: {code}\n{txt}')
                if code==0:
                    perf = candidate
                    break
        meta['perf_executable'] = perf
        meta['perf_events'] = EVENTS if perf else None
        print('Output:', outdir, flush=True)
        print('Perf:', perf or 'unavailable/disabled; running directly', flush=True)
        with (outdir/'timeout_results.csv').open('w',newline='') as fcsv:
            writer = csv.DictWriter(fcsv,fieldnames=FIELDS)
            writer.writeheader(); fcsv.flush()
            for frac,W,iters in CASES:
                for rep in (1,2,3):
                    tag=f'ticket_F{frac}_N16_r{rep}'
                    cmd = ['taskset','-c',MASK,str(binary),'--mode','bench','--lock','ticket','--threads','16','--W',str(W),'--C','64','--iters',str(iters)]
                    if perf:
                        cmd = [perf,'stat','-x,','-e',EVENTS,'--',*cmd]
                    print(f'[{len(rows)+1}/6] F={frac}, N=16, repetition {rep}',flush=True)
                    started=timestamp()
                    rc, stdout, stderr, wall, watchdog = run_case(cmd)
                    result=classify(rc,stdout,stderr,watchdog,W,iters)
                    log=f'logs/{tag}.txt'
                    row=dict(F=frac,lock='ticket',N=16,W=W,C=64,iters=iters,run=rep,
                             return_code=rc,process_wall_s=f'{wall:.6f}',perf_used=int(bool(perf)),log=log,**result)
                    (outdir/log).write_text(f'TIMESTAMP: {started}\nCOMMAND: {shlex.join(cmd)}\nSTATUS: {row["status"]}\nTIMEOUT_SOURCE: {row["timeout_source"]}\nRETURN_CODE: {rc}\nPROCESS_WALL_S: {wall:.6f}\nEXTERNAL_WATCHDOG: {int(watchdog)}\nSTDOUT:\n{stdout}\nSTDERR / PERF:\n{stderr}\n')
                    writer.writerow(row); fcsv.flush(); rows.append(row)
                    print(f'  {row["status"]} ({row["timeout_source"] or "completed"}), process wall {wall:.3f} s',flush=True)
        if any(r['status'] not in ('ok','timeout') or r['timeout_source'] not in ('','internal_alarm') for r in rows):
            exit_status=1
    except KeyboardInterrupt:
        meta['interrupted']=True; exit_status=130
    except Exception as exc:
        meta['error']=str(exc); print(str(exc),file=sys.stderr); exit_status=1
    finally:
        meta.update(finished_local=timestamp(),completed_rows=len(rows),internal_alarm_timeouts=sum(r['timeout_source']=='internal_alarm' for r in rows),
                    external_watchdog_timeouts=sum(r['timeout_source']=='external_watchdog' for r in rows),exit_status=exit_status)
        (outdir/'metadata.json').write_text(json.dumps(meta,indent=2)+'\n')
        archive=outdir.with_suffix('.zip')
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
            for p in sorted(outdir.rglob('*')):
                if p.is_file(): z.write(p,p.relative_to(outdir.parent))
        print(f'Completed rows: {len(rows)}/6. Internal alarm timeouts: {meta["internal_alarm_timeouts"]}.',flush=True)
        print('Results ZIP:',archive,flush=True)
    return exit_status


if __name__=='__main__':
    sys.exit(main())
