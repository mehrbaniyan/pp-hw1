#!/usr/bin/env python3
"""RECONSTRUCTED plotter for Fairness & Hand-Off Follow-Up Figures D8-D10.

IMPORTANT PROVENANCE NOTE:
The original `extra_experiments/plot_fairness_followup.py` script referenced in
Report.docx was not present in the repository or backup archives. This script is
a reconstructed plotting utility built strictly from the archived CSV schema in
`fairness_followup_results/20261127_024628_774399.zip` (`medians.csv` / `raw.csv`)
and the D8-D10 captions in Report.docx. It does not modify Report.docx or any
archived measurements.
"""
from __future__ import annotations
import argparse
import csv
import io
import zipfile
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

INK = '#272E33'
MUTED = '#627079'
RULE = '#DFD9D0'
PALETTE = {'tracked': '#8E4051', 'clean': '#247779', 'ticket': '#554E79', 'mutex': '#566B45'}

plt.rcParams.update({
    'font.family': 'serif',
    'font.serif': ['Times New Roman', 'Tinos', 'Liberation Serif', 'DejaVu Serif'],
    'font.size': 11,
    'axes.titlesize': 13,
    'axes.titleweight': 'semibold',
    'axes.labelsize': 11,
    'legend.fontsize': 9,
    'text.color': INK,
    'axes.labelcolor': INK,
    'axes.edgecolor': MUTED,
    'xtick.color': INK,
    'ytick.color': INK,
    'figure.facecolor': '#FFFFFF',
    'axes.facecolor': '#FFFFFF',
    'axes.spines.top': False,
    'axes.spines.right': False,
    'figure.figsize': (8.4, 4.6),
    'savefig.facecolor': '#FFFFFF',
    'grid.color': RULE,
    'grid.linewidth': 0.8,
})


def load_medians(raw_path: Path) -> list[dict]:
    if raw_path.is_file() and raw_path.suffix.lower() == '.zip':
        with zipfile.ZipFile(raw_path, 'r') as zf:
            for name in zf.namelist():
                if name.endswith('/medians.csv') or name == 'medians.csv':
                    return list(csv.DictReader(io.StringIO(zf.read(name).decode('utf-8'))))
        raise SystemExit(f'No medians.csv found inside {raw_path}')
    cand = raw_path / 'medians.csv'
    if not cand.is_file():
        matches = list(raw_path.glob('*/medians.csv'))
        if not matches:
            raise SystemExit(f'No medians.csv found under {raw_path}')
        cand = matches[0]
    with cand.open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--raw', type=Path, required=True, help='Path to fairness follow-up ZIP or extracted folder')
    ap.add_argument('--out', type=Path, required=True, help='Output directory for reconstructed D8-D10 PNGs')
    args = ap.parse_args()

    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = load_medians(args.raw.resolve())

    def lookup(group: str, variant: str, lock: str, n_val: int, cpu0: int = -1, cpu1: int = -1) -> dict | None:
        for r in rows:
            if (r['group'] == group and r['variant'] == variant and r['lock'] == lock
                    and int(r['N']) == n_val and int(r['cpu0']) == cpu0 and int(r['cpu1']) == cpu1):
                return r
        return None

    exported: list[list] = []

    # Figure D8: Acquisitions per second with and without ownership counting (log scale)
    locks = ['tas', 'ttas', 'backoff', 'ticket', 'mutex']
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.4), sharey=True)
    for ax, n_val in zip(axes, (8, 16)):
        x = np.arange(len(locks))
        w = 0.28
        for idx, var in enumerate(('tracked', 'clean')):
            meds, lo, hi = [], [], []
            for lk in locks:
                r = lookup('fair_control', var, lk, n_val)
                m = float(r['acq_per_second_median'])
                mn = float(r['acq_per_second_min'])
                mx = float(r['acq_per_second_max'])
                meds.append(m)
                lo.append(max(0.0, m - mn))
                hi.append(max(0.0, mx - m))
                exported.append(['D8', f'{var}_{lk}_N{n_val}', m, mn, mx])
            ax.bar(
                x + (idx - 0.5) * w, meds, width=w,
                color=PALETTE[var], label=var.capitalize(),
                yerr=[lo, hi], capsize=3, error_kw={'ecolor': INK, 'lw': 0.9},
            )
        ax.set_yscale('log')
        ax.set_xticks(x)
        ax.set_xticklabels([s.upper() if s in ('tas', 'ttas') else s.capitalize() for s in locks])
        ax.set_title(f'N = {n_val}')
        ax.grid(axis='y', alpha=0.8)
        ax.set_axisbelow(True)
    axes[0].set_ylabel('Acquisitions / s (log scale)')
    axes[1].legend(frameon=False)
    fig.suptitle('Acquisitions per second with/without transition counting (reconstructed from medians.csv)')
    fig.tight_layout(pad=1.2)
    fig.savefig(out_dir / 'fig_D8_fairness_acquisitions.png', dpi=220, bbox_inches='tight')
    plt.close(fig)

    # Figure D9: Ticket and mutex throughput around H
    ns = [4, 6, 8, 9, 10, 12, 14, 16]
    fig, ax = plt.subplots()
    for lk in ('ticket', 'mutex'):
        meds, lo, hi = [], [], []
        for n_val in ns:
            grp = 'fair_control' if n_val in (8, 16) else 'threshold'
            r = lookup(grp, 'clean', lk, n_val)
            m = float(r['acq_per_second_median'])
            mn = float(r['acq_per_second_min'])
            mx = float(r['acq_per_second_max'])
            meds.append(m)
            lo.append(max(0.0, m - mn))
            hi.append(max(0.0, mx - m))
            exported.append(['D9', f'clean_{lk}_N{n_val}', m, mn, mx])
        ax.errorbar(
            ns, meds, yerr=[lo, hi], marker=('^' if lk == 'ticket' else 'P'),
            color=PALETTE[lk], capsize=4, lw=2.0, label=lk.capitalize(),
        )
    ax.axvline(8, color=MUTED, linestyle='--', lw=1.2, label='H = 8')
    ax.set_xticks(ns)
    ax.set_xlabel('Threads (N)')
    ax.set_ylabel('Acquisitions / s')
    ax.set_title('Ticket vs mutex throughput around H (reconstructed, clean build)')
    ax.grid(axis='y', alpha=0.8)
    ax.legend(frameon=False)
    fig.tight_layout(pad=1.2)
    fig.savefig(out_dir / 'fig_D9_threshold_around_H.png', dpi=220, bbox_inches='tight')
    plt.close(fig)

    # Figure D10: Effect of transition counting on ticket acquisition interval (handoff_control)
    placements = [((0, 1), '(0,1) SMT'), ((0, 2), '(0,2) Core'), ((-1, -1), 'Unpinned')]
    fig, ax = plt.subplots()
    x = np.arange(len(placements))
    w = 0.28
    for idx, var in enumerate(('tracked', 'clean')):
        meds, lo, hi = [], [], []
        for (c0, c1), plabel in placements:
            r = lookup('handoff_control', var, 'ticket', 2, cpu0=c0, cpu1=c1)
            m = float(r['ns_per_acquisition_median'])
            mn = float(r['ns_per_acquisition_min'])
            mx = float(r['ns_per_acquisition_max'])
            meds.append(m)
            lo.append(max(0.0, m - mn))
            hi.append(max(0.0, mx - m))
            exported.append(['D10', f'{var}_{plabel}', m, mn, mx])
        ax.bar(
            x + (idx - 0.5) * w, meds, width=w,
            color=PALETTE[var], label=var.capitalize(),
            yerr=[lo, hi], capsize=3, error_kw={'ecolor': INK, 'lw': 0.9},
        )
    ax.set_xticks(x)
    ax.set_xticklabels([p[1] for p in placements])
    ax.set_ylabel('ns / acquisition')
    ax.set_title('Ticket hand-off interval with/without transition counting (reconstructed)')
    ax.grid(axis='y', alpha=0.8)
    ax.set_axisbelow(True)
    ax.legend(frameon=False)
    fig.tight_layout(pad=1.2)
    fig.savefig(out_dir / 'fig_D10_handoff_interval.png', dpi=220, bbox_inches='tight')
    plt.close(fig)

    with (out_dir / 'reconstructed_fairness_values.csv').open('w', newline='', encoding='utf-8') as f:
        w_csv = csv.writer(f)
        w_csv.writerow(['figure', 'series', 'median', 'min', 'max'])
        w_csv.writerows(exported)

    (out_dir / 'FIGURE_INDEX.md').write_text(
        '# Reconstructed Figures D8-D10 (from fairness_followup_results medians.csv)\n\n'
        'Note: Generated by the reconstructed script `extra_experiments/plot_fairness_followup.py`;\n'
        'the original plotting script referenced during report drafting was unavailable.\n\n'
        '- `fig_D8_fairness_acquisitions.png`: Acquisitions/s with and without transition counting (N=8, 16)\n'
        '- `fig_D9_threshold_around_H.png`: Ticket vs mutex throughput across N=4..16 (clean build)\n'
        '- `fig_D10_handoff_interval.png`: Ticket hand-off ns/acquisition with/without transition counting\n',
        encoding='utf-8',
    )
    print(f'Wrote reconstructed D8-D10 plots and CSV to {out_dir}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
