#!/usr/bin/env python3
"""Consolidated targeted measurement-protocol compliance runner (63 trials).

Runs ONLY on Linux/WSL with verified source hashes. Separate from the archived
main_sweep_20261127/ dataset; never modifies original measurements or src/benchmark.c.
"""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import platform
import shlex
import shutil
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
import build_corrected  # noqa: E402
import run_experiments as rx  # noqa: E402

EXPECTED_PRED_SHA256 = 'a453922c39c690c35f6575d8b9af8ea4778fdea1fa1f979d8270da73e3d00991'

CALIBRATION_CASES = [
    {'F_target': '0.5', 'W': 1, 'C': 64, 'count': 350000, 'repetitions': 3},
    {'F_target': '0.1', 'W': 9, 'C': 64, 'count': 350000, 'repetitions': 3},
]

RACE_CASES = [
    {'F': '0.5', 'W': 1, 'C': 64, 'iters': 22728971},
    {'F': '0.5', 'W': 1, 'C': 16, 'iters': 22728971},
    {'F': '0.1', 'W': 9, 'C': 64, 'iters': 4986545},
]
RACE_NS = [2, 4, 8]
RACE_REPS = 3

PETERSON_VARIANTS = ['plain', 'volatile', 'seq_cst']
PETERSON_ITERS = 1_000_000
PETERSON_REPS = 10

OPTIONAL_EXTRA_EVENTS = ('branch-misses', 'L1-dcache-load-misses')

ALL_TRIAL_FIELDS = [
    'group', 'tag', 'F', 'W', 'C', 'N', 'variant', 'run', 'iters', 'count',
    'status', 'timeout_source', 'return_code', 'process_wall_s', 'ok',
    'time_s', 'private_s', 'shared_s', 'F_measured',
    'expected_total', 'actual_total', 'expected_hist', 'actual_hist',
    'total_pct_error', 'hist_pct_error',
    'region_csw', 'region_nvcsw', 'region_nivcsw', 'region_task_clock_ms',
    'perf_used', 'perf_events', 'perf_task_clock_ms', 'perf_csw',
    'cycles', 'instructions', 'cache_misses', 'ipc', 'extra_perf_json',
    'counter_source', 'region_start_marker', 'region_end_marker', 'alarm_marker',
    'log',
]


def build_plan() -> list[dict]:
    """Return the exact deterministic 63-trial configuration list."""
    plan: list[dict] = []
    # 1. Calibration: 6 trials
    for cfg in CALIBRATION_CASES:
        for rep in range(1, cfg['repetitions'] + 1):
            plan.append({
                'group': 'calibration',
                'tag': f"calib_F{cfg['F_target']}_W{cfg['W']}_r{rep}",
                'mode': 'calibrate',
                'opts': ['--W', cfg['W'], '--C', cfg['C'], '--count', cfg['count']],
                'F': cfg['F_target'],
                'W': cfg['W'],
                'C': cfg['C'],
                'N': 1,
                'variant': '',
                'run': rep,
                'iters': '',
                'count': cfg['count'],
            })
    # 2. No-lock race: 27 trials
    for cfg in RACE_CASES:
        for n_threads in RACE_NS:
            for rep in range(1, RACE_REPS + 1):
                plan.append({
                    'group': 'race',
                    'tag': f"race_F{cfg['F']}_C{cfg['C']}_N{n_threads}_r{rep}",
                    'mode': 'bench',
                    'opts': [
                        '--lock', 'nolock',
                        '--threads', n_threads,
                        '--W', cfg['W'],
                        '--C', cfg['C'],
                        '--iters', cfg['iters'],
                    ],
                    'F': cfg['F'],
                    'W': cfg['W'],
                    'C': cfg['C'],
                    'N': n_threads,
                    'variant': '',
                    'run': rep,
                    'iters': cfg['iters'],
                    'count': '',
                })
    # 3. Peterson: 30 trials
    for variant in PETERSON_VARIANTS:
        for rep in range(1, PETERSON_REPS + 1):
            plan.append({
                'group': 'peterson',
                'tag': f'peterson_{variant}_r{rep}',
                'mode': 'peterson',
                'opts': ['--variant', variant, '--iters', PETERSON_ITERS],
                'F': '',
                'W': '',
                'C': '',
                'N': 2,
                'variant': variant,
                'run': rep,
                'iters': PETERSON_ITERS,
                'count': '',
            })
    assert len(plan) == 63, f'Expected 63 trials, got {len(plan)}'
    return plan


def probe_perf_events(perf_bin: str | None) -> tuple[list[str], dict[str, str], str]:
    """Probe base and optional hardware perf events without treating :u csw=0 as valid."""
    events, report = rx.perf_probe(perf_bin)
    extra_supported: list[str] = []
    if perf_bin:
        report_lines = [report.rstrip(), '\n=== Optional hardware event probes ===']
        for ev in OPTIONAL_EXTRA_EVENTS:
            try:
                p = subprocess.run(
                    [perf_bin, 'stat', '-x,', '-e', ev, '--', 'true'],
                    capture_output=True, text=True, timeout=10,
                )
                ok = False
                for line in p.stderr.splitlines():
                    pieces = line.split(',')
                    if len(pieces) >= 3 and pieces[2].strip().split(':', 1)[0] == ev:
                        try:
                            float(pieces[0].strip().replace(' ', ''))
                            ok = (p.returncode == 0)
                        except ValueError:
                            ok = False
                report_lines.append(f'{ev}: {"available" if ok else "unavailable"}; exit={p.returncode}\n{p.stderr.strip()}')
                if ok:
                    extra_supported.append(ev)
            except Exception as exc:
                report_lines.append(f'{ev}: unavailable ({exc})')
        report = '\n'.join(report_lines) + '\n'
    all_events = list(dict.fromkeys([*events, *extra_supported]))
    return all_events, {'base': ','.join(events), 'optional': ','.join(extra_supported)}, report


def parse_extra_perf(raw_stderr: str) -> dict[str, int | float]:
    """Parse any additional numeric perf events beyond the base 5."""
    extra: dict[str, int | float] = {}
    base = {'context-switches', 'task-clock', 'cycles', 'instructions', 'cache-misses'}
    for line in raw_stderr.splitlines():
        pieces = line.split(',')
        if len(pieces) < 3:
            continue
        val_s, _, label = pieces[0].strip(), pieces[1].strip(), pieces[2].strip()
        ev = label.split(':', 1)[0]
        if ev in base:
            continue
        try:
            num = float(val_s.replace(' ', ''))
            extra[ev] = int(num) if num.is_integer() else num
        except ValueError:
            continue
    return extra


def classify_trial(trial: dict, rc: int, out: str, err: str, proc_status: str, wall: float,
                   perf_used: bool, events_attempted: list[str]) -> dict:
    """Classify one completed, timed-out, or failed trial without ever dropping or fabricating data."""
    parsed = rx.parse_result(out)
    perf_vals = rx.parse_perf(err) if perf_used else {}
    extra_perf = parse_extra_perf(err) if perf_used else {}
    alarm_hit = 'PARALLEL_TIMEOUT: SIGALRM' in err
    start_marker = 'TIMED_REGION_START:' in err
    end_marker = 'TIMED_REGION_END:' in err

    if proc_status == 'timeout':
        status, timeout_source = 'timeout', 'external_watchdog'
    elif alarm_hit and start_marker and not end_marker and not parsed:
        status, timeout_source = 'timeout', 'internal_alarm'
    elif alarm_hit:
        status, timeout_source = 'error', 'inconsistent_alarm_output'
    elif trial['mode'] in ('bench', 'peterson') and parsed.get('time_s', 0) > 60:
        status, timeout_source = 'timeout', 'completed_over_limit'
    elif rc == 0 and parsed:
        status, timeout_source = 'ok', ''
    elif parsed:
        if trial['group'] == 'race' and parsed.get('lock') == 'nolock':
            # benchmark.c returns 0 for L_NONE even when ok=0; nonzero would be a genuine error.
            status, timeout_source = ('ok' if rc == 0 else f'error_exit_{rc}'), ''
        else:
            status, timeout_source = ('incorrect' if parsed.get('ok') == 0 else f'error_exit_{rc}'), ''
    else:
        status, timeout_source = f'error_exit_{rc}', 'no_completed_result'

    if perf_used and 'task_clock_ms' in perf_vals and 'csw' in perf_vals:
        counter_source = 'perf'
    elif perf_vals:
        counter_source = 'perf_partial_getrusage_fallback'
    else:
        counter_source = 'getrusage_fallback'

    et = parsed.get('expected_total')
    at = parsed.get('total')
    eh = parsed.get('expected_hist')
    ah = parsed.get('hist_sum')
    total_pct_error = (100.0 * (et - at) / et) if (et and at is not None) else ''
    hist_pct_error = (100.0 * (eh - ah) / eh) if (eh and ah is not None) else ''

    return {
        'group': trial['group'],
        'tag': trial['tag'],
        'F': trial['F'],
        'W': trial['W'],
        'C': trial['C'],
        'N': trial['N'],
        'variant': trial['variant'],
        'run': trial['run'],
        'iters': trial['iters'],
        'count': trial['count'],
        'status': status,
        'timeout_source': timeout_source,
        'return_code': rc,
        'process_wall_s': f'{wall:.6f}',
        'ok': parsed.get('ok', ''),
        'time_s': parsed.get('time_s', ''),
        'private_s': parsed.get('private_s', ''),
        'shared_s': parsed.get('shared_s', ''),
        'F_measured': parsed.get('F_measured', ''),
        'expected_total': et if et is not None else parsed.get('expected', ''),
        'actual_total': at if at is not None else parsed.get('actual', ''),
        'expected_hist': eh if eh is not None else '',
        'actual_hist': ah if ah is not None else '',
        'total_pct_error': f'{total_pct_error:.6f}' if total_pct_error != '' else '',
        'hist_pct_error': f'{hist_pct_error:.6f}' if hist_pct_error != '' else '',
        'region_csw': parsed.get('csw', ''),
        'region_nvcsw': parsed.get('nvcsw', ''),
        'region_nivcsw': parsed.get('nivcsw', ''),
        'region_task_clock_ms': parsed.get('task_clock_ms', ''),
        'perf_used': int(bool(perf_used and perf_vals)),
        'perf_events': ','.join(events_attempted) if perf_used and perf_vals else '',
        'perf_task_clock_ms': perf_vals.get('task_clock_ms', ''),
        'perf_csw': perf_vals.get('csw', ''),
        'cycles': perf_vals.get('cycles', ''),
        'instructions': perf_vals.get('instructions', ''),
        'cache_misses': perf_vals.get('cache_misses', ''),
        'ipc': perf_vals.get('ipc', ''),
        'extra_perf_json': json.dumps(extra_perf) if extra_perf else '',
        'counter_source': counter_source,
        'region_start_marker': int(start_marker),
        'region_end_marker': int(end_marker),
        'alarm_marker': int(alarm_hit),
    }


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dry-run', '--plan', action='store_true', dest='dry_run',
                    help='Print the exact 63-trial configuration matrix without running binaries.')
    ap.add_argument('--no-perf', action='store_true', help='Run without perf stat.')
    ap.add_argument('--mask', default='0-7', help='taskset CPU mask (default: 0-7).')
    ap.add_argument('--allow-different-machine', action='store_true',
                    help='Allow running on a machine/mask other than i7-4790 CPUs 0-7 (marked in metadata).')
    args = ap.parse_args()

    plan = build_plan()
    if args.dry_run:
        summary = {
            'total_trials': len(plan),
            'calibration': sum(1 for x in plan if x['group'] == 'calibration'),
            'race': sum(1 for x in plan if x['group'] == 'race'),
            'peterson': sum(1 for x in plan if x['group'] == 'peterson'),
            'mask': args.mask,
            'trials': [{'index': idx + 1, 'group': t['group'], 'tag': t['tag'], 'mode': t['mode'], 'opts': t['opts']}
                       for idx, t in enumerate(plan)],
        }
        print(json.dumps(summary, indent=2))
        return 0

    if not sys.platform.startswith('linux'):
        sys.exit('Run from Linux/WSL2.')
    pred_path = ROOT / 'PREDICTIONS.md'
    pred_sha = hashlib.sha256(pred_path.read_bytes()).hexdigest()
    if pred_sha != EXPECTED_PRED_SHA256:
        sys.exit(f'PREDICTIONS.md hash mismatch: {pred_sha} != {EXPECTED_PRED_SHA256}')

    allowed_cpus = sorted(os.sched_getaffinity(0))
    lscpu_out = rx.cmdout(['lscpu'])
    if not args.allow_different_machine:
        if 'i7-4790' not in lscpu_out or not set(range(8)).issubset(allowed_cpus):
            sys.exit('Host is not i7-4790 with CPUs 0-7 accessible; pass --allow-different-machine only for separate testing.')

    stamp = dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    outdir = ROOT / 'compliance_followup_results' / stamp
    outdir.mkdir(parents=True, exist_ok=False)
    logs_dir = outdir / 'logs'
    env_dir = outdir / 'environment'
    build_dir = outdir / 'build'
    for d in (logs_dir, env_dir, build_dir):
        d.mkdir()

    # Build corrected C binary via patch + provenance check
    prov = build_corrected.compile_corrected(build_dir, emit_asm=False)
    shutil.copy2(ROOT / 'src' / 'compliance_measurement.patch', build_dir / 'compliance_measurement.patch')
    shutil.copy2(Path(__file__), outdir / 'compliance_followup.py')
    binary = build_dir / 'benchmark_corrected'

    # Capture environment
    (env_dir / 'lscpu.txt').write_text(lscpu_out, encoding='utf-8')
    for fname, cmd in [
        ('lscpu-e.txt', ['lscpu', '-e']),
        ('uname.txt', ['uname', '-a']),
        ('gcc.txt', [prov['cc'], '--version']),
        ('governor.txt', ['bash', '-lc', 'cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>&1 || true']),
        ('affinity.txt', ['taskset', '-pc', str(os.getpid())]),
        ('cache_line.txt', ['getconf', 'LEVEL1_DCACHE_LINESIZE']),
    ]:
        (env_dir / fname).write_text(rx.cmdout(cmd) + '\n', encoding='utf-8')

    perf_bin = None if args.no_perf else rx.find_perf_binary()
    events, event_groups, perf_report = probe_perf_events(perf_bin)
    (env_dir / 'perf_probe.txt').write_text(perf_report, encoding='utf-8')

    meta = {
        'started_local': dt.datetime.now().astimezone().isoformat(),
        'purpose': 'Separate measurement-protocol compliance verification (63 trials); does not replace main_sweep_20261127/.',
        'platform': platform.platform(),
        'allowed_cpu_ids': allowed_cpus,
        'mask': args.mask,
        'predictions_sha256': pred_sha,
        'source_provenance': {k: v for k, v in prov.items() if k != 'compile_logs'},
        'perf_executable': perf_bin,
        'perf_events': events,
        'perf_event_groups': event_groups,
        'deadline_s': 60,
        'external_watchdog_s': 75,
        'planned_trials': len(plan),
    }

    prefix = ['taskset', '-c', args.mask] if shutil.which('taskset') else []
    rows: list[dict] = []
    cmd_records: list[dict] = []

    try:
        for idx, trial in enumerate(plan, start=1):
            base_cmd = [*prefix, str(binary), '--mode', trial['mode'], *map(str, trial['opts'])]
            use_perf = bool(perf_bin and events)
            full_cmd = ([perf_bin, 'stat', '-x,', '-e', ','.join(events), '--', *base_cmd] if use_perf else base_cmd)
            started = dt.datetime.now().astimezone().isoformat()
            out, err, rc, proc_status, wall = rx.process_call(full_cmd, timeout=75)
            alarm_hit = 'PARALLEL_TIMEOUT: SIGALRM' in err
            start_marker = 'TIMED_REGION_START:' in err
            parsed_attempt = rx.parse_result(out)
            # Only retry confirmed perf-launch failure before timed region started; never retry SIGALRM or correctness failure.
            if use_perf and proc_status == 'completed' and rc != 0 and not parsed_attempt and not alarm_hit and not start_marker:
                old_cmd = full_cmd
                old_err = err
                out, err, rc, proc_status, wall = rx.process_call(base_cmd, timeout=75)
                err = 'PERF ATTEMPT FAILED AND WAS RETRIED WITHOUT PERF:\n' + old_err + '\nRETRY STDERR:\n' + err
                full_cmd = base_cmd
                use_perf = False
                cmd_records.append({'index': idx, 'tag': trial['tag'], 'attempt': 'perf_failed_retried', 'command': old_cmd})

            row = classify_trial(trial, rc, out, err, proc_status, wall, use_perf, events)
            log_rel = f"logs/{trial['tag']}.txt"
            row['log'] = log_rel
            (outdir / log_rel).write_text(
                f"TIMESTAMP: {started}\nCOMMAND: {shlex.join(map(str, full_cmd))}\n"
                f"STATUS: {row['status']}\nTIMEOUT_SOURCE: {row['timeout_source']}\n"
                f"RETURN_CODE: {rc}\nPROCESS_WALL_S: {wall:.6f}\n"
                f"COUNTER_SOURCE: {row['counter_source']}\n"
                f"STDOUT:\n{out}\nSTDERR / PERF:\n{err}\n",
                encoding='utf-8',
            )
            cmd_records.append({'index': idx, 'tag': trial['tag'], 'attempt': 'recorded', 'command': full_cmd, 'status': row['status']})
            rows.append(row)
            write_csv(outdir / 'all_trials.csv', ALL_TRIAL_FIELDS, rows)
            print(f"[{idx}/63] {trial['tag']} -> {row['status']} (ok={row['ok']}, wall={wall:.3f}s)", flush=True)
    finally:
        (outdir / 'commands.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in cmd_records), encoding='utf-8')
        write_csv(outdir / 'calibration.csv', ALL_TRIAL_FIELDS, [r for r in rows if r['group'] == 'calibration'])
        write_csv(outdir / 'race.csv', ALL_TRIAL_FIELDS, [r for r in rows if r['group'] == 'race'])
        write_csv(outdir / 'peterson.csv', ALL_TRIAL_FIELDS, [r for r in rows if r['group'] == 'peterson'])
        val = {
            'total_rows': len(rows),
            'expected_total_rows': 63,
            'calibration_rows': sum(r['group'] == 'calibration' for r in rows),
            'race_rows': sum(r['group'] == 'race' for r in rows),
            'peterson_rows': sum(r['group'] == 'peterson' for r in rows),
            'complete_63_trials': len(rows) == 63,
            'timeouts': sum(r['status'] == 'timeout' for r in rows),
            'peterson_ok_counts': {
                v: sum(r['group'] == 'peterson' and r['variant'] == v and str(r['ok']) == '1' and r['status'] == 'ok' for r in rows)
                for v in PETERSON_VARIANTS
            },
        }
        (outdir / 'VALIDATION.json').write_text(json.dumps(val, indent=2) + '\n', encoding='utf-8')
        meta['finished_local'] = dt.datetime.now().astimezone().isoformat()
        meta['completed_rows'] = len(rows)
        (outdir / 'metadata.json').write_text(json.dumps(meta, indent=2) + '\n', encoding='utf-8')
        zip_path = outdir.with_suffix('.zip')
        with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for p in sorted(outdir.rglob('*')):
                if p.is_file():
                    zf.write(p, arcname=str(p.relative_to(outdir.parent)))
        print(f"Completed {len(rows)}/63 trials. Archive: {zip_path}", flush=True)
    return 0 if len(rows) == 63 else 1


if __name__ == '__main__':
    sys.exit(main())
