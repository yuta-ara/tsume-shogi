"""No engine dependency. Analyze recorded evidence, rescore or select without changing sources."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json
import time
import argparse
import csv
from common import ROOT,GAME,HERE,sources,sha,pack,unpack,dump,write,mirror,flip
from rating import rate,features
from rank import rank,summary
from extract import CODE, CFG
from selection import eligible_ids, select as select_policy

CODE_FEATURE=sha(b''.join((HERE/f).read_bytes() for f in ('trace.py','measures.py','rating.py')))
SCORING=sha(b''.join((HERE/f).read_bytes() for f in ('rating.py','rank.py')))


def snapshot(name,path,cfg):
    tag=[CODE,sha(path.read_bytes())]
    return [CODE_FEATURE,tag,CFG,{k:cfg[k] for k in ('natural','choice','similarity')}]


def compute(job):
    (name,path,full),cfg,version,stage,light_only=job
    ft=snapshot(name,path,cfg)+[light_only]
    features_file=ROOT/'features'/(name+'.gz')
    data=unpack(features_file,ft)
    if data is None:
        if stage=='score':
            raise ValueError('stale feature inputs, run analyze first: '+name)
        light=unpack(ROOT/'light'/(name+'.gz'),ft[1])
        if not light:raise ValueError('missing observations: '+name)
        deep=None
        if not light_only:
            deep=unpack(ROOT/'deep'/(name+'.gz'),[ft[1],CFG])
            if not deep:raise ValueError('missing branch results: '+name)
            deep={k:v for k,_,v in deep}
        data=[features(r,deep[r['id']] if deep else None,cfg) for r in light]
        pack(features_file,ft,data)
    if stage=='analyze':return name,len(data),0
    target=ROOT/'axes'/(name+'.gz')
    if unpack(target,[ft,version]) is not None:return name,len(data),0
    values=[rate(f,cfg,version) for f in data]
    pack(target,[ft,version],values)
    return name,len(data),len(values)


def read_reviews(path):
    if not path.exists():return {}
    with path.open() as f:return {r['id']:float(r['rating']) for r in csv.DictReader(f) if r['rating']}


def export(rows,refs,cfg,version,source_map,summary_data,accepted):
    # Deterministic stratified review set, including low scores and matched counterexamples.
    sample={}
    for r in rows:
        sample.setdefault(('high',r['plies']),r['id'])
        sample['low',r['plies']]=r['id']
        for key,count in r['counts'].items():
            if count:sample.setdefault((key,'high'),r['id'])
        if r['fixed']>=3:sample[('slider',r['plies'])]=r['id']
        if r['counts']['T06'] and r['counts']['T01']-r['exchanges']>=2:
            sample.setdefault(('rich',r['plies']),r['id'])
        if r['repeat']>=.35:sample.setdefault(('repeated',r['plies']),r['id'])
        if r['repeat']>=.35 and r['axes']['M']<.25:sample.setdefault(('progress',r['plies']),r['id'])
    chosen=set(sample.values())
    selected={r['id']:r for r in rows if r['id'] in accepted}
    lookup={r['id']:r for r in rows if r['id'] in chosen}
    games={}
    review=[]
    for name,_,_ in source_map:
        light=unpack(ROOT/'light'/(name+'.gz'))
        need=any(r['id'] in chosen for r in light)
        if need:
            feats={f['id']:f for f in unpack(ROOT/'features'/(name+'.gz'))}
            branches={i:v for i,_,v in unpack(ROOT/'deep'/(name+'.gz')) or []} if not summary_data['light_only'] else {}
        for r in light:
            k=r['id']
            if k in selected:
                games[k]=dict(id=k,sfen=mirror(r['s']) if r['mirror'] else r['s'],
                    pv=list(map(flip,r['pv'])) if r['mirror'] else r['pv'],plies=len(r['pv']),
                    interest_score=selected[k]['score'],solver_nodes=r['nodes'],
                    verification={'status':'verified'},score_version=version)
            if k in chosen:
                detail=feats[k]
                review.append(dict(**lookup[k],sfen=r['s'],pv=r['pv'],metrics=detail['features'],
                                   positions=detail['positions'],branches=branches.get(k),
                                   strata=[list(key) for key,val in sample.items() if val==k]))
    assert games and games.keys()==selected.keys()
    manifest=dict(version=1,score_version=version,threshold=cfg['threshold'],score_exempt_minimum_plies=summary_data['selection']['score_exempt_minimum_plies'],total=len(games),groups=[])
    for n in sorted({r['plies'] for r in selected.values()}):
        group=[games[k] for k,v in selected.items() if v['plies']==n]
        batches=[]
        for i in range(0,len(group),100):
            part=group[i:i+100]
            raw=dump(part)
            file=f"ply{n:02}-{sha(raw)[:16]}.json"
            if not (GAME/file).exists() or (GAME/file).read_bytes()!=raw:write(GAME/file,raw)
            batches.append(dict(file=file,first=i+1,last=i+len(part),count=len(part),bytes=len(raw)))
        manifest['groups'].append(dict(plies=n,count=len(group),batches=batches))
    write(GAME/'review.json',dump(sorted(review,key=lambda r:r['rank'])))
    write(GAME/'report.json',(json.dumps(summary_data,ensure_ascii=False,indent=2)+'\n').encode())
    write(GAME/'manifest.json',dump(manifest))
    # Stale public batches only. Evidence and source catalogs are never removed.
    live={b['file'] for g in manifest['groups'] for b in g['batches']}
    for old in GAME.glob('ply*-????????????????.json'):
        if old.name not in live:old.unlink()
    print('published',len(games),'review',len(review))


def main(a):
    cfg=json.loads(a.settings.read_bytes())
    tuning={k:v for k,v in cfg.items() if k!='threshold'}
    version=cfg['version']+'-'+sha(dump([SCORING,tuning,CODE_FEATURE,CFG,a.light_only]))[:12]
    start=time.monotonic()
    inputs=list(sources())
    if a.stage!='select':
        with ProcessPoolExecutor(a.jobs) as pool:
            changed=total=0
            for i,(name,n,new) in enumerate(pool.map(compute,[(s,cfg,version,a.stage,a.light_only) for s in inputs])):
                changed+=new
                total+=n
                if (i+1)%100==0 or i==len(inputs)-1:
                    print('processed',total,'new ratings',changed,'s',round(time.monotonic()-start,2),flush=True)
        if a.stage=='analyze':return
    # No step above needs all features in memory. Only the compact ranking table is global.
    if a.stage=='select':
        state=json.loads((ROOT/'ranking.json').read_bytes())
        if state['version']!=version or state['inputs']!=[sha(p.read_bytes()) for _,p,_ in inputs]:
            raise ValueError('stale scores, run score first')
        refs=state['refs']
        rows=[]
        for f,digest in state['files']:
            chunk=ROOT/'ranks'/f
            if sha(chunk.read_bytes())!=digest:raise ValueError('interrupted ranking, rerun score')
            rows.extend(unpack(chunk,version))
    else:
        rows=[]
        for name,path,_ in inputs:
            arows=unpack(ROOT/'axes'/(name+'.gz'),[snapshot(name,path,cfg)+[a.light_only],version])
            if not arows:raise ValueError(name)
            rows.extend(arows)
        if len({r['id'] for r in rows})!=len(rows):raise ValueError('duplicate IDs')
        refs=rank(rows,cfg)
        files=[]
        for i in range(0,len(rows),2000):
            f=f'{i//2000:05}.gz'
            pack(ROOT/'ranks'/f,version,rows[i:i+2000])
            files.append([f,sha((ROOT/'ranks'/f).read_bytes())])
        write(ROOT/'ranking.json',dump(dict(version=version,refs=refs,inputs=[sha(p.read_bytes()) for _,p,_ in inputs],files=files)))
    result=summary(rows,cfg,read_reviews(a.labels))
    eligible, seen=eligible_ids(inputs)
    if seen!={r['id'] for r in rows}:raise ValueError('selection source/rank mismatch')
    accepted=select_policy(rows,cfg,eligible,result)
    result.update(version=version,settings=cfg,refs=refs,light_only=a.light_only)
    write(ROOT/'evaluation.json',(json.dumps(result,indent=2)+'\n').encode())
    print('compare',[(k,v['length_rho'],v['same_length_gap'],v['at_ceiling']) for k,v in result['models'].items()])
    print('threshold',cfg['threshold'],'retained',result['keep'],'of',result['n'],'mean',result['mean'])
    if a.stage in ('all','select'):
        export(rows,refs,cfg,version,inputs,result,accepted)
    print('SELECTION',json.dumps(result['selection']),flush=True)
    print('seconds',round(time.monotonic()-start,2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('stage',choices=['analyze','score','select','all'])
    parser.add_argument('--settings',type=Path,default=HERE/'settings.json')
    parser.add_argument('--labels',type=Path,default=HERE/'ratings.csv')
    parser.add_argument('--jobs',type=int,default=4)
    parser.add_argument('--light-only',action='store_true')
    main(parser.parse_args())
