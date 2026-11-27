#!/usr/bin/env python3
"""Generate verification figures from the original main sweep and recorded follow-up ZIP only."""
import argparse, io, zipfile
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def main():
 p=argparse.ArgumentParser();p.add_argument('--main',type=Path,required=True,help='Main sweep directory');p.add_argument('--raw',type=Path,required=True,help='Original compliance ZIP');p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
 with zipfile.ZipFile(a.raw) as z:
  def read(name):
   matches=[n for n in z.namelist() if n.rsplit('/',1)[-1]==name];assert len(matches)==1,(name,matches);return pd.read_csv(io.BytesIO(z.read(matches[0])))
  r=read('race.csv');pet=read('peterson.csv')
 old=pd.read_csv(a.main/'data/race.csv');op=pd.read_csv(a.main/'data/peterson.csv')
 # use actual totals, not pre-rounded values
 for d in [old,r]:
  d['loss']=100*(1-d['actual_total']/d['expected_total'])
 plt.rcParams.update({'font.family':'serif','font.serif':['Times New Roman','Tinos','Liberation Serif'],'font.size':10,'axes.titlesize':11,'axes.titleweight':'semibold','axes.labelsize':10,'legend.fontsize':9,'text.color':'#272E33','axes.labelcolor':'#272E33','axes.edgecolor':'#627079','axes.spines.top':False,'axes.spines.right':False,'grid.color':'#DFD9D0','grid.linewidth':.8,'svg.fonttype':'none','savefig.facecolor':'white'})
 colors=['#8E4051','#247779']; ns=[2,4,8]; x=np.arange(3); vals=[]
 fig,axs=plt.subplots(1,3,figsize=(8.4,3.0),sharey=True)
 for ax,(f,c) in zip(axs,[(.5,64),(.5,16),(.1,64)]):
  for j,(label,d) in enumerate([('Main sweep',old),('Protocol follow-up',r)]):
   g=d[(d.F==f)&(d.C==c)].groupby('N').loss.agg(['median','min','max']).reindex(ns);m,l,h=g['median'].values,g['min'].values,g['max'].values
   assert not np.isnan(m).any();ax.bar(x+(.13 if j else -.13),m,width=.23,color=colors[j],label=label,yerr=[m-l,h-m],capsize=2,error_kw={'lw':.8,'ecolor':'#272E33'});vals.extend([['race',label,f,c,n,mm,ll,hh] for n,mm,ll,hh in zip(ns,m,l,h)])
  ax.set_title(f'F = {f}, C = {c}');ax.set(xticks=x,xticklabels=ns,xlabel='Threads (N)',ylim=(0,65));ax.grid(axis='y');ax.set_axisbelow(True)
 axs[0].set_ylabel('Lost total updates (%)');fig.legend(*axs[0].get_legend_handles_labels(),loc='upper center',ncol=2,frameon=False,bbox_to_anchor=(.5,1));fig.tight_layout(rect=(0,0,1,.88));save(fig,a.out/'verification_race')
 fig,ax=plt.subplots(figsize=(6.5,2.7));variants=['plain','volatile','seq_cst']; x=np.arange(3)
 for j,(label,d) in enumerate([('Main sweep',op),('Protocol follow-up',pet)]):
  counts=[int((d.loc[d.variant==v,'ok']==1).sum()) for v in variants];bars=ax.bar(x+(.13 if j else -.13),counts,width=.23,color=colors[j],label=label);ax.bar_label(bars,labels=[f'{n}/10' for n in counts],padding=2,fontsize=9);vals.extend([['peterson',label,'','',v,n,n,n] for v,n in zip(variants,counts)])
 ax.set(xticks=x,xticklabels=['Plain','Volatile','C11 seq_cst'],yticks=range(0,11,2),ylim=(0,12),ylabel='Correct trials (out of 10)');ax.grid(axis='y');ax.set_axisbelow(True);ax.legend(loc='upper left',frameon=False,ncol=2);fig.tight_layout();save(fig,a.out/'verification_peterson')
 pd.DataFrame(vals,columns=['experiment','session','F','C','N_or_variant','median_or_count','min','max']).to_csv(a.out/'verification_figure_values.csv',index=False)

def save(fig,path):
 fig.savefig(path.with_suffix('.png'),dpi=220,bbox_inches='tight');fig.savefig(path.with_suffix('.svg'),bbox_inches='tight');plt.close(fig)
if __name__=='__main__':main()
