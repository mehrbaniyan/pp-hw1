#!/usr/bin/env python3
"""Data-only plots and tables. Never inserts unsupported analysis into a final report."""
from pathlib import Path
import json,math,argparse
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

parser=argparse.ArgumentParser(description='Render archived main-sweep data only; no benchmark execution.')
parser.add_argument('--raw',type=Path,required=True,help='Extracted original result archive directory')
parser.add_argument('--out',type=Path,required=True,help='Separate output directory for presentation plots')
a=parser.parse_args();ROOT=a.raw.resolve();DATA=ROOT/'data';FIG=a.out.resolve();FIG.mkdir(parents=True,exist_ok=True)
if FIG == (ROOT/'figures').resolve() or FIG == DATA.resolve(): raise SystemExit('Choose a separate output directory to preserve archive files.')
meta=json.loads((DATA/'metadata.json').read_text());H=int(meta['H'])
settings=json.loads((DATA/'settings.json').read_text())
locks=['tas','ttas','backoff','ticket','mutex']
# Original, restrained academic visual language rather than Matplotlib's default cycle.
# Prefer Times New Roman on machines where it is installed; Tinos is metric-compatible
# when Times New Roman is unavailable in a Linux environment.
PALETTE={'tas':'#8E4051','ttas':'#247779','backoff':'#A16C20','ticket':'#554E79','mutex':'#566B45'}
MARKERS={'tas':'o','ttas':'s','backoff':'D','ticket':'^','mutex':'P'}
INK='#272E33'; MUTED='#627079'; RULE='#DFD9D0'; CANVAS='#FFFFFF'
plt.rcParams.update({'font.family':'serif',
                     'font.serif':['Times New Roman','Tinos','Liberation Serif','DejaVu Serif'],
                     'font.size':11,'axes.titlesize':13,'axes.titleweight':'semibold',
                     'axes.labelsize':11,'legend.fontsize':9,'text.color':INK,
                     'axes.labelcolor':INK,'axes.edgecolor':MUTED,
                     'xtick.color':INK,'ytick.color':INK,'figure.facecolor':'#FFFFFF',
                     'axes.facecolor':'#FFFFFF','axes.spines.top':False,
                     'axes.spines.right':False,'figure.figsize':(8.4,4.9),
                     'savefig.facecolor':'#FFFFFF','lines.linewidth':2.15,
                     'grid.color':RULE,'grid.linewidth':.8})
index=[]

def load(name):
    p=DATA/(name+'.csv')
    return pd.read_csv(p) if p.exists() else pd.DataFrame()

def good(df):
    if df.empty:return df
    x=df.copy()
    if 'status' in x.columns:x=x[x.status=='ok']
    if 'ok' in x.columns:x=x[pd.to_numeric(x['ok'],errors='coerce')==1]
    return x

def save(name,description):
    plt.grid(axis='y',alpha=.78);plt.tight_layout(pad=1.4);plt.savefig(FIG/(name+'.png'),dpi=220,bbox_inches='tight');plt.close()
    index.append((name,description))

def fmt(x,places=3):
    return 'N/A' if x is None or pd.isna(x) else f'{float(x):.{places}f}'

serial=good(load('serial'));main_raw=load('main');main=good(main_raw)
if serial.empty or main.empty:
    raise SystemExit('Need data/serial.csv and data/main.csv first. Run make sweep.')
serial_t=serial.groupby('F').time_s.median().to_dict()
parts=[]
for (F,lock,N),g in main.groupby(['F','lock','N']):
    metrics={'F':float(F),'lock':str(lock),'N':int(N),'valid_runs':len(g),
        'timeouts':len(main_raw[(main_raw.F==F)&(main_raw.lock==lock)&(main_raw.N==N)&(main_raw.status=='timeout')])}
    for field in ('time_s','csw','task_clock_ms','region_csw','region_task_clock_ms','perf_csw','perf_task_clock_ms','cycles','instructions','cache_misses','ipc'):
        metrics[field]=(pd.to_numeric(g[field],errors='coerce').dropna().median() if not pd.to_numeric(g[field],errors='coerce').dropna().empty else math.nan) if field in g.columns else math.nan
    metrics['serial_time_s']=serial_t.get(F,math.nan)
    metrics['speedup']=metrics['serial_time_s']/metrics['time_s'] if metrics['time_s']>0 else math.nan
    metrics['karp_flatt_e']=(1/metrics['speedup']-1/N)/(1-1/N) if 2<=N<=H and metrics['speedup']>0 else math.nan
    metrics['Amdahl_bound']=1/(settings[str(F)]['calibrated_F']+(1-settings[str(F)]['calibrated_F'])/min(N,H))
    parts.append(metrics)
s=pd.DataFrame(parts).sort_values(['F','lock','N'])
s.to_csv(FIG/'derived_summary.csv',index=False)
for F in (.5,.1):
    sub=s[s.F==F]
    nall=sorted(main_raw['N'].unique().astype(int))
    xs=np.linspace(1,max(nall),250); fm=float(settings[str(F)]['calibrated_F'])
    ymax=max(1.3,float(sub['speedup'].max())*1.1)
    fig,ax=plt.subplots();ax.plot(xs,1/(fm+(1-fm)/np.minimum(xs,H)),color=INK,linestyle='--',linewidth=1.8,label=f'Amdahl (measured F={fm:.3f})')
    for lk in locks:
        g=sub[sub.lock==lk].sort_values('N')
        ax.plot(g.N,g.speedup,marker=MARKERS[lk],color=PALETTE[lk],markersize=6,label=lk)
        missing=main_raw[(main_raw.F==F)&(main_raw.lock==lk)&(main_raw.status=='timeout')]
        if not missing.empty:
            for n in sorted(missing.N.unique()):
                if not len(g[g.N==n]):
                    ax.annotate(f'{lk} timeout',xy=(n,ymax*.92),xytext=(-15,-10),textcoords='offset points',rotation=65,fontsize=7)
    ax.set(xticks=nall,xlabel='Threads (N)',ylabel='Speedup: serial / parallel',
        title=f'Strong scaling (target F={F}, selected H={H})')
    ax.axvline(H,alpha=.4,color='gray',linestyle=':');ax.legend(ncol=3,fontsize=8,loc='upper center',bbox_to_anchor=(.5,-.18),frameon=False)
    save(f'speedup_F{F}',f'Observed speedup for target F={F}, five locks, and calibrated Amdahl curve')

    fig,ax=plt.subplots()
    for lk in locks:
        g=sub[(sub.lock==lk)&(sub.N>=2)&(sub.N<=H)].sort_values('N')
        if not g.empty: ax.plot(g.N,g.karp_flatt_e,marker=MARKERS[lk],color=PALETTE[lk],markersize=6,label=lk)
    ax.axhline(fm,linestyle='--',color=INK,label=f'calibrated F={fm:.3f}')
    ax.set(xlabel='Threads N (2 to H)',ylabel='Karp–Flatt e(N)',title=f'Effective serial fraction (target F={F})')
    ax.legend(fontsize=8,ncol=3)
    save(f'karp_flatt_F{F}',f'Karp–Flatt serial fraction for F={F}, only N between 2 and H')

    hs=sub[sub.N==H][['F','lock','N','time_s','serial_time_s','speedup','karp_flatt_e','Amdahl_bound','csw','task_clock_ms','region_csw','region_task_clock_ms','perf_csw','perf_task_clock_ms','cycles','instructions','cache_misses','ipc','valid_runs','timeouts']]
    hs.to_csv(FIG/(f'H_table_F{F}.csv'),index=False)

race=load('race')
if not race.empty:
    for C in (64,16):
        g=race[(race.F==.5)&(race.C==C)].groupby('N',as_index=False)[['total_pct_error','hist_pct_error']].median()
        if g.empty:continue
        xx=np.arange(len(g));width=.16;fig,ax=plt.subplots()
        ax.bar(xx-.12,g.total_pct_error,width,color=PALETTE['tas'],label='Total counter lost %')
        ax.bar(xx+.12,g.hist_pct_error,width,color=PALETTE['ttas'],label='Histogram lost %')
        ax.set(xticks=xx,xticklabels=g.N.astype(int),xlabel='Thread count',ylabel='Lost updates (%)',
               title=f'Intentionally racy no-lock updates (target F=0.5, C={C})')
        ax.legend()
        save(f'race_losses_C{C}',f'Median percentage lost increments for deliberate race, C={C}')

pet=load('peterson')
if not pet.empty:
    p=pet.copy();p['correct']=((p.status=='ok')&(p.ok==1)).astype(int)
    data=p.groupby('variant')['correct'].sum().reindex(['plain','volatile','seq_cst']).fillna(0)
    fig,ax=plt.subplots();bars=ax.bar(data.index,data.values,width=.25,color=[PALETTE['tas'],PALETTE['ttas'],PALETTE['backoff']])
    for bar,val in zip(bars,data.values):ax.text(bar.get_x()+bar.get_width()/2,val+.13,f'{int(val)}/10',ha='center')
    ax.set(ylim=(0,11),ylabel='Correct repetitions out of 10',title='Peterson: plain, volatile and seq_cst atomics')
    save('peterson', 'Correct counts for each Peterson implementation across ten stress trials')

fair=good(load('fairness'))
if not fair.empty:
    gs=fair.groupby(['lock','N'],as_index=False)[['jain','ratio','total','csw','task_clock_ms']].median()
    gs.to_csv(FIG/'fairness_medians.csv',index=False)
    fig,ax=plt.subplots();xx=np.arange(len(locks));width=.17
    for i,N in enumerate((H,2*H)):
        yy=[float(gs[(gs.lock==l)&(gs.N==N)].jain.iloc[0]) if len(gs[(gs.lock==l)&(gs.N==N)]) else np.nan for l in locks]
        ax.bar(xx+(i-.5)*.24,yy,width,color=[PALETTE['ttas'],PALETTE['tas']][i],label=f'N={N}')
    ax.set(xticks=xx,xticklabels=locks,ylim=(0,1.08),ylabel="Jain's fairness index",
           title='Fairness with N=H and N=2H');ax.legend()
    save('fairness','Jain fairness indices, five lock algorithms at H and 2H')
    fig,ax=plt.subplots()
    for N in (H,2*H):
        g=gs[gs.N==N].set_index('lock').reindex(locks)
        ax.plot(locks,g.ratio,marker=['D','o'][list((H,2*H)).index(N)],color=[PALETTE['ttas'],PALETTE['tas']][list((H,2*H)).index(N)],label=f'N={N}')
    ax.set(ylabel='Max / min acquisitions',xlabel='Lock',title='Per-thread acquisition imbalance')
    ax.legend()
    save('fairness_ratio','Acquisition count max/min across the five locks')

pause=good(load('pause'))
if not pause.empty:
    g=pause.groupby(['pause','N'],as_index=False).time_s.median()
    fig,ax=plt.subplots()
    for label in ('on','off'):
        x=g[g.pause==label]
        ax.plot(x.N,x.time_s,marker=('D' if label=='on' else 's'),color=(PALETTE['ttas'] if label=='on' else PALETTE['tas']),label=f'SPIN_HINT {label}')
    ax.set(xticks=[H,2*H],xlabel='Threads N',ylabel='Median wall-clock time (s)',
        title='TTAS with and without PAUSE (target F=0.1)');ax.legend()
    save('pause_comparison','TTAS pause-on/off wall times at H and 2H')

hand=good(load('handoff'))
if not hand.empty:
    g=hand.groupby('placement',as_index=False)[['ns_per_acquisition','ns_per_transition','total']].median()
    fig,ax=plt.subplots();ax.bar(g.placement,g.ns_per_acquisition,width=.25,color=[PALETTE['ttas'],PALETTE['backoff'],PALETTE['ticket']][:len(g)])
    ax.tick_params(axis='x',rotation=20)
    ax.set(ylabel='Nanoseconds / acquisition',title='Ticket lock, 2 threads, W=0, short critical section')
    save('handoff','Time per acquisition for available measured CPU placements; not a pure cache latency')
    g.to_csv(FIG/'handoff_medians.csv',index=False)

false=good(load('false_sharing'))
if not false.empty:
    g=false.groupby(['placement','N'],as_index=False)[[c for c in ('time_s','cache_misses') if c in false.columns]].median()
    fig,ax=plt.subplots();xx=sorted(false.N.unique())
    for p in ('packed','padded'):
        gg=g[g.placement==p]
        ax.plot(gg.N,gg.time_s,marker=('o' if p=='packed' else 'D'),color=(PALETTE['tas'] if p=='packed' else PALETTE['ttas']),label=p)
    ax.set(xticks=xx,xlabel='Threads N',ylabel='Elapsed seconds',title='Independent volatile counters: packed vs padded')
    ax.legend();save('false_sharing','False-sharing elapsed time: packed vs cache-line-padded counters')
    pivot=g.pivot(index='N',columns='placement',values='time_s')
    pivot['packed_over_padded']=pivot['packed']/pivot['padded']
    pivot.to_csv(FIG/'false_sharing_medians.csv')

# Uncontended one-thread acquisition overhead, subtracting the true serial reference.
fig,ax=plt.subplots();g=s[(s.F==.1)&(s.N==1)].set_index('lock').reindex(locks)
iters=settings['0.1']['iters'];values=(g.time_s-serial_t[.1])*1e9/iters
ax.bar(locks,values,width=.25,color=[PALETTE[lk] for lk in locks])
ax.set(ylabel='(Locked - serial) / record (ns)',title='Single-thread timing differences (target F=0.1)')
save('uncontended_overhead','Estimated extra nanoseconds per one-thread lock/unlock from serial comparison')

# Calibration candidate data from archived per-run logs, not just selected W.
import re
rows=[]
for path in sorted((DATA/'perf').glob('calib_F*_W*_r*.txt')):
    match=re.fullmatch(r'calib_F([0-9.]+)_W(\d+)_r(\d+)\.txt',path.name)
    result=re.search(r'^RESULT mode=calibrate .*?F_measured=([0-9.]+)',path.read_text(),re.M)
    if match and result:
        rows.append(dict(F=float(match[1]),W=int(match[2]),run=int(match[3]),measured=float(result[1]),log=path.name))
cal=pd.DataFrame(rows)
if not cal.empty:
    cal.to_csv(FIG/'calibration_candidates.csv',index=False)
    fig,axs=plt.subplots(1,2,figsize=(8.4,3.5),sharey=True)
    for ax,F in zip(axs,(.5,.1)):
        g=cal[cal.F==F].groupby('W').measured.agg(['median','min','max'])
        ax.errorbar(g.index,g['median'],yerr=[g['median']-g['min'],g['max']-g['median']],marker='o',capsize=3,color=PALETTE['ttas'])
        ax.axhline(F,color=PALETTE['tas'],ls='--',label='Target')
        w=int(settings[str(F)]['W']); ax.scatter([w],[g.loc[w,'median']],marker='D',s=52,color=PALETTE['backoff'],zorder=4,label='Selected W')
        ax.set(title=f'Target F = {F}',xlabel='Private repetitions W');ax.grid(axis='y',alpha=.65);ax.legend(frameon=False)
    axs[0].set_ylabel('Measured F');save('calibration_candidates','Measured integer-W candidates, median and min/max')

with (FIG/'FIGURE_INDEX.md').open('w') as f:
    f.write('# Figures and output tables (measured data only)\n\n')
    f.write('These plots do not assert hardware causation; explanations must use the corresponding raw measurements.\n\n')
    for name,desc in index:
        f.write(f'- `figures/{name}.png`: {desc}\n')
    f.write('\nDerived tables: `data/derived_summary.csv`, `data/H_table_F0.5.csv`, `data/H_table_F0.1.csv`, and available `*_medians.csv`.\n')
print(f'Created {len(index)} plots. Derived tables in the presentation output directory.')
