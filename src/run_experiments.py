#!/usr/bin/env python3
"""Reproducible collection for Parallel Processing HW1. Resume-safe and hardware-aware.

Never generates invented values. Every measurement creates a raw log and CSV record.
"""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / 'src/benchmark'
BIN_NOPAUSE = ROOT / 'src/benchmark_nopause'

PROTECTED_EXACT = {
    ROOT.resolve(),
    (ROOT / 'data').resolve(),
    (ROOT / 'figures').resolve(),
    (ROOT / 'analysis').resolve(),
    (ROOT / 'src').resolve(),
    (ROOT / 'docs').resolve(),
    (ROOT / 'hardware').resolve(),
    (ROOT / 'extra_experiments').resolve(),
    (ROOT / 'main_sweep_20261127').resolve(),
    (ROOT / 'overnight_run_20261124_010912').resolve(),
    (ROOT / 'extra_results').resolve(),
    (ROOT / 'fairness_followup_results').resolve(),
    (ROOT / 'timeout_followup_results').resolve(),
    (ROOT / 'compliance_followup_results').resolve(),
    (ROOT.parent / 'HW1_Archive').resolve(),
}

PROTECTED_TREES = (
    (ROOT / 'main_sweep_20261127').resolve(),
    (ROOT / 'overnight_run_20261124_010912').resolve(),
    (ROOT / 'extra_results').resolve(),
    (ROOT / 'fairness_followup_results').resolve(),
    (ROOT / 'timeout_followup_results').resolve(),
    (ROOT / 'compliance_followup_results').resolve(),
    (ROOT / 'figures').resolve(),
    (ROOT / 'analysis').resolve(),
    (ROOT / 'src').resolve(),
    (ROOT / 'docs').resolve(),
    (ROOT / 'hardware').resolve(),
    (ROOT.parent / 'HW1_Archive').resolve(),
)

FIELDS = {
    'main': [
        'lock', 'N', 'F', 'run', 'time_s', 'ops_min', 'ops_max', 'ok', 'W', 'C', 'iters',
        'total', 'hist_sum', 'expected_total', 'expected_hist', 'max_score',
        'csw', 'nvcsw', 'nivcsw', 'task_clock_ms', 'region_csw', 'region_nvcsw', 'region_nivcsw',
        'region_task_clock_ms', 'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions',
        'cache_misses', 'ipc', 'status', 'timeout_source', 'counter_source', 'perf_events',
    ],
    'serial': [
        'F', 'run', 'time_s', 'W', 'C', 'iters', 'total', 'hist_sum', 'max_score',
        'csw', 'nvcsw', 'nivcsw', 'task_clock_ms', 'region_csw', 'region_nvcsw', 'region_nivcsw',
        'region_task_clock_ms', 'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions',
        'cache_misses', 'ipc', 'status', 'timeout_source', 'counter_source', 'perf_events',
    ],
    'calibration': [
        'F_target', 'W', 'C', 'private_s', 'shared_s', 'F_measured', 'count', 'repeats',
        'csw', 'nvcsw', 'nivcsw', 'task_clock_ms', 'region_csw', 'region_nvcsw', 'region_nivcsw',
        'region_task_clock_ms', 'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions',
        'cache_misses', 'ipc', 'counter_source', 'perf_events',
    ],
    'race': [
        'F', 'C', 'N', 'run', 'time_s', 'expected_total', 'actual_total', 'expected_hist',
        'actual_hist', 'total_pct_error', 'hist_pct_error', 'ok', 'csw', 'nvcsw', 'nivcsw',
        'task_clock_ms', 'region_csw', 'region_nvcsw', 'region_nivcsw', 'region_task_clock_ms',
        'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions', 'cache_misses', 'ipc',
        'status', 'timeout_source', 'counter_source', 'perf_events',
    ],
    'peterson': [
        'variant', 'run', 'iterations', 'expected', 'actual', 'ok', 'time_s',
        'csw', 'nvcsw', 'nivcsw', 'task_clock_ms', 'region_csw', 'region_nvcsw', 'region_nivcsw',
        'region_task_clock_ms', 'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions',
        'cache_misses', 'ipc', 'status', 'timeout_source', 'counter_source', 'perf_events',
    ],
    'fairness': [
        'lock', 'N', 'run', 'time_s', 'total', 'min', 'max', 'ratio', 'jain', 'transitions',
        'expected_total', 'actual_total', 'expected_hist', 'actual_hist', 'max_score', 'expected_max', 'ok',
        'csw', 'nvcsw', 'nivcsw', 'task_clock_ms', 'region_csw', 'region_nvcsw', 'region_nivcsw',
        'region_task_clock_ms', 'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions',
        'cache_misses', 'ipc', 'counts', 'status', 'timeout_source', 'counter_source', 'perf_events',
    ],
    'handoff': [
        'lock', 'placement', 'cpu0', 'cpu1', 'observed_cpu0', 'observed_cpu1', 'observed_end0', 'observed_end1',
        'run', 'time_s', 'total', 'transitions', 'ns_per_acquisition', 'ns_per_transition',
        'expected_total', 'actual_total', 'expected_hist', 'actual_hist', 'max_score', 'expected_max', 'ok',
        'csw', 'nvcsw', 'nivcsw', 'task_clock_ms', 'region_csw', 'region_nvcsw', 'region_nivcsw',
        'region_task_clock_ms', 'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions',
        'cache_misses', 'ipc', 'status', 'timeout_source', 'counter_source', 'perf_events',
    ],
    'false_sharing': [
        'placement', 'N', 'run', 'iterations_per_thread', 'time_s', 'line_bytes',
        'csw', 'nvcsw', 'nivcsw', 'task_clock_ms', 'region_csw', 'region_nvcsw', 'region_nivcsw',
        'region_task_clock_ms', 'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions',
        'cache_misses', 'ipc', 'ok', 'status', 'timeout_source', 'counter_source', 'perf_events',
    ],
    'pause': [
        'pause', 'N', 'F', 'run', 'time_s', 'ok',
        'csw', 'nvcsw', 'nivcsw', 'task_clock_ms', 'region_csw', 'region_nvcsw', 'region_nivcsw',
        'region_task_clock_ms', 'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions',
        'cache_misses', 'ipc', 'status', 'timeout_source', 'counter_source', 'perf_events',
    ],
}


def validate_output_dir(target: Path, resume: bool = False) -> Path:
    """Reject unsafe, snapshot, archive, or unexpectedly pre-existing output directories."""
    resolved = target.resolve()
    if resolved in PROTECTED_EXACT:
        raise RuntimeError(f'Refusing unsafe output directory inside protected path: {resolved}')
    for tree in PROTECTED_TREES:
        if resolved == tree or tree in resolved.parents:
            raise RuntimeError(f'Refusing to write inside protected historical/project directory: {resolved}')
    if resolved == (ROOT / 'corrected_sweep_results').resolve():
        raise RuntimeError('Output path must be a unique session subdirectory under corrected_sweep_results/, not its root.')
    if resolved.exists() and not resolved.is_dir():
        raise RuntimeError(f'Output path exists and is not a directory: {resolved}')
    if resolved.exists() and any(resolved.iterdir()) and not resume:
        raise RuntimeError(
            f'Output directory already exists and is non-empty: {resolved}. '
            'Use a new session directory or pass --resume --out-dir explicitly to resume.'
        )
    return resolved


def cmdout(args, timeout=10):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.stdout + ('\nSTDERR:\n' + p.stderr if p.stderr else '')
    except Exception as exc:
        return f'Unavailable: {exc}'


def git_info():
    info = {}
    for key, args in (
        ('git_commit', ['git', 'rev-parse', 'HEAD']),
        ('git_branch', ['git', 'rev-parse', '--abbrev-ref', 'HEAD']),
        ('git_status_short', ['git', '-c', 'core.autocrlf=true', 'status', '--short']),
        ('git_log_recent', ['git', 'log', '--oneline', '--decorate', '-n', '5']),
    ):
        try:
            p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=5)
            info[key] = p.stdout.strip() if p.returncode == 0 else ''
        except Exception:
            info[key] = ''
    return info


def parse_result(raw):
    for line in raw.splitlines():
        if not line.startswith('RESULT '):
            continue
        result = {}
        for token in line.split()[1:]:
            if '=' not in token:
                continue
            k, v = token.split('=', 1)
            try:
                result[k] = (
                    float(v)
                    if re.search(r'[.eE]', v)
                    and re.fullmatch(r'[+\-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+\-]?\d+)?', v)
                    else int(v)
                )
            except ValueError:
                result[k] = v
        return result
    return {}


def is_user_only_event(event_label):
    """Recognize perf's implicit :u scope under restricted perf_event_paranoid."""
    parts = event_label.strip().split(':', 1)
    if len(parts) == 1:
        return False
    modifiers = parts[1].split('/', 1)[0]
    return 'u' in modifiers and 'k' not in modifiers


def parse_perf(raw):
    result = {}
    for line in raw.splitlines():
        pieces = line.split(',')
        if len(pieces) < 3:
            continue
        value, event_label = pieces[0].strip(), pieces[2].strip()
        event = event_label.split(':', 1)[0]
        if event == 'context-switches' and is_user_only_event(event_label):
            continue
        try:
            n = float(value.replace(' ', ''))
        except ValueError:
            continue
        key = {
            'context-switches': 'csw',
            'task-clock': 'task_clock_ms',
            'cycles': 'cycles',
            'instructions': 'instructions',
            'cache-misses': 'cache_misses',
        }.get(event)
        if key:
            result[key] = int(n) if key in ('csw', 'cycles', 'instructions', 'cache_misses') else n
    if result.get('cycles', 0) > 0 and result.get('instructions') is not None:
        result['ipc'] = result['instructions'] / result['cycles']
    return result


def is_confirmed_perf_launch_failure(rc: int, out: str, err: str, proc_status: str,
                                     parsed: dict, perf_vals: dict,
                                     alarm_hit: bool, start_marker: bool, end_marker: bool) -> bool:
    """Only retry when perf failed to start/measure before the benchmark timed region began."""
    if proc_status != 'completed' or rc == 0:
        return False
    if parsed or perf_vals or alarm_hit or start_marker or end_marker:
        return False
    app_error_markers = (
        'bad arguments',
        'Unknown option',
        'Unknown mode',
        'unknown lock',
        'missing value for',
        'sigaction SIGALRM',
        'pthread_sigmask',
    )
    if any(m in err for m in app_error_markers):
        return False
    return True


def classify_outcome(mode: str, rc: int, proc_status: str, out: str, err: str,
                     perf_used: bool, perf_vals: dict) -> tuple[dict, str, str, str]:
    """Pure classification helper (also exercised by static unit tests)."""
    parsed = parse_result(out)
    alarm_hit = 'PARALLEL_TIMEOUT: SIGALRM' in err
    start_marker = 'TIMED_REGION_START:' in err
    end_marker = 'TIMED_REGION_END:' in err
    source = (
        'perf'
        if perf_used and 'task_clock_ms' in perf_vals and 'csw' in perf_vals
        else ('perf_partial_getrusage_fallback' if perf_vals else 'getrusage_fallback')
    )
    if proc_status == 'timeout':
        status, timeout_source = 'timeout', 'external_watchdog'
    elif alarm_hit and start_marker and not end_marker and not parsed:
        status, timeout_source = 'timeout', 'internal_alarm'
    elif alarm_hit:
        status, timeout_source = 'error', 'inconsistent_alarm_output'
    elif mode in ('bench', 'peterson', 'fair', 'handoff', 'false_sharing') and parsed.get('time_s', 0) > 60:
        status, timeout_source = 'timeout', 'completed_over_limit'
    elif rc == 0 and parsed:
        status, timeout_source = 'ok', ''
    elif parsed:
        if parsed.get('lock') == 'nolock':
            status, timeout_source = ('ok' if rc == 0 else f'error_exit_{rc}'), ''
        elif parsed.get('ok') == 0:
            status, timeout_source = 'incorrect', ''
        else:
            status, timeout_source = f'error_exit_{rc}', ''
    else:
        status, timeout_source = f'error_exit_{rc}', 'no_completed_result'
    return parsed, status, timeout_source, source


def process_call(args, timeout):
    """Kill entire process group on timeout; prevents orphaned perf child/spinlocks."""
    started = time.monotonic()
    env = os.environ.copy()
    env['LC_ALL'] = 'C'
    p = subprocess.Popen(
        args,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors='replace',
        start_new_session=True,
        env=env,
    )
    try:
        stdout, stderr = p.communicate(timeout=timeout)
        return stdout, stderr, p.returncode, 'completed', time.monotonic() - started
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        stdout, stderr = p.communicate()
        return stdout, stderr, -9, 'timeout', time.monotonic() - started


def find_perf_binary():
    """Find a real perf binary, bypassing WSL's nonfunctional /usr/bin/perf shim."""
    candidates = []
    explicit = os.environ.get('HW1_PERF_BIN')
    if explicit:
        candidates.append(explicit)
    in_path = shutil.which('perf')
    if in_path:
        candidates.append(in_path)
    candidates.extend(str(p) for p in sorted(Path('/usr/lib').glob('linux-tools-*/perf'), reverse=True))
    candidates.extend(str(p) for p in sorted(Path('/usr/lib/linux-tools').glob('*/perf'), reverse=True))
    for candidate in dict.fromkeys(candidates):
        try:
            p = subprocess.run([candidate, '--version'], capture_output=True, text=True, timeout=6)
            if p.returncode == 0 and 'perf version' in (p.stdout + p.stderr).lower():
                return candidate
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None


def perf_probe(perf_binary=None):
    events = ('task-clock', 'context-switches', 'cycles', 'instructions', 'cache-misses')
    text = []
    allowed = []
    if not perf_binary:
        return [], 'No runnable perf executable found (the Ubuntu WSL launcher may not be sufficient).\n'
    text.append(f'RUNNABLE PERF EXECUTABLE: {perf_binary}\n')
    for ev in events:
        try:
            test_program = (
                [sys.executable, '-c', 'import time; [time.sleep(0.01) for _ in range(25)]']
                if ev == 'context-switches'
                else ['true']
            )
            p = subprocess.run(
                [perf_binary, 'stat', '-x,', '-e', ev, '--'] + test_program,
                capture_output=True,
                text=True,
                timeout=12,
            )
            measured = parse_perf(p.stderr)
            key = {
                'context-switches': 'csw',
                'task-clock': 'task_clock_ms',
                'cycles': 'cycles',
                'instructions': 'instructions',
                'cache-misses': 'cache_misses',
            }[ev]
            works = (
                p.returncode == 0
                and key in measured
                and (ev != 'context-switches' or measured[key] > 0)
            )
            reason = (
                'available'
                if works
                else (
                    'unavailable for reliable kernel scheduling counts; use getrusage fallback'
                    if ev == 'context-switches'
                    else 'unavailable'
                )
            )
            text.append(f'{ev}: {reason}; exit={p.returncode}\n{p.stderr}\n')
            if works:
                allowed.append(ev)
        except Exception as exc:
            text.append(f'{ev}: unavailable ({exc})\n')
    return allowed, '\n'.join(text)


def affinity_and_quota():
    cpus = sorted(os.sched_getaffinity(0))
    if not cpus:
        raise RuntimeError('No accessible CPU ids')
    quota = None
    try:
        a, b = (Path('/sys/fs/cgroup/cpu.max').read_text()).split()
        if a != 'max':
            quota = float(a) / float(b)
    except (OSError, ValueError):
        pass
    h = len(cpus)
    if quota is not None:
        h = min(h, max(1, int(math.floor(quota))))
    if os.getenv('HW1_H'):
        h = int(os.environ['HW1_H'])
    if h < 4 or h > len(cpus):
        raise RuntimeError(f'H={h} invalid: need >=4 and <= {len(cpus)} CPU ids in the taskset affinity mask')
    if 2 * h > 512:
        raise RuntimeError('2H exceeds MAX_THREADS in benchmark.c')
    return cpus[:h], cpus, quota


def physical_placements(cpus):
    """Visible Linux CPU/CORE/SOCKET topology; identity should be verified on bare metal."""
    raw = cmdout(['lscpu', '-e=CPU,CORE,SOCKET,ONLINE'])
    topo = {}
    for line in raw.splitlines():
        if line.startswith('#'):
            continue
        parts = line.split()
        if len(parts) < 3:
            continue
        try:
            cpu, core, sock = map(int, parts[:3])
            if cpu in cpus:
                topo[cpu] = (core, sock)
        except ValueError:
            continue
    pairs = {}
    for ii, a in enumerate(cpus):
        for b in cpus[ii + 1:]:
            if a not in topo or b not in topo:
                continue
            co_a, so_a = topo[a]
            co_b, so_b = topo[b]
            place = (
                'smt_siblings'
                if so_a == so_b and co_a == co_b
                else 'same_socket'
                if so_a == so_b and co_a != co_b
                else 'different_socket'
                if so_a != so_b
                else None
            )
            if place and place not in pairs:
                pairs[place] = (a, b)
    return [(name, *pair) for name, pair in pairs.items()] + [('unpinned', -1, -1)]


def build_trial_plan(h: int, cpus: list[int]) -> dict:
    """Build the deterministic 282-trial ordinary measurement matrix for dry-run and audit."""
    placements = physical_placements(cpus)
    main_ns = sorted({1, 2, 4, 8, h, 2 * h})
    trials = []

    for F in (0.5, 0.1):
        for rep in (1, 2, 3):
            trials.append({'group': 'serial', 'tag': f'serial_F{F}_r{rep}', 'mode': 'bench', 'F': F, 'N': 1, 'lock': 'serial', 'run': rep})
    for F in (0.5, 0.1):
        for N in sorted({2, 4, h}):
            for C in ((64, 16) if F == 0.5 else (64,)):
                for rep in (1, 2, 3):
                    trials.append({'group': 'race', 'tag': f'race_F{F}_C{C}_N{N}_r{rep}', 'mode': 'bench', 'F': F, 'C': C, 'N': N, 'lock': 'nolock', 'run': rep})
    for variant in ('plain', 'volatile', 'seq_cst'):
        for rep in range(1, 11):
            trials.append({'group': 'peterson', 'tag': f'peterson_{variant}_r{rep}', 'mode': 'peterson', 'variant': variant, 'N': 2, 'run': rep})
    for F in (0.5, 0.1):
        for lock in ('tas', 'ttas', 'backoff', 'ticket', 'mutex'):
            for N in main_ns:
                for rep in (1, 2, 3):
                    trials.append({'group': 'main', 'tag': f'main_F{F}_{lock}_N{N}_r{rep}', 'mode': 'bench', 'F': F, 'lock': lock, 'N': N, 'run': rep})
    for lock in ('tas', 'ttas', 'backoff', 'ticket', 'mutex'):
        for N in sorted({h, 2 * h}):
            for rep in (1, 2, 3):
                trials.append({'group': 'fairness', 'tag': f'fair_{lock}_N{N}_r{rep}', 'mode': 'fair', 'lock': lock, 'N': N, 'C': 64, 'W': 0, 'seconds': 1, 'run': rep})
    for pause in ('on', 'off'):
        for N in (h, 2 * h):
            for rep in (1, 2, 3):
                trials.append({'group': 'pause', 'tag': f'pause_{pause}_N{N}_r{rep}', 'mode': 'bench', 'pause': pause, 'lock': 'ttas', 'F': 0.1, 'N': N, 'run': rep})
    for placement, cpu0, cpu1 in placements:
        for rep in (1, 2, 3):
            trials.append({'group': 'handoff', 'tag': f'handoff_{placement}_r{rep}', 'mode': 'handoff', 'lock': 'ticket', 'placement': placement, 'cpu0': cpu0, 'cpu1': cpu1, 'N': 2, 'C': 0, 'W': 0, 'seconds': 1, 'run': rep})
    for N in sorted({2, 4, h}):
        for placement in ('packed', 'padded'):
            for rep in (1, 2, 3):
                trials.append({'group': 'false_sharing', 'tag': f'false_{placement}_N{N}_r{rep}', 'mode': 'false_sharing', 'placement': placement, 'N': N, 'run': rep})

    counts = {}
    for t in trials:
        counts[t['group']] = counts.get(t['group'], 0) + 1
    return {
        'H': h,
        'cpus': cpus,
        'placements': [{'placement': p, 'cpu0': c0, 'cpu1': c1} for p, c0, c1 in placements],
        'main_thread_counts': main_ns,
        'ordinary_trial_counts': counts,
        'total_ordinary_trials': len(trials),
        'calibration_and_pilot_note': 'Additional W=1 starters, candidate W sweeps (3 repeats each), and serial >= 2 s pilot runs are logged in calibration.csv, metadata.json, commands.jsonl, and data/perf/.',
        'trials': trials,
    }


class Suite:
    def __init__(self, mode, out_dir=None, corrected=False, stage='intermediate', resume=False):
        self.mode = mode
        self.corrected = corrected or (stage == 'final')
        self.stage = stage if self.corrected else 'original'
        if out_dir is not None:
            raw_base = Path(out_dir)
        elif self.corrected:
            stamp = dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
            prefix_tag = 'final' if self.stage == 'final' else 'corrected'
            raw_base = ROOT / 'corrected_sweep_results' / f'{prefix_tag}_{mode.lower()}_{stamp}'
        else:
            stamp = dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
            raw_base = ROOT / 'original_protocol_runs' / f'orig_{mode.lower()}_{stamp}'

        base = validate_output_dir(raw_base, resume=resume)
        self.base_dir = base
        self.data_dir = base / 'data'
        self.perf_dir = self.data_dir / 'perf'
        self.hw_dir = base / 'hardware'
        self.fig_dir = base / 'figures'
        self.analysis_dir = base / 'analysis'
        for folder in (self.data_dir, self.perf_dir, self.hw_dir, self.fig_dir, self.analysis_dir):
            folder.mkdir(parents=True, exist_ok=True)
        self.commands_log = self.data_dir / 'commands.jsonl'

        if self.corrected:
            import build_corrected
            build_dir = base / 'build'
            self.provenance = build_corrected.compile_corrected(build_dir, emit_asm=True, stage=self.stage)
            stem = 'benchmark_final' if self.stage == 'final' else 'benchmark_corrected'
            self.bin_pause = build_dir / stem
            self.bin_nopause = build_dir / f'{stem}_nopause'
            asm_src = build_dir / f'{stem}.s'
            if asm_src.exists():
                shutil.copy2(asm_src, self.analysis_dir / f'{stem}.s')
        else:
            self.provenance = None
            self.bin_pause = BIN
            self.bin_nopause = BIN_NOPAUSE

        self.selected, self.accessible, self.quota = affinity_and_quota()
        self.H = len(self.selected)
        self.mask = ','.join(str(x) for x in self.selected)
        self.prefix = ['taskset', '-c', self.mask] if shutil.which('taskset') else []
        self.perf_bin = find_perf_binary()
        self.events, self.perf_report = perf_probe(self.perf_bin)
        self.counter_source = (
            'perf'
            if 'task-clock' in self.events and 'context-switches' in self.events
            else 'perf_plus_getrusage_context_switches'
            if self.events
            else 'getrusage_fallback'
        )
        (self.hw_dir / 'perf_probe.txt').write_text(self.perf_report, encoding='utf-8')
        desc = {
            'lscpu.txt': ['lscpu'],
            'lscpu-e.txt': ['lscpu', '-e'],
            'lscpu-extended.txt': ['lscpu', '-e=CPU,CORE,SOCKET,NODE,MAXMHZ,ONLINE'],
            'nproc.txt': ['nproc'],
            'governor.txt': ['bash', '-lc', 'cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>&1 || true'],
            'cpuinfo.txt': ['bash', '-lc', 'cat /proc/cpuinfo'],
            'cache_linesize.txt': ['bash', '-lc', 'getconf LEVEL1_DCACHE_LINESIZE'],
            'taskset-mask.txt': ['taskset', '-pc', str(os.getpid())],
            'uname.txt': ['uname', '-a'],
        }
        for filename, command in desc.items():
            (self.hw_dir / filename).write_text(cmdout(command) + '\n', encoding='utf-8')

        pred = ROOT / 'PREDICTIONS.md'
        if self.mode == 'FULL':
            if not pred.exists() or len(pred.read_text(encoding='utf-8').strip()) < 250 or '[Your prediction' in pred.read_text(encoding='utf-8') or '[fill in]' in pred.read_text(encoding='utf-8'):
                raise RuntimeError('Write PREDICTIONS.md first (at least one paragraph per lock), BEFORE Task 4. Never edit it after starting FULL.')
        self.pred_hash = hashlib.sha256(pred.read_bytes()).hexdigest() if pred.exists() else None
        hash_paths = [ROOT / 'src/benchmark.c', ROOT / 'src/run_experiments.py', ROOT / 'Makefile']
        if self.corrected:
            hash_paths.append(ROOT / 'src/compliance_measurement.patch')
            if self.stage == 'final':
                hash_paths.append(ROOT / 'src/final_sweep_clean.patch')
        self.source_hashes = {
            str(p.relative_to(ROOT)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in hash_paths
        }

        self.metadata_path = self.data_dir / 'metadata.json'
        if self.metadata_path.exists():
            self.metadata = json.loads(self.metadata_path.read_text())
            if (
                self.metadata.get('mode') != mode
                or self.metadata.get('used_cpu_numbers') != self.selected
                or self.metadata.get('predictions_sha256') != self.pred_hash
                or self.metadata.get('source_sha256') != self.source_hashes
            ):
                raise RuntimeError('Existing output belongs to a DIFFERENT run/mask/predictions/source. Start a fresh session directory.')
        else:
            self.metadata = dict(
                started_local=dt.datetime.now().astimezone().isoformat(),
                mode=mode,
                corrected_protocol=self.corrected,
                build_stage=self.stage,
                final_clean_protocol=(self.stage == 'final'),
                fairness_clean_verified=(self.stage == 'final'),
                ownership_transition_tracking=(self.stage != 'final'),
                build_provenance=({k: v for k, v in self.provenance.items() if k != 'compile_logs'} if self.provenance else None),
                H=self.H,
                used_cpu_numbers=self.selected,
                accessible_cpu_numbers=self.accessible,
                cgroup_quota_cpus=self.quota,
                cpu_mask=self.mask,
                predictions_sha256=self.pred_hash,
                source_sha256=self.source_hashes,
                git_provenance=git_info(),
                perf_events=self.events,
                perf_executable=self.perf_bin,
                counter_source=self.counter_source,
                platform='Linux',
                timeout_parallel_region_s=60,
                external_watchdog_s=75 if self.corrected else 60,
                calibration_candidates=[],
                pilot_runs=[],
                run_notice='FULL follows assignment settings; QUICK is testing only, not for report submission',
            )
            self.metadata_path.write_text(json.dumps(self.metadata, indent=2) + '\n', encoding='utf-8')

        self.rows = {}
        for name in FIELDS:
            fpath = self.data_dir / (name + '.csv')
            if fpath.exists():
                with open(fpath, newline='', encoding='utf-8') as fh:
                    self.rows[name] = list(csv.DictReader(fh))
            else:
                self.rows[name] = []
        self.repeat = 3
        self.cal_count = 350_000 if mode == 'FULL' else 80_000
        self.target_serial = 3.0 if mode == 'FULL' else 0.10
        self.ref_grace = 15

    def append_command(self, rec: dict):
        with self.commands_log.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(rec) + '\n')

    def save(self, name):
        path = self.data_dir / (name + '.csv')
        tmp = path.with_suffix('.tmp')
        with tmp.open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS[name], extrasaction='ignore')
            writer.writeheader()
            writer.writerows(self.rows[name])
        tmp.replace(path)

    def has(self, name, **selectors):
        for row in self.rows[name]:
            if all(str(row.get(k)) == str(v) for k, v in selectors.items()):
                return row
        return None

    def add(self, name, row):
        self.rows[name].append(row)
        self.save(name)

    def run(self, mode, tag, opts, timeout=60, use_perf=True, binary=None):
        binary = binary or self.bin_pause
        cmd = self.prefix + [str(binary), '--mode', mode] + list(map(str, opts))
        perf_used = use_perf and bool(self.perf_bin) and len(self.events) > 0
        full_cmd = ([self.perf_bin, 'stat', '-x,', '-e', ','.join(self.events), '--'] + cmd) if perf_used else cmd
        started_iso = dt.datetime.now().astimezone().isoformat()
        out, err, rc, proc_status, wall = process_call(full_cmd, timeout)
        parsed = parse_result(out)
        perf_values = parse_perf(err) if perf_used else {}
        alarm_hit = 'PARALLEL_TIMEOUT: SIGALRM' in err
        start_marker = 'TIMED_REGION_START:' in err
        end_marker = 'TIMED_REGION_END:' in err

        if perf_used and is_confirmed_perf_launch_failure(
            rc, out, err, proc_status, parsed, perf_values, alarm_hit, start_marker, end_marker
        ):
            initial_cmd = full_cmd
            initial_rc = rc
            initial_out = out
            initial_err = err
            self.append_command({
                'timestamp': started_iso,
                'tag': tag,
                'mode': mode,
                'attempt': 'perf_launch_failed_retrying_without_perf',
                'command': list(map(str, initial_cmd)),
                'returncode': initial_rc,
            })
            started_iso = dt.datetime.now().astimezone().isoformat()
            out, err, rc, proc_status, wall = process_call(cmd, timeout)
            parsed = parse_result(out)
            perf_values = {}
            alarm_hit = 'PARALLEL_TIMEOUT: SIGALRM' in err
            start_marker = 'TIMED_REGION_START:' in err
            end_marker = 'TIMED_REGION_END:' in err
            err = (
                f'PERF ATTEMPT FAILED AND WAS RETRIED WITHOUT PERF:\n'
                f'INITIAL_COMMAND: {shlex.join(map(str, initial_cmd))}\n'
                f'INITIAL_RETURN_CODE: {initial_rc}\n'
                f'INITIAL_STDOUT:\n{initial_out}\nINITIAL_STDERR:\n{initial_err}\n'
                f'RETRY STDERR:\n{err}'
            )
            full_cmd = cmd
            perf_used = False

        parsed, status, timeout_source, source = classify_outcome(
            mode, rc, proc_status, out, err, perf_used, perf_values
        )
        result = {**parsed, **perf_values}
        result.update(
            region_csw=parsed.get('csw'),
            region_nvcsw=parsed.get('nvcsw'),
            region_nivcsw=parsed.get('nivcsw'),
            region_task_clock_ms=parsed.get('task_clock_ms'),
            perf_csw=perf_values.get('csw'),
            perf_task_clock_ms=perf_values.get('task_clock_ms'),
        )
        result.update(
            status=status,
            timeout_source=timeout_source,
            counter_source=source,
            perf_events=','.join(self.events) if perf_used and perf_values else '',
            return_code=rc,
        )
        self.append_command({
            'timestamp': started_iso,
            'tag': tag,
            'mode': mode,
            'attempt': 'recorded',
            'command': list(map(str, full_cmd)),
            'returncode': rc,
            'status': status,
            'timeout_source': timeout_source,
            'process_wall_s': round(wall, 6),
        })
        log = (
            f'TIMESTAMP: {started_iso}\n'
            f'COMMAND: {shlex.join(map(str, full_cmd))}\n'
            f'STATUS: {status}\n'
            f'TIMEOUT_SOURCE: {timeout_source}\n'
            f'RETURN_CODE: {rc}\n'
            f'PROCESS_WALL_S: {wall:.6f}\n'
            f'COUNTER_SOURCE: {source}\n'
            f'PERF_EVENTS: {result["perf_events"]}\n'
            'NOTE: perf stat covers whole process including setup/verification, not only its timed parallel region.\n'
            'NOTE: user-only context-switches:u is not a valid kernel scheduling count; use timed-region getrusage fallback if detected.\n'
            f'STDOUT:\n{out}\nSTDERR / PERF:\n{err}\n'
        )
        (self.perf_dir / (tag + '.txt')).write_text(log, encoding='utf-8')
        return result

    def run_once(self, name, selectors, mode, tag, opts, timeout=60, use_perf=True, binary=None, extra=None):
        prev = self.has(name, **selectors)
        if prev is not None:
            return prev
        rec = self.run(mode, tag, opts, timeout=timeout, use_perf=use_perf, binary=binary)
        record = {**rec, **selectors, **(extra or {})}
        self.add(name, record)
        return record

    def calibrate(self):
        settings_file = self.data_dir / 'settings.json'
        settings = json.loads(settings_file.read_text()) if settings_file.exists() else {}
        perf_on = self.corrected
        tmo = 75 if self.corrected else 60
        for F in (0.5, 0.1):
            if str(F) in settings:
                continue
            self.rows['calibration'] = [x for x in self.rows['calibration'] if str(x.get('F_target')) != str(F)]
            self.save('calibration')
            starter = self.run('calibrate', f'calib_F{F}_starter', ['--W', 1, '--C', 64, '--count', self.cal_count], timeout=tmo, use_perf=perf_on)
            if starter['status'] != 'ok':
                raise RuntimeError(f'Cannot calibrate; inspect {self.perf_dir}/calib... log')
            a = starter['private_s']
            b = starter['shared_s']
            rough = max(1, int(round(b * (1 - F) / (F * max(a, 1e-12)))))
            candidate = {1, 2, 3, rough}
            candidate.update(max(1, int(round(rough * scale))) for scale in (0.5, 0.67, 0.8, 1.0, 1.2, 1.5, 2.0))
            candidate.update(range(max(1, rough - 3), rough + 4))
            samples = []
            for W in sorted(x for x in candidate if 1 <= x <= 512):
                trials = []
                for rep in range(1, 4):
                    r = self.run('calibrate', f'calib_F{F}_W{W}_r{rep}', ['--W', W, '--C', 64, '--count', self.cal_count], timeout=tmo, use_perf=perf_on)
                    if r['status'] == 'ok' and r.get('F_measured') is not None:
                        trials.append(r)
                if trials:
                    sample_rec = {
                        'F_target': F,
                        'W': W,
                        'private_s': median(float(x['private_s']) for x in trials),
                        'shared_s': median(float(x['shared_s']) for x in trials),
                        'F_measured': median(float(x['F_measured']) for x in trials),
                        'n': len(trials),
                        'last': trials[-1],
                    }
                    samples.append(sample_rec)
                    self.metadata.setdefault('calibration_candidates', []).append({
                        k: sample_rec[k] for k in ('F_target', 'W', 'private_s', 'shared_s', 'F_measured', 'n')
                    })
            if not samples:
                raise RuntimeError('No valid calibration measurements')
            chosen = min(samples, key=lambda x: abs(x['F_measured'] - F))
            last_r = chosen['last']
            self.add(
                'calibration',
                dict(
                    F_target=F,
                    W=chosen['W'],
                    C=64,
                    private_s=chosen['private_s'],
                    shared_s=chosen['shared_s'],
                    F_measured=chosen['F_measured'],
                    count=self.cal_count,
                    repeats=chosen['n'],
                    csw=last_r.get('csw'),
                    nvcsw=last_r.get('nvcsw'),
                    nivcsw=last_r.get('nivcsw'),
                    task_clock_ms=last_r.get('task_clock_ms'),
                    region_csw=last_r.get('region_csw'),
                    region_nvcsw=last_r.get('region_nvcsw'),
                    region_nivcsw=last_r.get('region_nivcsw'),
                    region_task_clock_ms=last_r.get('region_task_clock_ms'),
                    perf_csw=last_r.get('perf_csw'),
                    perf_task_clock_ms=last_r.get('perf_task_clock_ms'),
                    cycles=last_r.get('cycles'),
                    instructions=last_r.get('instructions'),
                    cache_misses=last_r.get('cache_misses'),
                    ipc=last_r.get('ipc'),
                    counter_source=last_r.get('counter_source'),
                    perf_events=last_r.get('perf_events'),
                ),
            )
            measured = chosen['F_measured']
            print(f'F target {F}, W={chosen["W"]}, measured F={measured:.4f}', flush=True)
            if self.mode == 'FULL' and abs(measured - F) > 0.05:
                raise RuntimeError(
                    f'Calibration F={F}: best measured {measured:.4f} is outside tolerance ±0.05. '
                    'Do NOT claim compliance. Re-test on a quiet machine.'
                )
            pilot_iters = 150_000
            pilot = self.run('bench', f'pilot_serial_F{F}', ['--lock', 'serial', '--threads', 1, '--W', chosen['W'], '--C', 64, '--iters', pilot_iters], timeout=tmo, use_perf=perf_on)
            self.metadata.setdefault('pilot_runs', []).append({'F': F, 'tag': f'pilot_serial_F{F}', 'W': chosen['W'], 'iters': pilot_iters, 'time_s': pilot.get('time_s'), 'status': pilot.get('status')})
            if pilot['status'] != 'ok':
                raise RuntimeError('Pilot serial benchmark failed')
            n = max(10000, int(math.ceil(self.target_serial / max(1e-9, pilot['time_s']) * pilot_iters * 1.12)))
            for attempt in range(5):
                r = self.run('bench', f'pilot_serial_adjust_F{F}_r{attempt}', ['--lock', 'serial', '--threads', 1, '--W', chosen['W'], '--C', 64, '--iters', n], timeout=tmo, use_perf=perf_on)
                self.metadata.setdefault('pilot_runs', []).append({'F': F, 'tag': f'pilot_serial_adjust_F{F}_r{attempt}', 'W': chosen['W'], 'iters': n, 'time_s': r.get('time_s'), 'status': r.get('status')})
                if r['status'] != 'ok':
                    raise RuntimeError('Pilot serial calibration failed')
                if r['time_s'] >= self.target_serial:
                    break
                n = int(math.ceil(n * 1.25 * self.target_serial / max(r['time_s'], 1e-7)))
            settings[str(F)] = {'W': chosen['W'], 'C': 64, 'iters': n, 'calibrated_F': measured, 'pilot_serial_s': r['time_s']}
            print('Serial settings:', F, settings[str(F)], flush=True)
            settings_file.write_text(json.dumps(settings, indent=2) + '\n', encoding='utf-8')
            self.metadata_path.write_text(json.dumps(self.metadata, indent=2) + '\n', encoding='utf-8')
        return settings

    def baseline_and_race(self, settings):
        tmo = 60 + self.ref_grace
        for F in (0.5, 0.1):
            s = settings[str(F)]
            for rep in (1, 2, 3):
                r = self.run_once(
                    'serial',
                    dict(F=F, run=rep),
                    'bench',
                    f'serial_F{F}_r{rep}',
                    ['--lock', 'serial', '--threads', 1, '--W', s['W'], '--C', 64, '--iters', s['iters']],
                    timeout=tmo,
                )
                if self.mode == 'FULL' and r.get('status') == 'ok' and float(r.get('time_s') or 0) < 2:
                    print('COMPLIANCE WARNING: serial baseline <2 seconds; must rerun entire F with larger TOTAL_ITERS.', flush=True)
            for N in sorted({2, 4, self.H}):
                for C in ((64, 16) if F == 0.5 else (64,)):
                    for rep in (1, 2, 3):
                        selectors = dict(F=F, C=C, N=N, run=rep)
                        if self.has('race', **selectors):
                            continue
                        r = self.run(
                            'bench',
                            f'race_F{F}_C{C}_N{N}_r{rep}',
                            ['--lock', 'nolock', '--threads', N, '--W', s['W'], '--C', C, '--iters', s['iters']],
                            timeout=tmo,
                            use_perf=self.corrected,
                        )
                        et = r.get('expected_total')
                        at = r.get('total')
                        eh = r.get('expected_hist')
                        ah = r.get('hist_sum')
                        self.add(
                            'race',
                            {
                                **r,
                                **selectors,
                                'time_s': r.get('time_s'),
                                'expected_total': et,
                                'actual_total': at,
                                'expected_hist': eh,
                                'actual_hist': ah,
                                'total_pct_error': 100 * (et - at) / et if et and at is not None else None,
                                'hist_pct_error': 100 * (eh - ah) / eh if eh and ah is not None else None,
                                'ok': r.get('ok', 0),
                                'status': r['status'],
                            },
                        )

    def peterson(self):
        it = 1_000_000 if self.mode == 'FULL' else 50_000
        timeout_s = 75 if self.corrected else (10 if self.mode == 'FULL' else 3)
        for variant in ('plain', 'volatile', 'seq_cst'):
            for rep in range(1, 11):
                self.run_once(
                    'peterson',
                    dict(variant=variant, run=rep),
                    'peterson',
                    f'peterson_{variant}_r{rep}',
                    ['--variant', variant, '--iters', it],
                    timeout=timeout_s,
                    use_perf=self.corrected,
                    extra={'iterations': it, 'expected': 2 * it},
                )
            print('Peterson', variant, 'complete', flush=True)

    def main_sweep(self, settings):
        counts = sorted({1, 2, 4, 8, self.H, 2 * self.H})
        for F in (0.5, 0.1):
            s = settings[str(F)]
            for lock in ('tas', 'ttas', 'backoff', 'ticket', 'mutex'):
                for N in counts:
                    for rep in (1, 2, 3):
                        self.run_once(
                            'main',
                            dict(lock=lock, N=N, F=F, run=rep),
                            'bench',
                            f'main_F{F}_{lock}_N{N}_r{rep}',
                            ['--lock', lock, '--threads', N, '--W', s['W'], '--C', 64, '--iters', s['iters']],
                            timeout=60 + self.ref_grace,
                        )
                print('Main complete:', F, lock, flush=True)

    def fairness_pause(self, settings):
        for lock in ('tas', 'ttas', 'backoff', 'ticket', 'mutex'):
            for N in sorted({self.H, 2 * self.H}):
                for rep in (1, 2, 3):
                    selectors = dict(lock=lock, N=N, run=rep)
                    if self.has('fairness', **selectors):
                        continue
                    r = self.run(
                        'fair',
                        f'fair_{lock}_N{N}_r{rep}',
                        ['--lock', lock, '--threads', N, '--C', 64, '--seconds', 1],
                        timeout=75 if self.corrected else 18,
                    )
                    if self.stage == 'final':
                        r['transitions'] = ''
                    self.add('fairness', {**r, **selectors})
        s = settings['0.1']
        for pause, binary in [('on', self.bin_pause), ('off', self.bin_nopause)]:
            for N in (self.H, 2 * self.H):
                for rep in (1, 2, 3):
                    self.run_once(
                        'pause',
                        dict(pause=pause, N=N, F=0.1, run=rep),
                        'bench',
                        f'pause_{pause}_N{N}_r{rep}',
                        ['--lock', 'ttas', '--threads', N, '--W', s['W'], '--C', 64, '--iters', s['iters']],
                        timeout=60 + self.ref_grace,
                        binary=binary,
                    )

    def cache(self):
        placements = physical_placements(self.selected)
        available = {p[0] for p in placements}
        self.metadata['placement_available'] = sorted(available)
        self.metadata['placement_unavailable'] = [p for p in ('smt_siblings', 'same_socket', 'different_socket') if p not in available]
        self.metadata_path.write_text(json.dumps(self.metadata, indent=2) + '\n', encoding='utf-8')
        for placement, cpu0, cpu1 in placements:
            for rep in (1, 2, 3):
                selectors = dict(placement=placement, run=rep)
                if self.has('handoff', **selectors):
                    continue
                r = self.run(
                    'handoff',
                    f'handoff_{placement}_r{rep}',
                    ['--lock', 'ticket', '--threads', 2, '--C', 0, '--seconds', 1, '--cpu0', cpu0, '--cpu1', cpu1],
                    timeout=75 if self.corrected else 18,
                )
                total = r.get('total')
                transitions = r.get('transitions')
                ns_per_acq = (1e9 * r['time_s'] / total) if (total and 'time_s' in r) else ''
                ns_per_trans = (1e9 * r['time_s'] / transitions) if (self.stage != 'final' and transitions and 'time_s' in r) else ''
                self.add(
                    'handoff',
                    {
                        **r,
                        **selectors,
                        'lock': 'ticket',
                        'cpu0': cpu0,
                        'cpu1': cpu1,
                        'transitions': '' if self.stage == 'final' else (transitions if transitions is not None else ''),
                        'ns_per_acquisition': ns_per_acq,
                        'ns_per_transition': ns_per_trans,
                    },
                )
        for N in sorted({2, 4, self.H}):
            for padded, name in ((0, 'packed'), (1, 'padded')):
                for rep in (1, 2, 3):
                    self.run_once(
                        'false_sharing',
                        dict(placement=name, N=N, run=rep),
                        'false_sharing',
                        f'false_{name}_N{N}_r{rep}',
                        ['--threads', N, '--padded', padded, '--iters', 80_000_000 if self.mode == 'FULL' else 2_000_000],
                        timeout=75 if self.corrected else 60,
                    )

    def finalize(self):
        self.metadata['finished_local'] = dt.datetime.now().astimezone().isoformat()
        self.metadata_path.write_text(json.dumps(self.metadata, indent=2) + '\n', encoding='utf-8')
        print(f'\nData collection complete in {self.base_dir}.', flush=True)
        print(
            f'Next:\n'
            f'  python3 src/validate.py --data {self.data_dir}\n'
            f'  python3 src/plot_results.py --data {self.data_dir} --out {self.fig_dir} --table-out {self.data_dir}\n'
            f'  python3 src/collect_results.py --session {self.base_dir}',
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--full', action='store_true')
    group.add_argument('--quick', action='store_true')
    parser.add_argument('--final', action='store_true', help='Use finalized two-stage clean build (benchmark_final), perf across all modes, 60s SIGALRM, and unique dir under corrected_sweep_results/.')
    parser.add_argument('--corrected', action='store_true', help='Use patched corrected protocol (defaults to intermediate build unless --stage final or --final).')
    parser.add_argument('--stage', choices=('intermediate', 'final'), default=None, help='Select corrected build stage explicitly.')
    parser.add_argument('--out-dir', type=Path, default=None, help='Explicit safe output directory (protected snapshot/root paths are rejected).')
    parser.add_argument('--resume', action='store_true', help='Resume an interrupted run inside an existing safe --out-dir.')
    parser.add_argument('--dry-run', '--plan', action='store_true', dest='dry_run', help='Print the exact 282-trial measurement matrix without running benchmarks.')
    args = parser.parse_args()

    stage = 'final' if args.final else (args.stage or 'intermediate')
    corrected = bool(args.corrected or args.final or args.stage is not None)
    selected, accessible, quota = affinity_and_quota()
    h = len(selected)

    if args.dry_run:
        plan = build_trial_plan(h, selected)
        plan['mode'] = 'FULL' if args.full else 'QUICK'
        plan['build_stage'] = stage if corrected else 'original'
        plan['accessible_cpus'] = accessible
        plan['quota'] = quota
        plan['sample_first_10_trials'] = plan['trials'][:10]
        del plan['trials']
        print(json.dumps(plan, indent=2))
        return

    suite = Suite('FULL' if args.full else 'QUICK', out_dir=args.out_dir, corrected=corrected, stage=stage, resume=args.resume)
    print(f'Mode={suite.mode}, stage={suite.stage}, out={suite.base_dir}, H={suite.H}, CPUs={suite.selected}, perf events={suite.events}', flush=True)
    settings = suite.calibrate()
    suite.baseline_and_race(settings)
    suite.peterson()
    suite.main_sweep(settings)
    suite.fairness_pause(settings)
    suite.cache()
    suite.finalize()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit('Interrupted. Resume safely with --resume --out-dir <session_dir>.')
