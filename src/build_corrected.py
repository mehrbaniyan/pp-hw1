#!/usr/bin/env python3
"""Verify src/benchmark.c SHA-256, apply src/compliance_measurement.patch, and build corrected binaries."""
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
EXPECTED_ORIG_SHA256 = 'cc70844b11174b8d54bd7a3dcbbd5cce21510f813ca637b2e1b311cf1d96f8b1'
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


def generate_corrected_source(out_c: Path) -> dict:
    raw = ORIG_SRC.read_bytes()
    canonical = raw.replace(b'\r\n', b'\n')
    orig_sha = sha256_bytes(canonical)
    if orig_sha != EXPECTED_ORIG_SHA256:
        raise SystemExit(f'Original src/benchmark.c SHA-256 mismatch: {orig_sha} != {EXPECTED_ORIG_SHA256}')
    patch_raw = PATCH_FILE.read_bytes().replace(b'\r\n', b'\n')
    patch_sha = sha256_bytes(patch_raw)
    corrected_text = apply_unified_patch(canonical.decode('utf-8'), patch_raw.decode('utf-8'))
    out_c.parent.mkdir(parents=True, exist_ok=True)
    out_c.write_bytes(corrected_text.encode('utf-8'))
    corr_sha = sha256_bytes(corrected_text.encode('utf-8'))
    return {
        'original_source': str(ORIG_SRC.relative_to(ROOT)),
        'original_sha256': orig_sha,
        'patch_file': str(PATCH_FILE.relative_to(ROOT)),
        'patch_sha256': patch_sha,
        'corrected_source': str(out_c),
        'corrected_sha256': corr_sha,
    }


def compile_corrected(build_dir: Path, emit_asm: bool = False, cc: str | None = None) -> dict:
    cc = cc or shutil.which('gcc') or 'gcc'
    out_c = build_dir / 'benchmark_corrected.c'
    prov = generate_corrected_source(out_c)
    bin_pause = build_dir / 'benchmark_corrected'
    bin_nopause = build_dir / 'benchmark_corrected_nopause'
    logs = {}
    commands = [
        ('pause', [cc, *COMMON_CFLAGS, '-DUSE_PAUSE', str(out_c), '-o', str(bin_pause), *LDFLAGS]),
        ('nopause', [cc, *COMMON_CFLAGS, str(out_c), '-o', str(bin_nopause), *LDFLAGS]),
    ]
    if emit_asm:
        asm_out = build_dir / 'benchmark_corrected.s'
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
    ap.add_argument('--generate-only', action='store_true')
    ap.add_argument('--asm', action='store_true')
    ap.add_argument('--cc', default=None)
    args = ap.parse_args()
    build_dir = args.build_dir.resolve()
    if args.generate_only:
        prov = generate_corrected_source(build_dir / 'benchmark_corrected.c')
        (build_dir / 'source_hashes.json').write_text(json.dumps(prov, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(prov, indent=2))
        return 0
    prov = compile_corrected(build_dir, emit_asm=args.asm, cc=args.cc)
    print(json.dumps({k: v for k, v in prov.items() if k != 'compile_logs'}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
