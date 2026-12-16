"""Reproducible short reference mining. Source score <=50; final score remains >=75.
Sources, provenance, work cursor and DFPN outcomes are saved independently of publication.
"""
import argparse
from collections import Counter
from pathlib import Path
import gzip
import json
import random
import sys

import shogi
from identity import identity, REV, SHIDARE
from native import requests, budget
from seeds import donors
from store import Store, atomic, encode, digest

ROOT=Path('.longmate/seedbank')
POLICY={'max_source_plies':49,'max_source_score':50,'min_result_plies':11,'max_result_plies':49,'revision':REV,'engine':SHIDARE,'schema':1}
def dumpgz(path, rows):
    raw=encode(rows)
    atomic(path,gzip.compress(raw,compresslevel=5,mtime=0))
    return digest(raw)
def loadgz(path):
    return json.loads(gzip.decompress(path.read_bytes()))
def normalized(b):
    return b.sfen().rsplit(' ',1)[0]+' 1'

def collect(upstream):
    # Local ranked problems already have Astra evidence. Preserve original ratings and inputs.
    sys.path.insert(0,str(Path('interest').resolve()))
    from common import ROOT as IROOT, sources, unpack
    ranking=json.loads((IROOT/'ranking.json').read_bytes())
    inputs=list(sources())
    assert ranking['inputs']==[digest(p.read_bytes()) for _,p,_ in inputs], 'run current Astra score first'
    pool={}
    for f,sha in ranking['files']:
        p=IROOT/'ranks'/f
        if digest(p.read_bytes())!=sha:raise ValueError('damaged ranking')
        for r in unpack(p,ranking['version']):
            if 11<=r['plies']<=49 and r['score']<=50:
                pool[r['id']]=r['score']
    rows={}
    for name,_,_ in inputs:
        for r in unpack(IROOT/'light'/(name+'.gz')) or []:
            if r['id'] in pool:
                k=identity(r['s'])
                rows[k]=dict(id=k,sfen=r['s'],pv=r['pv'],score=pool[r['id']],source=['ranked',r['id'],ranking['version']])
    if not rows:raise ValueError('missing ranked seeds')
    existing=ROOT/'ranked.json.gz'
    # Freeze the initial source snapshot, to make future batches exactly replayable.
    if not existing.exists():dumpgz(existing,[rows[k] for k in sorted(rows)])
    else:rows={r['id']:r for r in loadgz(existing)}
    external=ROOT/'external.json.gz'
    if not external.exists():
        groups,_=donors(upstream)
        ext={}
        for n,group in sorted(groups.items()):
            if n>49:continue
            for i,(s,pv) in enumerate(group):
                k=identity(s)
                if k not in rows:ext[k]=dict(id=k,sfen=s,pv=pv,score=None,source=['ShogiBoardQ',REV,n,i])
        dumpgz(external,[ext[k] for k in sorted(ext)])
        license=(Path(upstream)/'LICENSE').read_bytes()
        atomic(ROOT/'ShogiBoardQ-LICENSE',license)
    ext=loadgz(external)
    meta=dict(policy=POLICY,ranked=len(rows),external_unscored=len(ext),
              ranked_sha256=digest(gzip.decompress(existing.read_bytes())),
              external_sha256=digest(gzip.decompress(external.read_bytes())),
              upstream='https://github.com/hnakada123/ShogiBoardQ/tree/'+REV+'/data/tsumeshogi',
              license='GPL-3.0 (upstream data; preserve license and attribution)',ranking_version=ranking['version'])
    atomic(ROOT/'manifest.json',encode(meta))
    print('SEED BANK',json.dumps(meta),flush=True)

def score_external(row,cfg,refs):
    # Same observer, features, scoring and fixed production calibration as Astra.
    from extract import ask
    from rating import features, rate
    from rank import calibrated
    n=len(row['pv'])
    rec=dict(id=row['id'],s=row['sfen'],pv=row['pv'],mirror=False,full=False,
             hints=[{} for _ in row['pv'][::2]],nodes=0,ties=None)
    rec['obs']=ask(rec,False)
    f=features(rec,ask(rec,True),cfg)
    return calibrated(rate(f,cfg,'seed')['raw'],*refs[str(n)],cfg['calibration'])

def mine(a):
    # Load interest modules first under their own path, avoiding longmate/extract.py.
    sys.path.insert(0,str(Path('interest').resolve()))
    cfg=json.loads(Path('interest/settings.json').read_bytes())
    rank=json.loads(Path('.interest/ranking.json').read_bytes())
    cal=ROOT/'calibration.json'
    if not cal.exists():atomic(cal,encode(dict(settings=cfg,refs=rank['refs'],version=rank['version'])))
    frozen=json.loads(cal.read_bytes());cfg,refs=frozen['settings'],frozen['refs']
    statefile=ROOT/'progress.json'
    state=json.loads(statefile.read_bytes()) if statefile.exists() else dict(cursor=0,external_cursor=0,counts={})
    stats=Counter(state['counts'])
    ranked=loadgz(ROOT/'ranked.json.gz')
    ext=loadgz(ROOT/'external.json.gz')
    scoredfile=ROOT/'external-scores.json.gz'
    scored=loadgz(scoredfile) if scoredfile.exists() else {}
    # Deterministic external sample, scored once. No unknown is treated as a low score.
    stop=min(len(ext),state['external_cursor']+a.external)
    for i in range(state['external_cursor'],stop):
        r=ext[i]
        if r['id'] in scored:continue
        try:
            scored[r['id']]=score_external(r,cfg,refs)
        except Exception as e:
            stats['source_scoring_unknown']+=1
            print('source scoring unknown',r['id'],type(e).__name__,flush=True)
        if i%32==31:
            dumpgz(scoredfile,scored)
    state['external_cursor']=stop
    dumpgz(scoredfile,scored)
    # Fixed order: previously ranked low-score seeds, followed by newly rated external seeds.
    # Process external seeds separately so appending them cannot shift the ranked cursor.
    epoch=state.get('epoch',0)
    if state.get('exhausted'):print('seed bank exhausted',flush=True);return
    selected=ranked[state['cursor']:state['cursor']+a.limit]
    state['cursor']+=len(selected)
    minedfile=ROOT/'mined-external.json.gz'
    mined=set(loadgz(minedfile)) if minedfile.exists() else set()
    ext_selected=[r for r in ext if r['id'] in scored and scored[r['id']]<=50 and r['id'] not in mined][:a.external]
    selected+=ext_selected
    db=Store()
    known=set(db.table('verified')) | set(db.table('donors')) | set(db.table('candidate')) | set(db.table('verdict'))
    known.update(r['id'] for r in ranked)
    known.update(r['id'] for r in ext)
    roots={}
    for r in selected:
        b=shogi.Board(r['sfen']); pv=r['pv']
        try:
            # Enumerate alternative checks and legal replies only within the final 49 plies.
            # Never solve the original long reference root.
            local={}
            for i,u in enumerate(pv):
                m=shogi.Move.from_usi(u)
                if not b.is_legal(m):raise ValueError('illegal reference')
                remaining=len(pv)-i
                if i%2==0 and 13<=remaining<=49:
                    # Spread across the tail, with denser sampling at short lengths.
                    if (remaining<=25 or i%4==0):
                        for att in list(b.legal_moves):
                            b.push(att)
                            if b.is_check():
                                for rep in list(b.legal_moves):
                                    if att.usi()==u and rep.usi()==pv[i+1]:continue
                                    b.push(rep)
                                    s=normalized(b);k=identity(s)
                                    if k not in known:
                                        local.setdefault(k,(s,max(11,remaining-2),r['source'],r['id'],i))
                                    b.pop()
                            b.pop()
                b.push(m)
                if i%2==0 and not b.is_check():raise ValueError('nonchecking reference')
            rng=random.Random(int(r['id'][:16],16))
            ids=sorted(local);rng.shuffle(ids)
            # Bounded proposals per source; later batches use different source positions.
            for k in ids[epoch*a.per_seed:(epoch+1)*a.per_seed]:roots.setdefault(k,local[k])
        except ValueError:
            stats['reference_reject']+=1
    stats['sources_mined']+=len(selected)
    stats['branch_roots']+=len(roots)
    state['epoch_roots']=state.get('epoch_roots',0)+len(roots)
    print('branch roots',len(roots),'from',len(selected),'seeds',flush=True)
    # Solve exact shortest mate on altered nodes, then harvest suffixes and discovered branches.
    keys=sorted(roots)
    def chunks():
        for i in range(0,len(keys),32):
            lines=[]
            for k in keys[i:i+32]:
                s,n,*_=roots[k];cap,ms=budget(n)
                lines.append(f'{n} {cap} {ms} 4 1 {s}')
            yield lines
    new=0
    for j,results in enumerate(requests('material',chunks(),a.jobs)):
        for k,result in zip(keys[j*32:(j+1)*32],results,strict=True):
            s,_,source,seed,at=roots[k]
            header,*lines=result.split('|')
            status=header.split()[0];stats['probe_'+status]+=1
            full=[]
            for line in lines:
                parent,offset,*tail=line.split();parent=int(parent);offset=int(offset)
                pv=(full[parent][:offset] if parent>=0 else [])+tail
                full.append(pv)
                b=shogi.Board(s)
                for i,u in enumerate(pv):
                    n=len(pv)-i
                    if i%2==0 and 11<=n<=49:
                        p=normalized(b);key=identity(p)
                        if key not in known:
                            # Keep all raw candidates for exact verification, including those with promotions.
                            db.put('candidate',key,dict(sfen=p,plies=n,source=['short-seed',seed,at,i],
                                                       mining=dict(source=source,root=k)))
                            known.add(key);new+=1
                    b.push_usi(u)
        db.save()
        if j%16==15:print('probes',min((j+1)*32,len(keys)),'new candidates',new,flush=True)
    stats['new_candidates']+=new
    state['counts']=dict(stats)
    state['external_scored']=len(scored)
    state['external_low_score']=sum(x<=50 for x in scored.values())
    mined.update(r['id'] for r in ext_selected)
    if state['cursor']>=len(ranked) and stop>=len(ext) and all(k in mined for k,v in scored.items() if v<=50):
        if state['epoch_roots']==0:
            state['exhausted']=True
        else:
            state['epoch']=epoch+1
            state['epoch_roots']=0
            state['cursor']=0
            mined.clear()
    dumpgz(minedfile,sorted(mined))
    atomic(statefile,encode(state))
    print('MINING',json.dumps(state),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('stage',choices=['collect','mine'])
    p.add_argument('--upstream',type=Path,default=Path('upstream'))
    p.add_argument('--limit',type=int,default=256)
    p.add_argument('--external',type=int,default=128)
    p.add_argument('--per-seed',type=int,default=8)
    p.add_argument('--jobs',type=int,default=4)
    a=p.parse_args()
    if a.stage=='collect':collect(a.upstream)
    else:mine(a)
