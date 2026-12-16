"""Full 35+ mining: no per-band sample cap. Exact proofs, bounded time, durable CC0 results."""
import argparse, json, os, random, time
from collections import Counter, defaultdict, deque
from pathlib import Path
import ultralong_lab as lab
import shogi
from identity import identity, SHIDARE
from native import requests
from selection import allowed
from store import Store
from verify import external_ids

MIN=35
def band(n): return '35-61' if n<63 else '63-99' if n<100 else '101-299' if n<300 else '301+'
def budget(n,proof=False,retry=False):
    cap,ms=(120000,1000) if n<100 else (300000,2000) if n<300 else (700000,3500)
    scale=(3 if proof else 1)*(4 if retry else 1)
    return cap*scale,ms*scale

def order(rows,rng):
    groups=defaultdict(list)
    for k,v in rows.items():groups[band(v[1])].append(k)
    queues=[]
    for name,keys in sorted(groups.items()):
        keys.sort();rng.shuffle(keys);queues.append(deque(keys))
    result=[]
    while queues:
        for q in queues:result.append(q.popleft())
        queues=[q for q in queues if q]
    return result

def historical(path):
    for f in sorted(path.glob('collections/edo/*/problems/*.json')):
        r=json.loads(f.read_bytes());pv=r.get('solution_usi')
        if isinstance(pv,list) and len(pv)>=MIN:
            yield (r['sfen'],pv,str(f.relative_to(path)))

def main(a):
    start=time.monotonic(); stats=Counter(); detail=Counter()
    rng=random.Random(39811+a.shard)
    urls=json.loads(os.environ['SOURCE_URLS'])
    old=lab.get
    def polite(url):
        time.sleep(1.0)
        return old(url)
    lab.get=polite
    time.sleep(a.shard%19*2)
    source_rows=[]
    hist=list(historical(a.historical))
    for s,pv,p in hist[a.shard::a.shards]:
        source_rows.append((s,pv,'CC0',p))
    for url in urls[a.shard::a.shards]:
        for _,s,pv in lab.modern(1,stats,[url]):
            source_rows.append((s,pv,'research-only',url))
    stats['sources_assigned']=len(source_rows)
    known=set(Store().table('verified'))|set(external_ids())|{identity(s) for s,_,_ in hist}|{identity(s) for s,_,_,_ in source_rows}
    roots={};candidates={};accepted={};modern_accepted=set()
    def add(s,n,kind,source,direct=False):
        if n<MIN:return
        k=identity(s)
        if k in known:return
        item=(s,n,kind,source)
        old=roots.get(k)
        if old is None or (kind=='CC0' and old[2]!='CC0'):
            roots[k]=item
        if direct and allowed(s):stats['eligible_reference_roots']+=1
    # Enumerate every replayable attack node and all two-ply alternatives.
    enumerate_deadline=start+a.minutes*60*.25
    for s,pv,kind,source in source_rows:
        try:pos=lab.replay(s,pv)
        except Exception:
            stats['replay_reject']+=1;continue
        stats['replayed']+=1;stats['reference_plies']+=len(pv)
        for i,p in pos:
            if len(pv)-i<MIN:break
            if time.monotonic()>=enumerate_deadline:
                stats['enumeration_time_limit']+=1;break
            stats['attack_nodes']+=1
            n=len(pv)-i
            add(p,n,kind,source,True)
            if n-2>=MIN:
                for q in lab.branches(p,pv,i):
                    add(q,n-2,kind,source)
                    stats['branch_edges']+=1
    stats['unique_roots']=len(roots)
    print('enumeration',dict(stats),flush=True)
    # Prefer initial-form candidates, then probe every other root if time allows.
    clean={k:v for k,v in roots.items() if allowed(v[0])}
    dirty={k:v for k,v in roots.items() if k not in clean}
    stats['clean_roots']=len(clean)
    todo=order(clean,rng)+order(dirty,rng)
    unknown={}
    def harvest(k,res):
        header,*lines=res.split('|');status=header.split()[0]
        s,_,kind,source=roots[k]
        full=[]
        for line in lines:
            parent,offset,*tail=line.split();parent=int(parent);offset=int(offset)
            moves=(full[parent][:offset] if parent>=0 else [])+tail
            full.append(moves);b=shogi.Board(s)
            for i,u in enumerate(moves):
                n=len(moves)-i
                if i%2==0 and n>=MIN and (parent<0 or i>offset):
                    p=lab.sfen(b);key=identity(p)
                    if key not in known and allowed(p):
                        # A suffix need not be exact; STEP 3 checks the claimed n.
                        ck=(key,n);old=candidates.get(ck)
                        if old is None or (kind=='CC0' and old[2]!='CC0'):
                            candidates[ck]=(p,n,kind,source)
                b.push_usi(u)
        return status
    def probe_pass(keys,deadline,retry=False):
        processed=0
        def chunks():
            nonlocal processed
            for i in range(0,len(keys),16):
                if time.monotonic()>=deadline:break
                group=keys[i:i+16];processed+=len(group)
                queries=[]
                for k in group:
                    s,n,_,_=roots[k]
                    if retry and unknown.get(k)=='too_long':n=max(n+2,2*n+1)
                    cap,ms=budget(n,retry=retry)
                    queries.append(f'{n} {cap} {ms} 0 0 {s}')
                yield queries
        for j,results in enumerate(requests('material',chunks(),a.jobs)):
            for k,res in zip(keys[j*16:(j+1)*16],results,strict=True):
                status=harvest(k,res);stats[('retry_probe_' if retry else 'probe_')+status]+=1
                if status in ('unknown','too_long'):unknown[k]=status
                else:unknown.pop(k,None)
            if j%16==15:print('probe',processed,'/',len(keys),'candidates',len(candidates),'retry',retry,flush=True)
        return processed
    stats['first_probe_processed']=probe_pass(todo,start+a.minutes*60*.55)
    stats['unprobed']=len(todo)-stats['first_probe_processed']
    # Recheck promising timeouts and underestimated length with a larger budget.
    retry_keys=order({k:roots[k] for k in unknown},rng)
    stats['retry_probe_processed']=probe_pass(retry_keys,start+a.minutes*60*.67,True)
    stats['eligible_candidates']=len(candidates)
    # Prefer a CC0 proof when an identical position has been reached via two sources.
    keys=order({k:v for k,v in candidates.items() if v[2]=='CC0'},rng)+order({k:v for k,v in candidates.items() if v[2]!='CC0'},rng)
    retry_proofs=[]
    def proof_pass(keys,deadline,retry=False):
        processed=0
        def chunks():
            nonlocal processed
            for i in range(0,len(keys),8):
                if time.monotonic()>=deadline:break
                group=keys[i:i+8];processed+=len(group);queries=[]
                for k in group:
                    s,n,_,_=candidates[k];cap,ms=budget(n,proof=True,retry=retry)
                    queries.append(f'{n} {cap} {ms} {s}')
                yield queries
        for j,results in enumerate(requests('check',chunks(),a.jobs)):
            for k,res in zip(keys[j*8:(j+1)*8],results,strict=True):
                status,nodes,cuts,ties,us,*pv=res.split()
                s,n,kind,source=candidates[k]
                stats[('retry_verify_' if retry else 'verify_')+status]+=1
                detail[band(n)+' '+status]+=1
                if status.startswith('unknown_') and not retry:retry_proofs.append(k)
                if status!='accepted':continue
                if len(pv)!=n or int(cuts)<=0:raise ValueError('bad engine proof')
                key=identity(s)
                if kind=='CC0':
                    accepted[key]=dict(id=key,sfen=s,plies=n,pv=pv,engine=SHIDARE,solver_nodes=int(nodes),
                        source=['cc0-edo-derived',source],verification=dict(status='verified',removals=int(cuts),ties=int(ties)))
                else:modern_accepted.add(key)
            if j%8==7:print('proof',processed,'/',len(keys),'CC0 accepted',len(accepted),'retry',retry,flush=True)
        return processed
    stats['proof_processed']=proof_pass(keys,start+a.minutes*60*.89)
    stats['proof_unprocessed']=len(keys)-stats['proof_processed']
    stats['retry_proof_processed']=proof_pass(retry_proofs,start+a.minutes*60*.96,True)
    stats['cc0_unique_accepted']=len(accepted);stats['research_only_unique_accepted']=len(modern_accepted)
    report=dict(shard=a.shard,stats=dict(stats),by_length=dict(detail),
        cc0_accepted_by_length=dict(Counter(r['plies'] for r in accepted.values())),
        elapsed_s=round(time.monotonic()-start,2))
    print(json.dumps(report,indent=2),flush=True)
    Path(a.output).write_text(json.dumps(dict(report=report,accepted=list(accepted.values())),ensure_ascii=False,separators=(',',':'))+'\n')
    with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:f.write('### Shard '+str(a.shard)+'\n\n'+json.dumps(report,indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--shard',type=int,required=True)
    p.add_argument('--shards',type=int,default=38);p.add_argument('--minutes',type=int,default=90)
    p.add_argument('--jobs',type=int,default=4);p.add_argument('--historical',type=Path,default=Path('historical'))
    p.add_argument('--output',required=True)
    main(p.parse_args())
