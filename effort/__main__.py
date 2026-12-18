"""A single-agent, single-workspace activity ledger. Never evaluates submitted Python itself."""
import argparse,ast,difflib,hashlib,io,json,os,subprocess,sys,time,tokenize
from pathlib import Path
def sha(data):return hashlib.sha256(data).hexdigest()
def emit(p,event):
    with p.open('a',encoding='utf8') as f:f.write(json.dumps(event,ensure_ascii=False)+'\n')
def events(p):return [json.loads(x) for x in p.read_text('utf8').splitlines() if x.strip()]
def source(paths):
    d={}
    for p in paths:
        if not p.is_file():continue
        raw=p.read_bytes()
        if len(raw)>2_000_000:raise ValueError('source file too large')
        vals=[]; nodes=0;status='parsed'
        try:
            src=raw.decode('utf-8-sig')
            nodes=sum(1 for _ in ast.walk(ast.parse(src)))
            vals=[t.string for t in tokenize.generate_tokens(io.StringIO(src).readline) if t.type not in (tokenize.ENDMARKER,tokenize.INDENT,tokenize.DEDENT,tokenize.COMMENT,tokenize.NL,tokenize.NEWLINE)]
        except (SyntaxError,tokenize.TokenError,UnicodeError):
            vals=raw.splitlines();status='lines-fallback'
        d[p.as_posix()]=dict(sha=sha(raw),nodes=nodes,unit=status,seq=[sha(t.encode() if isinstance(t,str) else t)[:16] for t in vals])
    return d
def changes(a,b):
    plus=minus=0;edit=0
    for name in a.keys()|b.keys():
        x=a.get(name,{});y=b.get(name,{})
        if x.get('sha')==y.get('sha'):continue
        edit+=1
        for op,i,j,u,v in difflib.SequenceMatcher(None,x.get('seq',[]),y.get('seq',[]),autojunk=False).get_opcodes():
            if op!='equal':plus+=v-u;minus+=j-i
    return dict(changed_files=edit,added=plus,removed=minus,nodes=sum(f['nodes'] for f in b.values()),unit='tokens' if all(f['unit']=='parsed' for f in [*a.values(),*b.values()]) else 'mixed')
def summarize(items):
    if not items or items[0]['type']!='start':raise ValueError('start missing')
    cfg=items[0];start=cfg['ns'];last=start;wait=system=actions=edits=added=removed=checks=0;passes=False
    stages={};phase='orient';outside=False
    for e in items[1:]:
        t=e['ns']
        if t<last:raise ValueError('ledger not monotone')
        if outside:wait+=t-last
        else:stages[phase]=stages.get(phase,0)+t-last
        last=t;ty=e['type']
        if ty=='pause':outside=True
        elif ty=='resume':outside=False
        elif ty=='mark':phase=e['phase'];actions+=1
        elif ty=='checkpoint':
            actions+=1
            if e['changed_files']:edits+=1
            added+=e['added'];removed+=e['removed']
        elif ty=='end':
            elapsed=e['duration_ns']
            if elapsed<0 or elapsed>t-start:raise ValueError('invalid duration')
            system+=elapsed
            if e['action']=='check':
                checks+=1
                if e['code']==0:passes=True;break
        elif ty=='run':actions+=1;phase=e['phase']
    def s(n):return round(n/1e9,4)
    return dict(task=cfg['task'],condition=cfg['condition'],criterion=cfg['criterion'],passed=passes,elapsed_s=s(last-start),external_excluded_s=s(wait),process_s=s(system),unclassified_s=s(last-start-wait-system),actions=actions,observed_edit_intervals=edits,added=added,removed=removed,checks=checks,phases_s={k:s(v) for k,v in stages.items()})
def run(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument('--log',type=Path,default=Path('effort.jsonl'))
    cmds=parser.add_subparsers(dest='verb',required=True)
    c=cmds.add_parser('start');c.add_argument('task');c.add_argument('condition');c.add_argument('--judge',type=Path,default=Path('check.py'));c.add_argument('--source',nargs='+',default=['solution.py'])
    c=cmds.add_parser('mark');c.add_argument('phase')
    c=cmds.add_parser('pause');c.add_argument('reason',choices=['network','queue','outage','operator'])
    for action in ['resume','checkpoint','check','status']:cmds.add_parser(action)
    c=cmds.add_parser('run');c.add_argument('phase');c.add_argument('command',nargs=argparse.REMAINDER)
    args=parser.parse_args(argv);log=args.log;ev=args.verb;now=time.perf_counter_ns
    state=log.with_suffix('.snapshot')
    if ev=='start':
        if log.exists() or state.exists():parser.error('choose a new ledger name')
        paths=[Path(n) for n in args.source]
        if not paths or any(p.is_absolute() or '..' in p.parts for p in [args.judge,*paths]):parser.error('relative workspace paths only')
        judge=sha(args.judge.read_bytes())
        files=source(paths)
        event=dict(type='start',task=args.task,condition=args.condition,ns=now(),at=time.time(),source=args.source,judge=str(args.judge),criterion=judge,baseline={k:v['sha'] for k,v in files.items()})
        log.touch(exist_ok=False);state.write_text(json.dumps(files),'utf8');emit(log,event)
        return 0
    items=events(log);first=items[0]
    if ev=='status':print(json.dumps(summarize(items),indent=2,ensure_ascii=False));return 0
    if summarize(items)['passed']:parser.error('first pass already frozen')
    paused=items[-1]['type']=='pause'
    if paused!=(ev=='resume'):parser.error('invalid pause/resume state')
    if ev in ('pause','mark','resume'):
        emit(log,dict(type=ev,ns=now(),reason=getattr(args,'reason',None),phase=getattr(args,'phase',None)));return 0
    paths=[Path(p) for p in first['source']]
    a=json.loads(state.read_text('utf8'));b=source(paths);diff=changes(a,b)
    if diff['changed_files'] or ev=='checkpoint':
        emit(log,dict(type='checkpoint',ns=now(),files={k:v['sha'] for k,v in b.items()},**diff))
        state.write_text(json.dumps(b),'utf8')
    if ev=='checkpoint':return 0
    if ev=='check':
        if sha(Path(first['judge']).read_bytes())!=first['criterion']:parser.error('judge changed')
        cmd=[sys.executable,'-B',first['judge']]
    else:
        cmd=args.command
        if not cmd:parser.error('missing command')
    emit(log,dict(type='run',action=ev,phase=getattr(args,'phase','check'),ns=now()))
    t=now()
    try:code=subprocess.run(cmd,check=False,shell=False).returncode
    except OSError:code=127
    u=now()
    emit(log,dict(type='end',action=ev,code=code,ns=u,duration_ns=u-t))
    if ev=='check':print(json.dumps(summarize(events(log)),ensure_ascii=False))
    return code
if __name__=='__main__':sys.exit(run())
