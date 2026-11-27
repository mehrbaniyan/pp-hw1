#!/usr/bin/env python3
"""Plot archived diagnostics only; no benchmark execution. Run from any directory."""
from pathlib import Path
import csv,re,statistics as st, zipfile, io, argparse
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from collections import defaultdict
p=argparse.ArgumentParser();p.add_argument('--raw',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
rows=[]
for z in sorted(a.raw.glob('*.zip')):
    with zipfile.ZipFile(z) as f:
        for n in f.namelist():
            if n.endswith('/summary.csv'): rows.extend(csv.DictReader(io.StringIO(f.read(n).decode())))
if not rows:
    for f in a.raw.glob('*/summary.csv'): rows.extend(csv.DictReader(f.open()))
g=defaultdict(list)
for r in rows:
    if r['record_type']!='TRACE_SUMMARY': g[re.sub(r'_r\d+$','',r['label'])].append(r)
def vals(k,fn): return [fn(r) for r in g[k]]
def num(k,f):return vals(k,lambda r:float(r[f]))
def med(k,f):return st.median(num(k,f))
def stat(k,fn):
    v=vals(k,fn);return st.median(v),min(v),max(v)
# Every derived value used for figures is written to a CSV with its run label.
derived=[]
def measure(k,fn,metric):
    m,lo,hi=stat(k,fn);derived.append([k,metric,len(g[k]),m,lo,hi]);return m,lo,hi
INK='#272E33';MUTED='#627079';RULE='#DFD9D0';palette=['#8E4051','#247779','#A16C20','#554E79','#566B45']
plt.rcParams.update({'font.family':'serif','font.serif':['Times New Roman','Tinos','Liberation Serif','DejaVu Serif'],'font.size':11,'axes.titlesize':13,'axes.titleweight':'semibold','axes.labelsize':11,'legend.fontsize':9,'text.color':INK,'axes.labelcolor':INK,'axes.edgecolor':MUTED,'xtick.color':INK,'ytick.color':INK,'axes.spines.top':False,'axes.spines.right':False,'figure.figsize':(8.4,4.4),'savefig.facecolor':'white','grid.color':RULE,'grid.linewidth':.8,'svg.fonttype':'none'})
def save(fig,name):
    fig.tight_layout(pad=1.3);fig.savefig(a.out/(name+'.png'),dpi=220,bbox_inches='tight');fig.savefig(a.out/(name+'.svg'),bbox_inches='tight');plt.close(fig)
def bars(keys,labels,fn,metric,title,ylabel,filename,colors=None):
    data=np.array([measure(k,fn,metric) for k in keys]);fig,ax=plt.subplots();x=np.arange(len(keys));m,lo,hi=data.T
    ax.bar(x,m,width=.18 if len(keys)==2 else .24,color=colors or palette[1],yerr=[m-lo,hi-m],capsize=4,error_kw={'ecolor':INK,'lw':1});ax.set(xticks=x,xticklabels=labels,title=title,ylabel=ylabel);ax.set_axisbelow(True);ax.grid(axis='y',alpha=.8);ax.set_xlim(-.65,len(keys)-.35);ax.set_ylim(0,max(hi)*1.18);save(fig,filename)
# race control, fixed C variants
fig,ax=plt.subplots();x=np.array([2,4,8]);
for i,(prefix,c,label) in enumerate([('original',64,'C = 64'),('original',16,'C = 16'),('atomic_total',64,'Atomic total, C = 64')]):
    data=np.array([measure(f'E1/{prefix}_C{c}_N{n}',lambda r:100*(1-float(r['total'])/float(r['expected_total'])),'total_error_pct') for n in x]);m,lo,hi=data.T;ax.errorbar(x,m,yerr=[m-lo,hi-m],color=palette[i],marker='o',capsize=4,label=label)
ax.set(xticks=x,xlabel='Threads (N)',ylabel='Lost total updates (%)',title='Race control: atomic increment versus original');ax.set_ylim(bottom=-2);ax.grid(axis='y');ax.legend(frameon=False);save(fig,'diag_race')
# Peterson pass and timeout counts from summary + runs statuses: timeout rows absent in summary
keys=['original_plain','original_volatile','nopause_plain','nopause_volatile','fence_volatile','original_seq_cst','nopause_seq_cst'];labels=['Plain\nPAUSE','Volatile\nPAUSE','Plain\nno PAUSE','Volatile\nno PAUSE','Volatile\n+ fence','seq_cst\nPAUSE','seq_cst\nno PAUSE'];ok=[sum(int(r['ok']) for r in g['E2/'+k]) for k in keys];timeouts=[10-len(g['E2/'+k]) for k in keys];wrong=[10-o-t for o,t in zip(ok,timeouts)];fig,ax=plt.subplots();x=np.arange(7);ax.bar(x,ok,width=.26,color=palette[4],label='Correct');ax.bar(x,wrong,bottom=ok,width=.26,color=palette[0],label='Incorrect');ax.bar(x,timeouts,bottom=np.array(ok)+wrong,width=.26,color='#9A9A9A',label='Timeout');ax.set(xticks=x,xticklabels=labels,yticks=[0,2,4,6,8,10],ylabel='Trials',title='Peterson diagnostic: correctness and timeout');ax.legend(ncol=3,frameon=False);ax.set_ylim(0,11.5);ax.grid(axis='y');ax.set_axisbelow(True);save(fig,'diag_peterson')
for k,o,w,t in zip(keys,ok,wrong,timeouts):derived.extend([[f'E2/{k}',metric,10,v,v,v] for metric,v in [('correct_trials',o),('incorrect_trials',w),('timeout_trials',t)]])
bars(['E3/cost_'+k for k in ['serial','tas','ttas','backoff','ticket','mutex','ticket_store']],['No lock','TAS','TTAS','Backoff','Ticket','Mutex','Ticket\nstore'],lambda r:float(r['ns_pair']),'ns_iteration','Isolated one-thread cost','ns / iteration','diag_cost',['#A1A1A1',*palette,palette[3]])
# E7 aggregate task clock comparison
locks=['tas','ttas','backoff','ticket','mutex'];fig,ax=plt.subplots();x=np.arange(5)
for i,(prefix,label) in enumerate([('fair_trace','Normal'),('holder_delay','Holder delayed')]):
    data=np.array([measure(f'E7/{prefix}_{k}_N16',lambda r:float(r['total']),'acquisitions') for k in locks]);m,lo,hi=data.T;ax.bar(x+(i-.5)*.3,m,width=.17,label=label,color=[palette[1],palette[0]][i],yerr=[m-lo,hi-m],capsize=3,error_kw={'lw':.8})
ax.set(xticks=x,xticklabels=[s.upper() if s in ['tas','ttas'] else s.capitalize() for s in locks],ylabel='Acquisitions in ~1 s',title='Oversubscription: controlled lock-holder delay');ax.set_yscale('log');ax.grid(axis='y');ax.set_axisbelow(True);ax.legend(frameon=False);save(fig,'diag_holder')
bars(['E9/compute_0,2,4,6','E9/compute_0,1,2,3,4,5,6,7'],['4 threads','8 threads'],lambda r:float(r['throughput'])/1e6,'million_records_s','Private-only scaling (fixed work)','Million records / s','diag_private',[palette[1],palette[3]])
bars(['E10/handoff_'+k for k in ['0,1','0,2','0,4','0,6','unpinned']],['(0,1)','(0,2)','(0,4)','(0,6)','Unpinned'],lambda r:1e9*float(r['time_s'])/float(r['total']),'ns_acquisition','Ticket hand-off on logical CPU pairs','ns / acquisition','diag_handoff',[palette[0],palette[1],palette[1],palette[1],palette[3]])
# E11 actual layout: hist 8 aligned lines, then S.total and S.max_score, then lock line. Byte offsets recorded in layout.txt.
fig,ax=plt.subplots(figsize=(8.4,3.6));ax.set_xlim(-.1,8.1);ax.set_ylim(-.50,3.15);ax.axis('off');ax.text(0,2.96,'Histogram: eight 64-byte cache lines (512 bytes)',weight='semibold')
for i in range(8):
    ax.add_patch(Rectangle((i,2.12),.95,.60,facecolor=palette[1],edgecolor='white'));ax.text(i+.475,2.42,f'L{i}',ha='center',va='center',color='white')
ax.text(0,1.88,'L8: shared total and maximum (64 bytes)',weight='semibold');ax.add_patch(Rectangle((0,1.08),8,.59,facecolor='#eeeae3',edgecolor=MUTED));
for i,(label,color) in enumerate([('total',palette[0]),('max',palette[2])]):
    ax.add_patch(Rectangle((i,1.08),1,.59,facecolor=color,edgecolor='white'));ax.text(i+.5,1.375,label,ha='center',va='center',color='white')
ax.text(5,1.375,'Remaining bytes / gap',ha='center',va='center');ax.text(0,.82,'L9: lock structure (separate cache line; slots shown)',weight='semibold');ax.add_patch(Rectangle((0,.04),8,.59,facecolor='#eeeae3',edgecolor=MUTED))
for i,label in enumerate(['0','4','8','12']):
    ax.add_patch(Rectangle((i*.5,.04),.5,.59,facecolor=palette[3],edgecolor='white'));ax.text(i*.5+.25,.335,label,ha='center',va='center',color='white',fontsize=9)
ax.text(0,-.16,'Byte offsets: TAS 0; TTAS 4; next_ticket 8; serving 12; mutex 16',fontsize=10)
ax.add_patch(Rectangle((2,.04),5,.59,facecolor=palette[4],edgecolor='white'));ax.text(4.5,.335,'pthread mutex',ha='center',va='center',color='white');save(fig,'diag_layout')
with (a.out/'diagnostic_figure_values.csv').open('w',newline='') as f:
    w=csv.writer(f);w.writerow(['label','metric','n','median','min','max']);w.writerows(derived)
