"""Parallel long-form research, without publication or relaxing proof conditions."""
import argparse, json, os, random, time
from collections import Counter
from pathlib import Path
import ultralong_lab as lab
import shogi
from identity import identity
from native import requests
from selection import allowed
from store import Store
from verify import external_ids

def band(n):
    return '63-99' if n<100 else '101-299' if n<300 else '301+'

def limits(n):
    if n<100:return 300000,3000
    if n<300:return 1000000,6000
    return 2500000,12000

def sample(rows, count, rng):
    groups={}
    for k,v in rows.items():groups.setdefault(band(v[1]),[]).append(k)
    out=[]
    for name,keys in sorted(groups.items()):
        keys.sort();rng.shuffle(keys);out.extend(keys[:count])
    return out

def batches(keys, make):
    for i in range(0,len(keys),16):
        yield [make(k) for k in keys[i:i+16]]

def main(a):
    stats=Counter(); detail=Counter()
    if a.discover:
        print(json.dumps(lab.discover(stats),separators=(',',':')))
        return
    urls=json.loads(os.environ['SOURCE_URLS'])
    # Fetch distinct source files in each shard, with staggered requests.
    time.sleep(a.shard*3)
    old=lab.get
    def polite(url):
        time.sleep(1.2)
        return old(url)
    lab.get=polite
    source_rows=list(lab.modern(999,stats,urls[a.shard::a.shards]))
    source_rows+=list(lab.historical(a.historical,999,Counter()))[a.shard::a.shards]
    known=set(Store().table('verified'))|set(external_ids())|{identity(s) for _,s,_ in source_rows}
    rng=random.Random(8675309+a.shard)
    roots={}; candidates={}
    for kind,s,pv in source_rows:
        try: pos=lab.replay(s,pv)
        except Exception:
            stats['replay_reject']+=1;continue
        stats['reference_plies']+=len(pv);stats['replayed']+=1
        for i,p in pos:
            n=len(pv)-i;k=identity(p)
            if n<63:continue
            if k not in known and allowed(p):candidates[k]=(p,n)
            # Sample throughout the reference; both chosen and alternative continuations.
            if i%max(2,2*(len(pos)//24))!=0:continue
            for q in lab.branches(p,pv,i):
                k=identity(q)
                if k not in known:
                    roots.setdefault(k,(q,max(63,n-2)))
    stats['direct_candidates']=len(candidates);stats['branch_roots']=len(roots)
    keys=sample(roots,a.per_band,rng)
    def probe(k):
        s,n=roots[k];cap,ms=limits(n)
        return f'{n} {cap} {ms} 3 1 {s}'
    for j,results in enumerate(requests('material',batches(keys,probe),a.jobs)):
        for k,res in zip(keys[j*16:(j+1)*16],results,strict=True):
            header,*lines=res.split('|')
            stats['probe_'+header.split()[0]]+=1
            full=[]
            for line in lines:
                parent,offset,*tail=line.split();parent=int(parent);offset=int(offset)
                moves=(full[parent][:offset] if parent>=0 else [])+tail
                full.append(moves);b=shogi.Board(roots[k][0])
                for i,u in enumerate(moves):
                    n=len(moves)-i
                    if i%2==0 and n>=63:
                        p=lab.sfen(b);key=identity(p)
                        if key not in known and allowed(p):candidates.setdefault(key,(p,n))
                    b.push_usi(u)
        if j%4==3:print('probe progress',min((j+1)*16,len(keys)),len(keys),flush=True)
    stats['eligible_candidates']=len(candidates)
    keys=sample(candidates,a.per_band,rng)
    def check(k):
        p,n=candidates[k];cap,ms=limits(n)
        return f'{n} {cap*3} {ms*2} {p}'
    for j,results in enumerate(requests('check',batches(keys,check),a.jobs)):
        for k,res in zip(keys[j*16:(j+1)*16],results,strict=True):
            status,*_=res.split()
            stats['verify_'+status]+=1
            detail[band(candidates[k][1])+' '+status]+=1
        if j%4==3:print('proof progress',min((j+1)*16,len(keys)),len(keys),flush=True)
    report=dict(shard=a.shard,stats=dict(stats),by_length=dict(detail),
                note='Per-shard exact/mirror dedup only; no cross-shard merge or new aesthetic calibration; no diagrams published.')
    print(json.dumps(report,indent=2),flush=True)
    with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
        f.write('### Shard '+str(a.shard)+'\n\n'+json.dumps(report,indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--discover',action='store_true')
    p.add_argument('--shard',type=int,default=0)
    p.add_argument('--shards',type=int,default=18)
    p.add_argument('--per-band',type=int,default=32)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--historical',type=Path,default=Path('historical'))
    main(p.parse_args())
