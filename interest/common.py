"""Read-only inputs. Cache chunks are gzip JSONL with a versioned header."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

ROOT = Path('.interest')
GAME = Path('data/selected')
HERE = Path(__file__).resolve().parent
SHIDARE = 'a13dc2e06fd6edff4ff553d153626b53fe6ca64c'


def dump(x):
    return (json.dumps(x, ensure_ascii=False, separators=(',', ':'), allow_nan=False)+'\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)


def pack(path, tag, rows):
    write(path, gzip.compress(dump(tag)+b''.join(map(dump, rows)), compresslevel=4, mtime=0))


def unpack(path, tag=None):
    if not path.is_file():
        return None
    with gzip.open(path, 'rb') as f:
        if json.loads(f.readline()) != tag and tag is not None:
            return None
        return [json.loads(x) for x in f]


def flip(m):
    return m.translate(str.maketrans('123456789', '987654321'))


def mirror(s):
    b, rest = s.split(' ', 1)
    return '/'.join(''.join(re.findall(r'\+?.', row)[::-1]) for row in b.split('/'))+' '+rest


def canon(r, full):
    s, pv = r['sfen'], r['pv']
    mirrored = (mirror(s), list(map(flip,pv))) < (s,pv)
    orient = flip if mirrored else str
    hints = []
    node = r.get('tree') or {}
    for i in range(0, len(pv), 2):
        moves = node.get('moves', {})
        hints.append({orient(m):orient(d['reply']['move']) for m,d in moves.items()
                      if d.get('kind')=='wrong' and (d.get('reply') or {}).get('move')})
        if i+1 < len(pv):
            node = next((x['next'] for x in moves.get(pv[i], {}).get('replies',[])
                         if x['move']==pv[i+1]), {})
    if full and r.get('engine') != SHIDARE:
        raise ValueError('unexpected proof engine')
    if len(pv)!=r['plies'] or (isinstance(r['verification'],dict) and r['verification']['status']!='verified'):
        raise ValueError(r['id'])
    return dict(id=r['id'], s=mirror(s) if mirrored else s, pv=list(map(orient,pv)), mirror=mirrored,
                full=full, hints=hints, nodes=r.get('solver_nodes_proof',r.get('solver_nodes',0)),
                ties=r['verification'].get('ties') if full else None)


def sources():
    for name in ('interest-v4','interest-v4-left','generated-python-qualified'):
        root=Path('data')/name
        if not (root/'manifest.json').exists():
            continue
        for g in json.loads((root/'manifest.json').read_bytes())['groups']:
            for b in g['batches']:
                yield name+'-'+Path(b['file']).stem,root/b['file'],False
    db=Path('.longmate/v2')
    meta=json.loads((db/'index.json').read_bytes())
    for bucket, digest in meta['shards']['verified'].items():
        yield 'dfpn-'+bucket,db/'verified'/f'{bucket}-{digest}.jsonl.gz',True


def read_source(path, full):
    raw=path.read_bytes()
    if full:
        data=gzip.decompress(raw)
        if sha(data)!=path.name.split('-')[1].split('.')[0]:
            raise ValueError('damaged proof shard')
        return [canon(json.loads(line)[1],True) for line in data.splitlines()]
    return [canon(r,False) for r in json.loads(raw)]


def bids(m, attack, exits, before):
    # Observable hypotheses. The ranker can recalibrate these from the cached choices.
    u, captured, routes=m
    return [int(u[:2]==attack[:2]),int(u[2:4]==attack[2:4]),int(bool(captured)),
            int(u.endswith('+')),int(routes < len(before)),int(routes<=len(exits))]


def lure_order(obs, attack, weights):
    before, exits, checks=obs[1],obs[2],obs[4]
    options=[(sum(w*b for w,b in zip(weights,bids(x,attack,exits,before),strict=True)),x[0])
             for x in checks if x[0]!=attack]
    return sorted(options,reverse=True)
