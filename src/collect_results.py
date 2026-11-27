#!/usr/bin/env python3
"""Package one self-contained HW1 measurement session ZIP without binaries or nested ZIPs."""
from __future__ import annotations
import argparse
import hashlib
import json
import platform
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
import validate as validate_mod  # noqa: E402

BINARY_NAMES = {
    'benchmark',
    'benchmark_nopause',
    'benchmark_corrected',
    'benchmark_corrected_nopause',
    'benchmark_final',
    'benchmark_final_nopause',
}

REPO_PROVENANCE_FILES = (
    'Makefile',
    'requirements.txt',
    'PREDICTIONS.md',
    'README.md',
    'FINAL_DATA_INDEX.md',
    'FIGURE_INDEX.md',
    'docs/VALIDATION.md',
    'docs/ASSIGNMENT_ORIGINAL.md',
    'src/benchmark.c',
    'src/compliance_measurement.patch',
    'src/final_sweep_clean.patch',
    'src/build_corrected.py',
    'src/run_experiments.py',
    'src/validate.py',
    'src/plot_results.py',
    'src/collect_results.py',
    'src/preflight.py',
    'src/check_perf.sh',
)


def is_elf_or_disposable_binary(path: Path) -> bool:
    if path.name in BINARY_NAMES or path.suffix.lower() in ('.zip', '.pyc', '.o', '.tmp'):
        return True
    try:
        head = path.read_bytes()[:4]
        if head == b'\x7fELF':
            return True
    except OSError:
        pass
    return False


def gather_git_provenance() -> dict:
    prov = {}
    for key, args in (
        ('git_commit', ['git', 'rev-parse', 'HEAD']),
        ('git_branch', ['git', 'rev-parse', '--abbrev-ref', 'HEAD']),
        ('git_log', ['git', 'log', '--oneline', '--decorate', '-n', '10']),
        ('git_status_short', ['git', '-c', 'core.autocrlf=true', 'status', '--short']),
    ):
        try:
            p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=5)
            prov[key] = p.stdout.strip() if p.returncode == 0 else ''
        except Exception:
            prov[key] = ''
    return prov


def collect_session(session_dir: Path, out_zip: Path | None = None, write_validation: bool = True) -> Path:
    session_dir = session_dir.resolve()
    data_dir = session_dir / 'data'
    metadata_path = data_dir / 'metadata.json'
    if not metadata_path.exists():
        raise SystemExit(f'No metadata.json in {data_dir}. Pass --session <corrected_sweep_results/...>.')

    meta = json.loads(metadata_path.read_text(encoding='utf-8'))
    mode = meta.get('mode', 'UNKNOWN')
    stage = meta.get('build_stage', 'unknown')

    val_result = validate_mod.validate_dataset(data_dir)
    if write_validation or not (data_dir / 'VALIDATION.json').exists():
        (data_dir / 'VALIDATION.json').write_text(json.dumps(val_result, indent=2) + '\n', encoding='utf-8')

    pred_path = ROOT / 'PREDICTIONS.md'
    src_hashes = {}
    for rel in REPO_PROVENANCE_FILES:
        fp = ROOT / rel
        if fp.is_file():
            src_hashes[rel] = hashlib.sha256(fp.read_bytes()).hexdigest()

    prov = {
        'collected_local': datetime.now().astimezone().isoformat(),
        'session_dir': str(session_dir.relative_to(ROOT)) if ROOT in session_dir.parents else str(session_dir),
        'mode': mode,
        'build_stage': stage,
        'predictions_sha256': hashlib.sha256(pred_path.read_bytes()).hexdigest() if pred_path.is_file() else None,
        'git': gather_git_provenance(),
        'workspace_file_sha256': src_hashes,
    }
    prov_path = session_dir / 'session_provenance.json'
    prov_path.write_text(json.dumps(prov, indent=2) + '\n', encoding='utf-8')

    if out_zip is None:
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        name = f'PP_HW1_{stage.upper()}_{mode}_{platform.node().replace(" ", "_")}_{stamp}.zip'
        out_zip = ROOT / name
    else:
        out_zip = out_zip.resolve()

    session_entries: list[tuple[Path, str]] = []
    for sub in ('data', 'hardware', 'figures', 'analysis', 'build'):
        d = session_dir / sub
        if not d.exists():
            continue
        for p in sorted(d.rglob('*')):
            if not p.is_file() or p.name.startswith('.') or '__pycache__' in p.parts:
                continue
            if is_elf_or_disposable_binary(p):
                continue
            session_entries.append((p, str(p.relative_to(session_dir)).replace('\\', '/')))

    for p in (prov_path, session_dir / 'preflight.log', session_dir / 'sweep_console.log', session_dir / 'validation_console.log'):
        if p.is_file():
            session_entries.append((p, p.name))

    seen_arcs = set()
    final_entries: list[tuple[Path, str]] = []
    for src_p, arc in session_entries:
        if arc not in seen_arcs:
            seen_arcs.add(arc)
            final_entries.append((src_p, arc))

    for rel in REPO_PROVENANCE_FILES:
        fp = ROOT / rel
        if fp.is_file() and rel not in seen_arcs:
            seen_arcs.add(rel)
            final_entries.append((fp, rel))

    with zipfile.ZipFile(out_zip, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zipf:
        for p, arc in sorted(final_entries, key=lambda x: x[1]):
            zipf.write(p, arcname=arc)

    print(f'Created {out_zip}, stage={stage}, mode={mode}, files={len(final_entries)}, bytes={out_zip.stat().st_size}')
    print('Note: Report PDF/DOCX remain separate deliverables; apply Quera <= 20,000,000 byte packaging during final submission.')
    return out_zip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--session', type=Path, default=None, help='Session directory containing data/metadata.json (e.g. corrected_sweep_results/final_full_...)')
    ap.add_argument('--data', type=Path, default=None, help='Dataset data/ directory (alternative to --session)')
    ap.add_argument('--out', type=Path, default=None, help='Optional output ZIP path')
    args = ap.parse_args()

    if args.session is not None:
        session_dir = args.session.resolve()
    elif args.data is not None:
        session_dir = args.data.resolve().parent
    elif (ROOT / 'data/metadata.json').exists():
        session_dir = ROOT
    else:
        raise SystemExit('Specify --session <corrected_sweep_results/...> (or --data <session/data>).')

    collect_session(session_dir, out_zip=args.out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
