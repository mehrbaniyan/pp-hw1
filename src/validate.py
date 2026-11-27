#!/usr/bin/env python3
"""Validate the full rubric without treating intentional races or timeouts as fabrications."""
import argparse,csv,hashlib,json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--data',type=Path,default=ROOT/'data',help='Dataset directory containing metadata.json and CSVs')
parser.add_argument('--out',type=Path,default=None,help='Optional output path for VALIDATION.json (defaults to <data>/VALIDATION.json)')
parser.add_argument('--no-write',action='store_true',help='Validate and print JSON without writing VALIDATION.json')
args=parser.parse_args()
DATA=args.data.resolve()

def read(name):
    p=DATA/(name+'.csv')
    if not p.exists():
        return []
    with p.open(newline='') as f:
        return list(csv.DictReader(f))

def keyrow(r,keys):
    return tuple(str(r.get(k,'')) for k in keys)

def expect(name,keys,expected):
    rows=read(name);seen=[keyrow(r,keys) for r in rows]
    missing=[item for item in expected if item not in seen]
    dup=len(seen)-len(set(seen))
    return dict(actual=len(rows),expected=len(expected),missing=missing,duplicate_rows=dup,complete=(not missing and not dup))

def safe_float(v):
    try:return float(v)
    except (TypeError,ValueError):return math.nan

if not (DATA/'metadata.json').exists():
    raise SystemExit('No data/metadata.json. Run make sweep first.')
meta=json.loads((DATA/'metadata.json').read_text());H=int(meta['H']); Ns=sorted(set((1,2,4,8,H,2*H)))
Fs=('0.5','0.1'); locks=('tas','ttas','backoff','ticket','mutex')
result={'mode':meta.get('mode'),'H':H,'selected_cpu_ids':meta.get('used_cpu_numbers'),'counter_source':meta.get('counter_source')}
result['main']=expect('main',('F','lock','N','run'),[(F,L,str(N),str(rep)) for F in Fs for L in locks for N in Ns for rep in (1,2,3)])
result['serial']=expect('serial',('F','run'),[(F,str(rep)) for F in Fs for rep in (1,2,3)])
result['race']=expect('race',('F','C','N','run'),[(F,str(C),str(N),str(rep)) for F in Fs for C in ((64,16) if F=='0.5' else (64,)) for N in sorted(set((2,4,H))) for rep in (1,2,3)])
result['peterson']=expect('peterson',('variant','run'),[(v,str(rep)) for v in ('plain','volatile','seq_cst') for rep in range(1,11)])
result['fairness']=expect('fairness',('lock','N','run'),[(L,str(N),str(rep)) for L in locks for N in sorted(set((H,2*H))) for rep in (1,2,3)])
result['pause']=expect('pause',('pause','N','run'),[(p,str(N),str(rep)) for p in ('on','off') for N in (H,2*H) for rep in (1,2,3)])
result['false_sharing']=expect('false_sharing',('placement','N','run'),[(p,str(N),str(rep)) for p in ('packed','padded') for N in sorted(set((2,4,H))) for rep in (1,2,3)])
result['handoff']=expect('handoff',('placement','run'),[(p,str(rep)) for p in meta.get('placement_available',['unpinned']) for rep in (1,2,3)])
cal=read('calibration')
result['calibration']=[dict(target=r.get('F_target'),W=r.get('W'),C=r.get('C'),
    measured=safe_float(r.get('F_measured')),
    within_0_05=abs(safe_float(r.get('F_measured'))-safe_float(r.get('F_target')))<=0.05) for r in cal]
result['calibration_pass']=len(cal)==2 and all(r['within_0_05'] for r in result['calibration'])
serial=read('serial')
result['serial_at_least_2s']=len(serial)==6 and all(safe_float(r.get('time_s'))>=2 for r in serial)
main=read('main')
result['main_timeouts']=sum(r.get('status')=='timeout' for r in main)
result['main_non_timeout_failures']=[{k:r.get(k) for k in ('F','lock','N','run','status','ok')} for r in main if r.get('status')!='timeout' and (r.get('status')!='ok' or safe_float(r.get('ok'))!=1)]
result['main_non_timeout_correct']=not result['main_non_timeout_failures']
pet=read('peterson');result['seq_cst_correct_runs']=sum(r.get('variant')=='seq_cst' and r.get('status')=='ok' and safe_float(r.get('ok'))==1 for r in pet)
result['intentional_undefined_behavior']='Plain/volatile Peterson and no-lock are intentionally data-racy; nondeterministic correctness is not a compliance requirement.'
pred=ROOT/'PREDICTIONS.md'
result['predictions_hash_matches']=pred.exists() and hashlib.sha256(pred.read_bytes()).hexdigest()==meta.get('predictions_sha256')
result['per_run_logs']=len(list((DATA/'perf').glob('*.txt')))
result['assembly_exists']=(ROOT/'analysis/benchmark.s').exists()
result['perf_events']=meta.get('perf_events',[])
result['pinned_handoff_mismatches']=[{k:r.get(k) for k in ('placement','cpu0','cpu1','observed_cpu0','observed_cpu1','run')} for r in read('handoff') if r.get('placement')!='unpinned' and r.get('status')=='ok' and (r.get('cpu0')!=r.get('observed_cpu0') or r.get('cpu1')!=r.get('observed_cpu1'))]
required=('main','serial','race','peterson','fairness','pause','false_sharing','handoff')
result['core_checks_pass']=bool(meta.get('mode')=='FULL' and all(result[n]['complete'] for n in required)
    and result['calibration_pass'] and result['serial_at_least_2s'] and result['main_non_timeout_correct']
    and result['seq_cst_correct_runs']==10 and result['predictions_hash_matches']
    and not result['pinned_handoff_mismatches'])
result['review_manually']=[
  'Check whether selected CPU IDs are all verified P-core hardware threads on a hybrid CPU',
  'Check physical SMT/socket topology and justify unavailable placements',
  'Check perf availability, task-clock/context-switch interpretation and raw event values',
  'Explain each result using measured evidence: I saw / because / checked by',
  'Review compiler assembly, oral defense, prediction timing and source code',
  'Time-out rows count as recorded findings, not missing performance estimates',
]
val_out = args.out.resolve() if args.out else (DATA/'VALIDATION.json')
if not args.no_write:
    val_out.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
