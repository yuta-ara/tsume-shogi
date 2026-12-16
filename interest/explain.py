"""Resolve one audited puzzle, including witnesses, by unique ID or its prefix."""
import argparse
import json
from common import ROOT, unpack, sha, flip, mirror


def explain(prefix):
    meta=json.loads((ROOT/'ranking.json').read_bytes())
    matches=[]
    for file,digest in meta['files']:
        path=ROOT/'ranks'/file
        if sha(path.read_bytes())!=digest:raise ValueError('rerun score')
        matches.extend(r for r in unpack(path,meta['version']) if r['id'].startswith(prefix))
    if len(matches)!=1:raise ValueError(f'{len(matches)} matches, specify a unique prefix')
    rank=matches[0]
    key=rank['id']
    for path in sorted((ROOT/'axes').glob('*.gz')):
        if not any(r['id']==key and r['version']==rank['version'] for r in unpack(path)):continue
        def find(stage):
            return next(r for r in unpack(ROOT/stage/path.name) if r['id']==key)
        feature=find('features')
        raw=find('light')
        branches=ROOT/'deep'/path.name
        extra=None
        if branches.exists() and not json.loads((ROOT/'evaluation.json').read_bytes())['light_only']:
            extra=next(v for k,h,v in unpack(branches) if k==key)
        return dict(score=rank,calibration=meta['refs'][str(rank['plies'])],shard=path.name,
                    original_sfen=mirror(raw['s']) if raw['mirror'] else raw['s'],
                    original_pv=list(map(flip,raw['pv'])) if raw['mirror'] else raw['pv'],
                    features=feature,canonical=raw,probes=extra)
    raise ValueError('stale ranks, rerun score')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('id')
    print(json.dumps(explain(p.parse_args().id),indent=2,ensure_ascii=False))
