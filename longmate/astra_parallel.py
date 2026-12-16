"""Parallel Astra workers: disjoint cursor ranges, immutable baseline, one merge writer."""
import argparse
import gzip
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from store import Store, ROOT, encode, atomic

TABLES = ('donors', 'generated', 'material', 'candidate', 'extracted', 'links',
          'verdict', 'verified')
UNIONS = {'extracted', 'links'}

def export_delta(base, work, name, start, limit, out):
    old, new = Store(base), Store(work)
    job = new.meta['requests'][name]
    if job['start'] != start or job['done'] != limit or new.meta['cursor'] != start + limit:
        raise ValueError('incomplete or overlapping reservation')
    tables = {}
    for table in TABLES:
        before, after = old.table(table), new.table(table)
        tables[table] = {k: r for k, r in after.items() if r != before.get(k)}
    payload = dict(schema=1, request=name, start=start, limit=limit, job=job,
                   donor_index=new.meta.get('donor_index'), tables=tables)
    atomic(out, gzip.compress(encode(payload), compresslevel=5, mtime=0))
    print('DELTA', name, {k: len(x) for k,x in tables.items()}, flush=True)

def worker(a):
    from generate import generate
    from extract import extract
    from verify import verify
    if a.work.exists():
        raise ValueError('worker state already exists')
    # Store.save uses replace/unlink, not in-place writes, so hardlinked baseline is immutable.
    import os
    shutil.copytree(a.state, a.work, copy_function=os.link)
    db = Store(a.work)
    db.meta['cursor'] = a.start
    db.save()
    args = SimpleNamespace(batch=a.name, limit=a.limit, jobs=a.jobs, branches=8,
                           depth=2, upstream=Path('upstream'), from_verified=False,
                           minimum=7, reextract=False, retry=False, max_checks=0,
                           keep_work=True)
    generate(db, args)
    extract(db, args)
    verify(db, args)
    export_delta(a.state, a.work, a.name, a.start, a.limit, a.output)

def merge(state, files, start, limit, lanes):
    db = Store(state)
    parts = sorted((json.loads(gzip.decompress(p.read_bytes())) for p in files),
                   key=lambda x:x['start'])
    if len(parts) != lanes:
        raise ValueError('missing worker deltas')
    if len({p['request'] for p in parts}) != lanes:
        raise ValueError('duplicate worker request')
    for i, part in enumerate(parts):
        if (part['schema'] != 1 or part['start'] != start + i*limit
                or part['limit'] != limit or part['job']['done'] != limit
                or part['job']['start'] != part['start']
                or set(part['tables']) != set(TABLES)):
            raise ValueError('invalid worker reservation')
    end = start + lanes*limit
    if all(db.meta['requests'].get(p['request']) == p['job'] for p in parts) and db.meta['cursor'] >= end:
        print('ALREADY MERGED', end)
        return
    if db.meta['cursor'] != start or any(p['request'] in db.meta['requests'] for p in parts):
        raise ValueError('baseline cursor changed; refusing to overwrite another generator')
    for part in parts:
        tables = part['tables']
        for name in ('donors','generated','material','candidate','extracted','links'):
            for k, value in tables[name].items():
                old = db.table(name).get(k)
                if name in UNIONS:
                    # Keep both provenance records even if a mirror/collision occurs.
                    joined = list(old or [])
                    for item in value:
                        if item not in joined:
                            joined.append(item)
                    db.put(name,k,joined)
                elif old is None:
                    db.put(name,k,value)
        for k, proof in tables['verified'].items():
            if tables['verdict'].get(k,{}).get('status') != 'passed':
                raise ValueError('missing accepted proof verdict')
            if k not in db.table('verified'):
                db.put('verified', k, proof)
                db.put('verdict', k, tables['verdict'][k])
        for k, verdict in tables['verdict'].items():
            if k in db.table('verified'):
                continue
            if verdict['status'] == 'passed':
                raise ValueError('accepted verdict without proof')
            old = db.table('verdict').get(k)
            if old is None or (old['status']=='unknown' and verdict['status']!='unknown'):
                db.put('verdict',k,verdict)
        db.meta['requests'][part['request']] = part['job']
        if part.get('donor_index'):
            db.meta['donor_index'] = part['donor_index']
    db.meta['cursor'] = end
    db.save()
    print('MERGED', lanes, 'lanes, cursor',end,'counts',db.meta['counts'],flush=True)

def test():
    import tempfile
    with tempfile.TemporaryDirectory() as path:
        root=Path(path)/'base'
        db=Store(root)
        db.meta['cursor']=20
        db.meta['import']={'test':True}
        db.put('generated','a0','existing')
        db.save()
        parts=[]
        for lane in range(2):
            work=Path(path)/str(lane)
            shutil.copytree(root,work)
            w=Store(work)
            start=20+lane*4
            name=f'lane-{lane}'
            w.meta['cursor']=start+4
            w.meta['requests'][name]={'start':start,'done':4,'params':{'limit':4}}
            w.put('generated','a1','proved')
            w.put('links','a1',[[str(lane),0,0]])
            w.put('verdict','a1',{'status':'passed'})
            w.put('verified','a1',{'id':'a1','pv':['1a1b']})
            w.save()
            out=Path(path)/f'{lane}.gz'
            export_delta(root,work,name,start,4,out)
            parts.append(out)
        merge(root,parts,20,4,2)
        merge(root,parts,20,4,2)
        m=Store(root)
        assert m.meta['cursor']==28 and len(m.table('verified'))==1
        assert len(m.table('links')['a1'])==2 and m.table('generated')['a0']=='existing'
        assert len(m.meta['requests'])==2
        print('PASS disjoint reservations, deduplication, provenance union and idempotent merge')

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('stage',choices=['worker','merge','test'])
    p.add_argument('--state',type=Path,default=ROOT)
    p.add_argument('--work',type=Path)
    p.add_argument('--output',type=Path)
    p.add_argument('--name')
    p.add_argument('--start',type=int,default=0)
    p.add_argument('--limit',type=int,default=1024)
    p.add_argument('--lanes',type=int,default=8)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('parts',nargs='*',type=Path)
    a=p.parse_intermixed_args()
    if a.stage=='test': test()
    elif a.stage=='worker': worker(a)
    else: merge(a.state,a.parts,a.start,a.limit,a.lanes)
