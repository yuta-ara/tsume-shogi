"""Import existing evidence once. Never infer proof from a score or run a solver."""
import json
from pathlib import Path

from identity import identity, SHIDARE
from store import DATA, catalog, digest


def migrate(db):
    if db.meta.get('import'):
        return db.meta['import']
    if db.meta['shards']:
        raise ValueError('migration requires an empty store')
    queue = json.loads(Path('.longmate/queue.json').read_bytes())
    for r in catalog():
        k = identity(r['sfen'])
        if (k != r['id'] or k in db.table('verified') or
                r['verification']['status'] != 'verified' or r['verification']['removals'] <= 0):
            raise ValueError(f'cannot import {k}')
        db.put('verified', k, {**{a: r[a] for a in ('id', 'sfen', 'plies', 'source', 'pv',
                                                      'verification', 'solver_nodes')}, 'engine': SHIDARE})
        db.put('metrics', k, r['features'])
    for i, n, s, method, donor, row, attempt in queue['retry']:
        k = identity(s)
        if k in db.table('verified') or k in db.table('verdict'):
            raise ValueError('legacy queue collision')
        db.put('verdict', k, dict(status='unknown', reason='legacy_budget', attempts=attempt))
    db.meta['cursor'] = queue['cursor']
    db.meta['import'] = dict(verified=len(db.table('verified')), retry=len(queue['retry']),
                             manifest_sha256=digest((DATA/'manifest.json').read_bytes()))
    db.save()
    return db.meta['import']
