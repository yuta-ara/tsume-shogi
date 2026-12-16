"""Stage 5. Materialize an immutable game catalog, then switch the manifest."""
from collections import Counter, defaultdict
import json

from identity import REV, SHIDARE
from store import atomic, digest, encode


def publish(db, a):
    policy = json.loads(a.publish_config.read_bytes())
    verified, scores, metrics = db.table('verified'), db.table('scores'), db.table('metrics')
    version = db.meta['scoring']['version']
    groups = defaultdict(list)
    for k, proof in verified.items():
        if proof['verification']['status'] != 'verified' or k != proof['id']:
            raise ValueError(k)
        score = scores.get(k)
        if not score or score['version'] != version or sum(score['points'].values()) != score['total']:
            raise ValueError('Missing or inconsistent score. Finish stage 4 before publishing.')
        groups[proof['plies']].append(k)
    manifest = dict(version=1, source=REV, engine=SHIDARE, score_version=version, total=0, groups=[])
    counts, methods = Counter(), Counter()
    for n, ids in sorted(groups.items()):
        limit = policy['limits'].get(str(n), policy['default_limit'])
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError(f'invalid limit for {n}')
        ids = sorted(ids, key=lambda k: (-scores[k]['total'], k))[:limit]
        if not ids:
            continue
        batches = []
        for start in range(0, len(ids), 100):
            rows = []
            for k in ids[start:start+100]:
                p = verified[k]
                row = {x: p[x] for x in ('id', 'sfen', 'plies', 'pv', 'source', 'solver_nodes', 'verification')}
                row.update(features=metrics[k], interest_score=scores[k]['total'])
                methods[row['source'][0]] += 1
                rows.append(row)
            raw = encode(rows)
            name = f'ply{n:02}-{digest(raw)[:16]}.json'
            path = a.output/name
            if not path.exists() or path.read_bytes() != raw:
                atomic(path, raw)
            batches.append(dict(file=name, count=len(rows), first=start+1, last=start+len(rows), bytes=len(raw)))
        manifest['groups'].append(dict(plies=n, count=len(ids), batches=batches))
        counts[n] = len(ids)
        manifest['total'] += len(ids)
    if not counts:
        raise ValueError('refusing to replace a game with an empty catalog')
    report = dict(total=manifest['total'], verified=len(verified), by_length=counts,
                  accepted_by_method=methods, score_version=version, policy=policy)
    for name, value in [('report', report), ('manifest', manifest)]:
        path = a.output/(name+'.json')
        if not path.exists() or path.read_bytes() != encode(value):
            atomic(path, encode(value))
    return report
