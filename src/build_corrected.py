#!/usr/bin/env python3
"""Verify src/benchmark.c SHA-256, apply stage-1/stage-2 patches, and build versioned binaries."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORIG_SRC = ROOT / 'src' / 'benchmark.c'
PATCH_FILE = ROOT / 'src' / 'compliance_measurement.patch'
FINAL_PATCH_FILE = ROOT / 'src' / 'final_sweep_clean.patch'
EXPECTED_ORIG_SHA256 = 'cc70844b11174b8d54bd7a3dcbbd5cce21510f813ca637b2e1b311cf1d96f8b1'
EXPECTED_INTERMEDIATE_SHA256 = '94316a347c922f7672d491bfd473c663fb20d33c51949273c562233f652aebfc'
COMMON_CFLAGS = ['-O2', '-g', '-std=c11', '-Wall', '-Wextra', '-Wno-unused-variable', '-pthread']
LDFLAGS = ['-pthread', '-lm']


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def apply_unified_patch(orig_text: str, patch_text: str) -> str:
    """Apply a unified diff strictly, verifying all hunk context and deletion lines."""
    src_lines = orig_text.splitlines(keepends=True)
    patch_lines = patch_text.splitlines(keepends=True)
    out: list[str] = []
    src_idx = 0
    i = 0
    while i < len(patch_lines) and (patch_lines[i].startswith('--- ') or patch_lines[i].startswith('+++ ')):
        i += 1
    hunk_re = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')
    while i < len(patch_lines):
        m = hunk_re.match(patch_lines[i])
        if not m:
            raise RuntimeError(f'Unexpected patch line {i + 1}: {patch_lines[i]!r}')
        old_start = int(m.group(1)) - 1
        old_count = int(m.group(2)) if m.group(2) is not None else 1
        new_count = int(m.group(4)) if m.group(4) is not None else 1
        while src_idx < old_start:
            out.append(src_lines[src_idx])
            src_idx += 1
        i += 1
        seen_old = 0
        seen_new = 0
        while i < len(patch_lines) and not patch_lines[i].startswith('@@ '):
            line = patch_lines[i]
            if line.startswith('\\'):
                i += 1
                continue
            tag = line[0]
            body = line[1:]
            if tag == ' ':
                if src_lines[src_idx] != body:
                    raise RuntimeError(f'Context mismatch at line {src_idx + 1}: expected {body!r}, got {src_lines[src_idx]!r}')
                out.append(src_lines[src_idx])
                src_idx += 1
                seen_old += 1
                seen_new += 1
            elif tag == '-':
                if src_lines[src_idx] != body:
                    raise RuntimeError(f'Delete mismatch at line {src_idx + 1}: expected {body!r}, got {src_lines[src_idx]!r}')
                src_idx += 1
                seen_old += 1
            elif tag == '+':
                out.append(body)
                seen_new += 1
            else:
                raise RuntimeError(f'Invalid hunk tag in line: {line!r}')
            i += 1
        if seen_old != old_count or seen_new != new_count:
            raise RuntimeError(f'Hunk count mismatch: old {seen_old}!={old_count} or new {seen_new}!={new_count}')
    while src_idx < len(src_lines):
        out.append(src_lines[src_idx])
        src_idx += 1
    return ''.join(out)


def generate_corrected_source(out_c: Path, stage: str = 'intermediate') -> dict:
    raw = ORIG_SRC.read_bytes()
    canonical = raw.replace(b'\r\n', b'\n')
    orig_sha = sha256_bytes(canonical)
    if orig_sha != EXPECTED_ORIG_SHA256:
        raise SystemExit(f'Original src/benchmark.c SHA-256 mismatch: {orig_sha} != {EXPECTED_ORIG_SHA256}')
    patch_raw = PATCH_FILE.read_bytes().replace(b'\r\n', b'\n')
    patch_sha = sha256_bytes(patch_raw)
    intermediate_text = apply_unified_patch(canonical.decode('utf-8'), patch_raw.decode('utf-8'))
    intermediate_bytes = intermediate_text.encode('utf-8')
    intermediate_sha = sha256_bytes(intermediate_bytes)
    if intermediate_sha != EXPECTED_INTERMEDIATE_SHA256:
        raise SystemExit(f'Intermediate corrected source SHA-256 mismatch: {intermediate_sha} != {EXPECTED_INTERMEDIATE_SHA256}')

    if stage == 'intermediate':
        out_c.parent.mkdir(parents=True, exist_ok=True)
        out_c.write_bytes(intermediate_bytes)
        return {
            'stage': 'intermediate',
            'original_source': str(ORIG_SRC.relative_to(ROOT)),
            'original_sha256': orig_sha,
            'patch_file': str(PATCH_FILE.relative_to(ROOT)),
            'patch_sha256': patch_sha,
            'intermediate_patch_file': str(PATCH_FILE.relative_to(ROOT)),
            'intermediate_patch_sha256': patch_sha,
            'intermediate_sha256': intermediate_sha,
            'corrected_source': str(out_c),
            'corrected_sha256': intermediate_sha,
        }

    if stage != 'final':
        raise ValueError(f'Unknown build stage: {stage}')

    final_patch_raw = FINAL_PATCH_FILE.read_bytes().replace(b'\r\n', b'\n')
    final_patch_sha = sha256_bytes(final_patch_raw)
    final_text = apply_unified_patch(intermediate_text, final_patch_raw.decode('utf-8'))
    final_bytes = final_text.encode('utf-8')
    final_sha = sha256_bytes(final_bytes)
    out_c.parent.mkdir(parents=True, exist_ok=True)
    out_c.write_bytes(final_bytes)
    return {
        'stage': 'final',
        'original_source': str(ORIG_SRC.relative_to(ROOT)),
        'original_sha256': orig_sha,
        'intermediate_patch_file': str(PATCH_FILE.relative_to(ROOT)),
        'intermediate_patch_sha256': patch_sha,
        'intermediate_sha256': intermediate_sha,
        'final_patch_file': str(FINAL_PATCH_FILE.relative_to(ROOT)),
        'final_patch_sha256': final_patch_sha,
        'final_source': str(out_c),
        'final_sha256': final_sha,
        'corrected_source': str(out_c),
        'corrected_sha256': final_sha,
    }


def compile_corrected(build_dir: Path, emit_asm: bool = False, cc: str | None = None, stage: str = 'intermediate') -> dict:
    cc = cc or shutil.which('gcc') or 'gcc'
    stem = 'benchmark_final' if stage == 'final' else 'benchmark_corrected'
    out_c = build_dir / f'{stem}.c'
    prov = generate_corrected_source(out_c, stage=stage)
    bin_pause = build_dir / stem
    bin_nopause = build_dir / f'{stem}_nopause'
    logs = {}
    commands = [
        ('pause', [cc, *COMMON_CFLAGS, '-DUSE_PAUSE', str(out_c), '-o', str(bin_pause), *LDFLAGS]),
        ('nopause', [cc, *COMMON_CFLAGS, str(out_c), '-o', str(bin_nopause), *LDFLAGS]),
    ]
    if emit_asm:
        asm_out = build_dir / f'{stem}.s'
        commands.append(('asm', [cc, *COMMON_CFLAGS, '-DUSE_PAUSE', '-S', str(out_c), '-o', str(asm_out)]))
    for tag, cmd in commands:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        logs[tag] = {
            'command': cmd,
            'returncode': p.returncode,
            'stdout': p.stdout,
            'stderr': p.stderr,
        }
        if p.returncode != 0:
            (build_dir / 'compile.log').write_text(json.dumps(logs, indent=2) + '\n', encoding='utf-8')
            raise SystemExit(f'Compilation failed ({tag}):\n{p.stderr}')
    prov['cc'] = cc
    prov['bin_pause'] = str(bin_pause)
    prov['bin_nopause'] = str(bin_nopause)
    if emit_asm:
        prov['asm_file'] = str(build_dir / f'{stem}.s')
    prov['cflags_pause'] = [*COMMON_CFLAGS, '-DUSE_PAUSE']
    prov['cflags_nopause'] = list(COMMON_CFLAGS)
    prov['ldflags'] = LDFLAGS
    prov['compile_logs'] = logs
    (build_dir / 'compile.log').write_text(json.dumps(logs, indent=2) + '\n', encoding='utf-8')
    (build_dir / 'source_hashes.json').write_text(json.dumps(prov, indent=2) + '\n', encoding='utf-8')
    return prov


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--build-dir', type=Path, default=ROOT / 'build')
    ap.add_argument('--stage', choices=('intermediate', 'final'), default='intermediate')
    ap.add_argument('--generate-only', action='store_true')
    ap.add_argument('--asm', action='store_true')
    ap.add_argument('--cc', default=None)
    args = ap.parse_args()
    build_dir = args.build_dir.resolve()
    stem = 'benchmark_final' if args.stage == 'final' else 'benchmark_corrected'
    if args.generate_only:
        prov = generate_corrected_source(build_dir / f'{stem}.c', stage=args.stage)
        (build_dir / 'source_hashes.json').write_text(json.dumps(prov, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(prov, indent=2))
        return 0
    prov = compile_corrected(build_dir, emit_asm=args.asm, cc=args.cc, stage=args.stage)
    print(json.dumps({k: v for k, v in prov.items() if k != 'compile_logs'}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
