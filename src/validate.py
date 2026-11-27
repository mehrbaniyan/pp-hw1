#!/usr/bin/env python3
"""Validate a recorded HW1 dataset without treating intentional races or timeouts as fabrications."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_table(data_dir: Path, name: str) -> list[dict]:
    p = data_dir / f'{name}.csv'
    if not p.exists():
        return []
    with p.open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def keyrow(r: dict, keys: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(str(r.get(k, '')) for k in keys)


def expect(data_dir: Path, name: str, keys: tuple[str, ...], expected: list[tuple[str, ...]]) -> dict:
    rows = read_table(data_dir, name)
    seen = [keyrow(r, keys) for r in rows]
    missing = [item for item in expected if item not in seen]
    dup = len(seen) - len(set(seen))
    return dict(actual=len(rows), expected=len(expected), missing=missing, duplicate_rows=dup, complete=(not missing and not dup))


def safe_float(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return math.nan


def safe_int(v):
    try:
        if v is None or str(v).strip() == '':
            return None
        return int(float(v))
    except (TypeError, ValueError):
        return None


def validate_dataset(data_dir: Path) -> dict:
    data_dir = data_dir.resolve()
    if not (data_dir / 'metadata.json').exists():
        raise SystemExit(f'No {data_dir}/metadata.json. Run make sweep first.')
    meta = json.loads((data_dir / 'metadata.json').read_text(encoding='utf-8'))
    H = int(meta['H'])
    Ns = sorted({1, 2, 4, 8, H, 2 * H})
    Fs = ('0.5', '0.1')
    locks = ('tas', 'ttas', 'backoff', 'ticket', 'mutex')

    result: dict = {
        'dataset_dir': str(data_dir),
        'mode': meta.get('mode'),
        'build_stage': meta.get('build_stage', 'original' if not meta.get('corrected_protocol') else 'intermediate'),
        'H': H,
        'selected_cpu_ids': meta.get('used_cpu_numbers'),
        'counter_source': meta.get('counter_source'),
    }

    result['main'] = expect(data_dir, 'main', ('F', 'lock', 'N', 'run'), [(F, L, str(N), str(rep)) for F in Fs for L in locks for N in Ns for rep in (1, 2, 3)])
    result['serial'] = expect(data_dir, 'serial', ('F', 'run'), [(F, str(rep)) for F in Fs for rep in (1, 2, 3)])
    result['race'] = expect(data_dir, 'race', ('F', 'C', 'N', 'run'), [(F, str(C), str(N), str(rep)) for F in Fs for C in ((64, 16) if F == '0.5' else (64,)) for N in sorted({2, 4, H}) for rep in (1, 2, 3)])
    result['peterson'] = expect(data_dir, 'peterson', ('variant', 'run'), [(v, str(rep)) for v in ('plain', 'volatile', 'seq_cst') for rep in range(1, 11)])
    result['fairness'] = expect(data_dir, 'fairness', ('lock', 'N', 'run'), [(L, str(N), str(rep)) for L in locks for N in sorted({H, 2 * H}) for rep in (1, 2, 3)])
    result['pause'] = expect(data_dir, 'pause', ('pause', 'N', 'run'), [(p, str(N), str(rep)) for p in ('on', 'off') for N in (H, 2 * H) for rep in (1, 2, 3)])
    result['false_sharing'] = expect(data_dir, 'false_sharing', ('placement', 'N', 'run'), [(p, str(N), str(rep)) for p in ('packed', 'padded') for N in sorted({2, 4, H}) for rep in (1, 2, 3)])
    result['handoff'] = expect(data_dir, 'handoff', ('placement', 'run'), [(p, str(rep)) for p in meta.get('placement_available', ['unpinned']) for rep in (1, 2, 3)])

    required = ('main', 'serial', 'race', 'peterson', 'fairness', 'pause', 'false_sharing', 'handoff')
    result['total_recorded_rows'] = sum(result[n]['actual'] for n in required)
    result['expected_total_rows'] = sum(result[n]['expected'] for n in required)

    cal = read_table(data_dir, 'calibration')
    result['calibration'] = [
        dict(
            target=r.get('F_target'),
            W=r.get('W'),
            C=r.get('C'),
            measured=safe_float(r.get('F_measured')),
            within_0_05=abs(safe_float(r.get('F_measured')) - safe_float(r.get('F_target'))) <= 0.05,
        )
        for r in cal
    ]
    result['calibration_pass'] = len(cal) == 2 and all(r['within_0_05'] for r in result['calibration'])

    serial = read_table(data_dir, 'serial')
    result['serial_at_least_2s'] = len(serial) == 6 and all(r.get('status') == 'ok' and safe_float(r.get('time_s')) >= 2.0 for r in serial)

    main = read_table(data_dir, 'main')
    result['main_timeouts'] = sum(r.get('status') == 'timeout' for r in main)
    main_failures = []
    for r in main:
        if r.get('status') == 'timeout':
            continue
        bad = (r.get('status') != 'ok' or safe_float(r.get('ok')) != 1)
        et = safe_int(r.get('expected_total'))
        tot = safe_int(r.get('total'))
        it = safe_int(r.get('iters'))
        eh = safe_int(r.get('expected_hist'))
        hs = safe_int(r.get('hist_sum'))
        if et is not None and tot is not None and tot != et:
            bad = True
        if et is not None and it is not None and et != it:
            bad = True
        if eh is not None and hs is not None and hs != eh:
            bad = True
        if bad:
            main_failures.append({k: r.get(k) for k in ('F', 'lock', 'N', 'run', 'status', 'ok', 'total', 'expected_total')})
    result['main_non_timeout_failures'] = main_failures
    result['main_non_timeout_correct'] = not main_failures

    pause = read_table(data_dir, 'pause')
    pause_failures = [
        {k: r.get(k) for k in ('pause', 'N', 'run', 'status', 'ok')}
        for r in pause
        if r.get('status') != 'timeout' and (r.get('status') != 'ok' or safe_float(r.get('ok')) != 1)
    ]
    result['pause_non_timeout_failures'] = pause_failures
    result['pause_non_timeout_correct'] = not pause_failures

    pet = read_table(data_dir, 'peterson')
    result['seq_cst_correct_runs'] = sum(
        r.get('variant') == 'seq_cst' and r.get('status') == 'ok' and safe_float(r.get('ok')) == 1
        for r in pet
    )
    result['intentional_undefined_behavior'] = 'Plain/volatile Peterson and no-lock are intentionally data-racy; nondeterministic correctness is not a compliance requirement.'

    fs = read_table(data_dir, 'false_sharing')
    fs_failures = [
        {k: r.get(k) for k in ('placement', 'N', 'run', 'status', 'ok')}
        for r in fs
        if r.get('status') != 'ok' or safe_float(r.get('ok')) != 1
    ]
    result['false_sharing_failures'] = fs_failures
    result['false_sharing_all_correct'] = len(fs) == result['false_sharing']['expected'] and not fs_failures

    fair_rows = read_table(data_dir, 'fairness')
    hand_rows = read_table(data_dir, 'handoff')

    result['pinned_handoff_mismatches'] = [
        {k: r.get(k) for k in ('placement', 'cpu0', 'cpu1', 'observed_cpu0', 'observed_cpu1', 'observed_end0', 'observed_end1', 'run')}
        for r in hand_rows
        if r.get('placement') != 'unpinned'
        and r.get('status') == 'ok'
        and (
            r.get('cpu0') != r.get('observed_cpu0')
            or r.get('cpu1') != r.get('observed_cpu1')
            or (r.get('observed_end0', '') != '' and r.get('cpu0') != r.get('observed_end0'))
            or (r.get('observed_end1', '') != '' and r.get('cpu1') != r.get('observed_end1'))
        )
    ]

    is_clean_final = bool(
        meta.get('fairness_clean_verified')
        or meta.get('final_clean_protocol')
        or meta.get('build_stage') == 'final'
        or (fair_rows and any(r.get('ok', '') != '' for r in fair_rows) and meta.get('ownership_transition_tracking') is False)
    )
    result['clean_fairness_handoff_expected'] = is_clean_final

    if is_clean_final:
        fair_failures = []
        for r in fair_rows:
            reasons = []
            if r.get('status') != 'ok':
                reasons.append(f'status={r.get("status")}')
            if safe_int(r.get('ok')) != 1:
                reasons.append(f'ok={r.get("ok")}')
            if safe_int(r.get('actual_total')) is None or safe_int(r.get('expected_total')) is None or safe_int(r.get('actual_total')) != safe_int(r.get('expected_total')):
                reasons.append('total_mismatch')
            if safe_int(r.get('total')) != safe_int(r.get('expected_total')):
                reasons.append('sum_mismatch')
            if safe_int(r.get('actual_hist')) is None or safe_int(r.get('expected_hist')) is None or safe_int(r.get('actual_hist')) != safe_int(r.get('expected_hist')):
                reasons.append('hist_mismatch')
            if safe_int(r.get('max_score')) is None or safe_int(r.get('expected_max')) is None or safe_int(r.get('max_score')) != safe_int(r.get('expected_max')):
                reasons.append('max_mismatch')
            if r.get('transitions', '') not in ('', 'unavailable'):
                reasons.append(f'unexpected_transitions={r.get("transitions")}')
            if reasons:
                fair_failures.append({'lock': r.get('lock'), 'N': r.get('N'), 'run': r.get('run'), 'reasons': reasons})

        hand_failures = []
        for r in hand_rows:
            reasons = []
            if r.get('status') != 'ok':
                reasons.append(f'status={r.get("status")}')
            if safe_int(r.get('ok')) != 1:
                reasons.append(f'ok={r.get("ok")}')
            if safe_int(r.get('actual_total')) is None or safe_int(r.get('expected_total')) is None or safe_int(r.get('actual_total')) != safe_int(r.get('expected_total')):
                reasons.append('total_mismatch')
            if safe_int(r.get('total')) != safe_int(r.get('expected_total')):
                reasons.append('sum_mismatch')
            if safe_int(r.get('actual_hist')) is None or safe_int(r.get('expected_hist')) is None or safe_int(r.get('actual_hist')) != safe_int(r.get('expected_hist')):
                reasons.append('hist_mismatch')
            if safe_int(r.get('max_score')) is None or safe_int(r.get('expected_max')) is None or safe_int(r.get('max_score')) != safe_int(r.get('expected_max')):
                reasons.append('max_mismatch')
            if r.get('transitions', '') not in ('', 'unavailable') or r.get('ns_per_transition', '') not in ('', 'unavailable'):
                reasons.append('unexpected_transition_field')
            if reasons:
                hand_failures.append({'placement': r.get('placement'), 'run': r.get('run'), 'reasons': reasons})

        result['fairness_state_verified'] = (result['fairness']['complete'] and not fair_failures)
        result['fairness_state_status'] = 'verified' if result['fairness_state_verified'] else 'failed'
        result['fairness_failures'] = fair_failures
        result['handoff_state_verified'] = (result['handoff']['complete'] and not hand_failures)
        result['handoff_state_status'] = 'verified' if result['handoff_state_verified'] else 'failed'
        result['handoff_failures'] = hand_failures
    else:
        result['fairness_state_verified'] = None
        result['fairness_state_status'] = 'not_recorded_in_legacy_dataset'
        result['handoff_state_verified'] = None
        result['handoff_state_status'] = 'not_recorded_in_legacy_dataset'

    pred = ROOT / 'PREDICTIONS.md'
    result['predictions_hash_matches'] = pred.exists() and hashlib.sha256(pred.read_bytes()).hexdigest() == meta.get('predictions_sha256')
    result['per_run_logs'] = len(list((data_dir / 'perf').glob('*.txt')))
    result['assembly_exists'] = any(
        p.exists()
        for p in (
            data_dir.parent / 'analysis/benchmark_final.s',
            data_dir.parent / 'analysis/benchmark_corrected.s',
            data_dir.parent / 'analysis/benchmark.s',
            ROOT / 'analysis/benchmark.s',
        )
    )
    result['perf_events'] = meta.get('perf_events', [])

    clean_checks_ok = (
        (result['fairness_state_verified'] is True and result['handoff_state_verified'] is True)
        if is_clean_final
        else True
    )

    result['core_checks_pass'] = bool(
        meta.get('mode') == 'FULL'
        and all(result[n]['complete'] for n in required)
        and result['calibration_pass']
        and result['serial_at_least_2s']
        and result['main_non_timeout_correct']
        and result['pause_non_timeout_correct']
        and result['seq_cst_correct_runs'] == 10
        and result['false_sharing_all_correct']
        and result['predictions_hash_matches']
        and not result['pinned_handoff_mismatches']
        and clean_checks_ok
    )
    result['review_manually'] = [
        'Check whether selected CPU IDs are all verified P-core hardware threads on a hybrid CPU',
        'Check physical SMT/socket topology and justify unavailable placements',
        'Check perf availability, task-clock/context-switch interpretation and raw event values',
        'Explain each result using measured evidence: I saw / because / checked by',
        'Review compiler assembly, oral defense, prediction timing and source code',
        'Time-out rows count as recorded findings, not missing performance estimates',
    ]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'data', help='Dataset directory containing metadata.json and CSVs')
    parser.add_argument('--out', type=Path, default=None, help='Optional output path for VALIDATION.json (defaults to <data>/VALIDATION.json)')
    parser.add_argument('--no-write', action='store_true', help='Validate and print JSON without writing VALIDATION.json')
    args = parser.parse_args()
    data_dir = args.data.resolve()
    result = validate_dataset(data_dir)
    val_out = args.out.resolve() if args.out else (data_dir / 'VALIDATION.json')
    if not args.no_write:
        val_out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
