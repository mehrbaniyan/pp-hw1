#!/usr/bin/env python3
"""Pack only local evidence and runnable source; no old VM figures or reports."""
import json,platform,zipfile
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
metadata=ROOT/'data/metadata.json'
if not metadata.exists():
    raise SystemExit('No run data found. Run make sweep first.')
mode=json.loads(metadata.read_text()).get('mode','UNKNOWN')
name='PP_HW1_MEASURED_RESULTS_'+platform.node().replace(' ','_')+'_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.zip'
out=ROOT/name
include=(ROOT/'data',ROOT/'hardware',ROOT/'figures',ROOT/'analysis',ROOT/'src')
extras=[ROOT/p for p in ('Makefile','PREDICTIONS.md','FIGURE_INDEX.md','AGENT_ANALYSIS.md',
                              'README.md','AGENT_PROMPT.md','ASSIGNMENT_CHECKLIST.md','WORD_STYLE_GUIDE.md','ASSIGNMENT_ORIGINAL.md')]
files=[]
for directory in include:
    if directory.exists():
        files.extend(p for p in directory.rglob('*') if p.is_file() and not p.name.startswith('.')
              and '__pycache__' not in p.parts and p.suffix not in ('.pyc',))
files.extend(p for p in extras if p.is_file())
with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as zipf:
    for p in sorted(set(files)):
        zipf.write(p,arcname=str(p.relative_to(ROOT)))
print(f'Created {out}, mode={mode}, files={len(files)}')
print('Send this ZIP back with the full raw logs. Never send only graphs or summary numbers.')
