#!/usr/bin/env python3
"""Data-only plots and tables. Never inserts unsupported analysis into a final report."""
from pathlib import Path
import argparse
import json
import math
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent

PROTECTED_OUT_DIRS = {
    (ROOT / 'figures').resolve(),
    (ROOT / 'figures/main_sweep_20261127').resolve(),
    (ROOT / 'figures/diagnostics').resolve(),
    (ROOT / 'figures/compliance_followup').resolve(),
    (ROOT / 'main_sweep_20261127/figures').resolve(),
    (ROOT / 'main_sweep_20261127/data').resolve(),
    (ROOT / 'overnight_run_20261124_010912/figures').resolve(),
    (ROOT / 'overnight_run_20261124_010912/data').resolve(),
}

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--data', type=Path, default=ROOT / 'data', help='Dataset directory containing metadata.json and CSVs')
parser.add_argument('--out', type=Path, default=None, help='Output directory for generated PNGs (defaults to <data>/../figures)')
parser.add_argument('--table-out', type=Path, default=None, help='Output directory for derived summary CSVs (defaults to --data)')
parser.add_argument('--allow-overwrite-snapshot', action='store_true', help='Allow writing into protected snapshot/report figure directories')
args = parser.parse_args()

DATA = args.data.resolve()
FIG = (args.out.resolve() if args.out else (DATA.parent / 'figures')).resolve()
TABLE_OUT = (args.table_out.resolve() if args.table_out else DATA).resolve()

if not args.allow_overwrite_snapshot:
    for d in (FIG, TABLE_OUT):
        if d in PROTECTED_OUT_DIRS:
            raise SystemExit(f'Refusing to overwrite protected directory {d}. Pass explicit --out / --table-out (or --allow-overwrite-snapshot).')

FIG.mkdir(parents=True, exist_ok=True)
TABLE_OUT.mkdir(parents=True, exist_ok=True)
if not (DATA / 'metadata.json').exists():
    raise SystemExit(f'No {DATA}/metadata.json found. Pass --data <dataset/data> or run make sweep first.')
meta = json.loads((DATA / 'metadata.json').read_text())
H = int(meta['H'])
settings = json.loads((DATA / 'settings.json').read_text())
locks = ['tas', 'ttas', 'backoff', 'ticket', 'mutex']

PALETTE = {'tas': '#8E4051', 'ttas': '#247779', 'backoff': '#A16C20', 'ticket': '#554E79', 'mutex': '#566B45'}
MARKERS = {'tas': 'o', 'ttas': 's', 'backoff': 'D', 'ticket': '^', 'mutex': 'P'}
INK = '#272E33'
MUTED = '#627079'
RULE = '#DFD9D0'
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
    'figure.figsize': (8.4, 4.9),
    'savefig.facecolor': '#FFFFFF',
    'lines.linewidth': 2.15,
    'grid.color': RULE,
    'grid.linewidth': 0.8,
})
index = []


def load(name):
    p = DATA / (name + '.csv')
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


def good(df):
    if df.empty:
        return df
    x = df.copy()
    if 'status' in x.columns:
        x = x[x.status == 'ok']
    if 'ok' in x.columns:
        x = x[pd.to_numeric(x['ok'], errors='coerce') == 1]
    return x


def numeric_medians(df, group_cols, metric_cols):
    rows = []
    grouped = df.groupby(group_cols)
    for key, g in grouped:
        rec = dict(zip(group_cols, key if isinstance(key, tuple) else (key,)))
        for col in metric_cols:
            if col in g.columns:
                vals = pd.to_numeric(g[col], errors='coerce').dropna()
                rec[col] = float(vals.median()) if not vals.empty else math.nan
            else:
                rec[col] = math.nan
        rows.append(rec)
    return pd.DataFrame(rows)


def save(name, description):
    plt.grid(axis='y', alpha=0.78)
    plt.tight_layout(pad=1.4)
    plt.savefig(FIG / (name + '.png'), dpi=220, bbox_inches='tight')
    plt.close()
    index.append((name, description))


serial = good(load('serial'))
main_raw = load('main')
main = good(main_raw)
if serial.empty or main.empty:
    raise SystemExit('Need serial.csv and main.csv first. Run make sweep.')
serial_t = serial.groupby('F').time_s.median().to_dict()
parts = []
for (F, lock, N), g in main.groupby(['F', 'lock', 'N']):
    metrics = {
        'F': float(F),
        'lock': str(lock),
        'N': int(N),
        'valid_runs': len(g),
        'timeouts': len(main_raw[(main_raw.F == F) & (main_raw.lock == lock) & (main_raw.N == N) & (main_raw.status == 'timeout')]),
    }
    for field in ('time_s', 'csw', 'task_clock_ms', 'region_csw', 'region_task_clock_ms', 'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions', 'cache_misses', 'ipc'):
        if field in g.columns:
            col_vals = pd.to_numeric(g[field], errors='coerce').dropna()
            metrics[field] = float(col_vals.median()) if not col_vals.empty else math.nan
        else:
            metrics[field] = math.nan
    metrics['serial_time_s'] = serial_t.get(F, math.nan)
    metrics['speedup'] = metrics['serial_time_s'] / metrics['time_s'] if metrics['time_s'] > 0 else math.nan
    metrics['karp_flatt_e'] = (1 / metrics['speedup'] - 1 / N) / (1 - 1 / N) if 2 <= N <= H and metrics['speedup'] > 0 else math.nan
    metrics['Amdahl_bound'] = 1 / (settings[str(F)]['calibrated_F'] + (1 - settings[str(F)]['calibrated_F']) / min(N, H))
    parts.append(metrics)
s = pd.DataFrame(parts).sort_values(['F', 'lock', 'N'])
s.to_csv(TABLE_OUT / 'derived_summary.csv', index=False)

for F in (0.5, 0.1):
    sub = s[s.F == F]
    nall = sorted(main_raw['N'].unique().astype(int))
    xs = np.linspace(1, max(nall), 250)
    fm = float(settings[str(F)]['calibrated_F'])
    ymax = max(1.3, float(sub['speedup'].max()) * 1.1)
    fig, ax = plt.subplots()
    ax.plot(xs, 1 / (fm + (1 - fm) / np.minimum(xs, H)), color=INK, linestyle='--', linewidth=1.8, label=f'Amdahl (measured F={fm:.3f})')
    for lk in locks:
        g = sub[sub.lock == lk].sort_values('N')
        ax.plot(g.N, g.speedup, marker=MARKERS[lk], color=PALETTE[lk], markersize=6, label=lk)
        missing = main_raw[(main_raw.F == F) & (main_raw.lock == lk) & (main_raw.status == 'timeout')]
        if not missing.empty:
            for n in sorted(missing.N.unique()):
                if not len(g[g.N == n]):
                    ax.annotate(f'{lk} timeout', xy=(n, ymax * 0.92), xytext=(-15, -10), textcoords='offset points', rotation=65, fontsize=7)
    ax.set(xticks=nall, xlabel='Threads (N)', ylabel='Speedup: serial / parallel', title=f'Strong scaling (target F={F}, selected H={H})')
    ax.axvline(H, alpha=0.4, color='gray', linestyle=':')
    ax.legend(ncol=3, fontsize=8, loc='upper center', bbox_to_anchor=(0.5, -0.18), frameon=False)
    save(f'speedup_F{F}', f'Observed speedup for target F={F}, five locks, and calibrated Amdahl curve')

    fig, ax = plt.subplots()
    for lk in locks:
        g = sub[(sub.lock == lk) & (sub.N >= 2) & (sub.N <= H)].sort_values('N')
        if not g.empty:
            ax.plot(g.N, g.karp_flatt_e, marker=MARKERS[lk], color=PALETTE[lk], markersize=6, label=lk)
    ax.axhline(fm, linestyle='--', color=INK, label=f'calibrated F={fm:.3f}')
    ax.set(xlabel='Threads N (2 to H)', ylabel='Karp–Flatt e(N)', title=f'Effective serial fraction (target F={F})')
    ax.legend(fontsize=8, ncol=3)
    save(f'karp_flatt_F{F}', f'Karp–Flatt serial fraction for F={F}, only N between 2 and H')

    hs = sub[sub.N == H][['F', 'lock', 'N', 'time_s', 'serial_time_s', 'speedup', 'karp_flatt_e', 'Amdahl_bound', 'csw', 'task_clock_ms', 'region_csw', 'region_task_clock_ms', 'perf_csw', 'perf_task_clock_ms', 'cycles', 'instructions', 'cache_misses', 'ipc', 'valid_runs', 'timeouts']]
    hs.to_csv(TABLE_OUT / f'H_table_F{F}.csv', index=False)

race = load('race')
if not race.empty:
    for C in (64, 16):
        rsub = race[(race.F == 0.5) & (race.C == C)]
        if rsub.empty:
            continue
        g = numeric_medians(rsub, ['N'], ['total_pct_error', 'hist_pct_error']).sort_values('N')
        xx = np.arange(len(g))
        width = 0.37
        fig, ax = plt.subplots()
        ax.bar(xx - width / 2, g.total_pct_error, width, color=PALETTE['tas'], label='Total counter lost %')
        ax.bar(xx + width / 2, g.hist_pct_error, width, color=PALETTE['ttas'], label='Histogram lost %')
        ax.set(xticks=xx, xticklabels=g.N.astype(int), xlabel='Thread count', ylabel='Lost updates (%)', title=f'Intentionally racy no-lock updates (target F=0.5, C={C})')
        ax.legend()
        save(f'race_losses_C{C}', f'Median percentage lost increments for deliberate race, C={C}')

pet = load('peterson')
if not pet.empty:
    p = pet.copy()
    p['correct'] = ((p.status == 'ok') & (pd.to_numeric(p['ok'], errors='coerce') == 1)).astype(int)
    data = p.groupby('variant')['correct'].sum().reindex(['plain', 'volatile', 'seq_cst']).fillna(0)
    fig, ax = plt.subplots()
    bars = ax.bar(data.index, data.values, color=[PALETTE['tas'], PALETTE['ttas'], PALETTE['backoff']])
    for bar, val in zip(bars, data.values):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 0.13, f'{int(val)}/10', ha='center')
    ax.set(ylim=(0, 11), ylabel='Correct repetitions out of 10', title='Peterson: plain, volatile and seq_cst atomics')
    save('peterson', 'Correct counts for each Peterson implementation across ten stress trials')

fair = good(load('fairness'))
if not fair.empty:
    gs = numeric_medians(fair, ['lock', 'N'], ['jain', 'ratio', 'total', 'csw', 'task_clock_ms'])
    gs.to_csv(TABLE_OUT / 'fairness_medians.csv', index=False)
    fig, ax = plt.subplots()
    xx = np.arange(len(locks))
    width = 0.38
    for i, N in enumerate((H, 2 * H)):
        yy = [float(gs[(gs.lock == l) & (gs.N == N)].jain.iloc[0]) if len(gs[(gs.lock == l) & (gs.N == N)]) else np.nan for l in locks]
        ax.bar(xx + (i - 0.5) * width, yy, width, color=[PALETTE['ttas'], PALETTE['tas']][i], label=f'N={N}')
    ax.set(xticks=xx, xticklabels=locks, ylim=(0, 1.08), ylabel="Jain's fairness index", title='Fairness with N=H and N=2H')
    ax.legend()
    save('fairness', 'Jain fairness indices, five lock algorithms at H and 2H')

    fig, ax = plt.subplots()
    for N in (H, 2 * H):
        g = gs[gs.N == N].set_index('lock').reindex(locks)
        ax.plot(locks, g.ratio, marker=['D', 'o'][list((H, 2 * H)).index(N)], color=[PALETTE['ttas'], PALETTE['tas']][list((H, 2 * H)).index(N)], label=f'N={N}')
    ax.set(ylabel='Max / min acquisitions', xlabel='Lock', title='Per-thread acquisition imbalance')
    ax.legend()
    save('fairness_ratio', 'Acquisition count max/min across the five locks')

pause = good(load('pause'))
if not pause.empty:
    g = numeric_medians(pause, ['pause', 'N'], ['time_s']).sort_values('N')
    fig, ax = plt.subplots()
    for label in ('on', 'off'):
        x = g[g.pause == label]
        ax.plot(x.N, x.time_s, marker=('D' if label == 'on' else 's'), color=(PALETTE['ttas'] if label == 'on' else PALETTE['tas']), label=f'SPIN_HINT {label}')
    ax.set(xticks=[H, 2 * H], xlabel='Threads N', ylabel='Median wall-clock time (s)', title='TTAS with and without PAUSE (target F=0.1)')
    ax.legend()
    save('pause_comparison', 'TTAS pause-on/off wall times at H and 2H')

hand = good(load('handoff'))
if not hand.empty:
    g = numeric_medians(hand, ['placement'], ['ns_per_acquisition', 'ns_per_transition', 'total'])
    fig, ax = plt.subplots()
    ax.bar(g.placement, g.ns_per_acquisition, color=[PALETTE['ttas'], PALETTE['backoff'], PALETTE['ticket']][:len(g)])
    ax.tick_params(axis='x', rotation=20)
    ax.set(ylabel='Nanoseconds / acquisition', title='Ticket lock, 2 threads, W=0, short critical section')
    save('handoff', 'Time per acquisition for available measured CPU placements; not a pure cache latency')
    g.to_csv(TABLE_OUT / 'handoff_medians.csv', index=False)

false = good(load('false_sharing'))
if not false.empty:
    metric_cols = [c for c in ('time_s', 'cache_misses') if c in false.columns]
    g = numeric_medians(false, ['placement', 'N'], metric_cols).sort_values('N')
    fig, ax = plt.subplots()
    xx = sorted(false.N.unique())
    for p in ('packed', 'padded'):
        gg = g[g.placement == p]
        ax.plot(gg.N, gg.time_s, marker=('o' if p == 'packed' else 'D'), color=(PALETTE['tas'] if p == 'packed' else PALETTE['ttas']), label=p)
    ax.set(xticks=xx, xlabel='Threads N', ylabel='Elapsed seconds', title='Independent volatile counters: packed vs padded')
    ax.legend()
    save('false_sharing', 'False-sharing elapsed time: packed vs cache-line-padded counters')
    pivot = g.pivot(index='N', columns='placement', values='time_s')
    if 'packed' in pivot.columns and 'padded' in pivot.columns:
        pivot['packed_over_padded'] = pivot['packed'] / pivot['padded']
    pivot.to_csv(TABLE_OUT / 'false_sharing_medians.csv')

fig, ax = plt.subplots()
g = s[(s.F == 0.1) & (s.N == 1)].set_index('lock').reindex(locks)
iters = settings['0.1']['iters']
values = (g.time_s - serial_t[0.1]) * 1e9 / iters
ax.bar(locks, values, color=[PALETTE[lk] for lk in locks])
ax.set(ylabel='(Locked - serial) / record (ns)', title='Single-thread timing differences (target F=0.1)')
save('uncontended_overhead', 'Estimated extra nanoseconds per one-thread lock/unlock from serial comparison')

fig_index_path = FIG / 'FIGURE_INDEX.md'
with fig_index_path.open('w', encoding='utf-8') as f:
    f.write('# Figures and output tables (measured data only)\n\n')
    f.write('These plots do not assert hardware causation; explanations must use the corresponding raw measurements.\n\n')
    for name, desc in index:
        f.write(f'- `figures/{name}.png`: {desc}\n')
    f.write('\nDerived tables: `data/derived_summary.csv`, `data/H_table_F0.5.csv`, `data/H_table_F0.1.csv`, and available `*_medians.csv`.\n')
print(f'Created {len(index)} plots in {FIG}. Derived tables in {TABLE_OUT}.')
