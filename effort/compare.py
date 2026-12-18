"""Compare one matched pair through the first successful independent check."""
import json
from pathlib import Path
from .__main__ import summarize,events
import argparse

def details(seq):
    if not seq or seq[0]['type']!='start':raise ValueError('missing start')
    out=summarize(seq)
    edits=[];actions=[];pending=False;prior=seq[0]['ns']
    for e in seq[1:]:
        if e['ns']<prior:raise ValueError('clock went backwards')
        prior=e['ns']
        if e['type']=='checkpoint':edits.append(e)
        if e['type']=='run':
            if pending:raise ValueError('incomplete process')
            pending=True;actions.append(e['action'])
        if e['type']=='end':
            if not pending or actions[-1]!=e['action']:raise ValueError('unmatched end')
            pending=False
            if e['action']=='check' and e['code']==0:break
    if pending:raise ValueError('incomplete process')
    out['checks_failed']=out['checks']-int(out['passed'])
    out['final_ast_nodes']=edits[-1]['nodes'] if edits else None
    out['units']='tokens' if all(e['unit']=='tokens' for e in edits) else 'mixed'
    out['edit_process_trace']=[dict(event=e['type'],phase=e.get('phase'),code=e.get('code')) for e in seq if e['ns']<=prior]
    return out

def compare(a,b):
    for k in ['task','criterion','baseline','source']:
        if a[0][k]!=b[0][k]:raise ValueError('pair differs in '+k)
    A=details(a);B=details(b)
    if A['condition']==B['condition']:raise ValueError('label the two conditions separately')
    complete=A['passed'] and B['passed']
    fields=['elapsed_s','process_s','unclassified_s','external_excluded_s','observed_edit_intervals','checks_failed']
    if A['units']==B['units']=='tokens':fields+=['added','removed','final_ast_nodes']
    return dict(first=A,second=B,first_minus_second={k:round(A[k]-B[k],4) for k in fields if A[k] is not None and B[k] is not None} if complete else None,
                warning='Descriptive only. Unclassified includes model, dispatch, network and idle time. A failed or unfinished arm has no paired delta.')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('first',type=Path);p.add_argument('second',type=Path)
    v=p.parse_args()
    print(json.dumps(compare(events(v.first),events(v.second)),ensure_ascii=False,indent=2))
