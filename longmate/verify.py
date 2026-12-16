"""Stage 3. Verify candidates once. No features, scores or game output."""
from collections import Counter
import json
from pathlib import Path
from identity import SHIDARE, identity
from native import requests, budget
from store import catalog


def external_ids():
    for name in ('interest-v4', 'interest-v4-left', 'generated-python-qualified'):
        root = Path('data')/name
        if (root/'manifest.json').exists():
            for r in catalog(root):
                yield identity(r['sfen'])


def compact(db):
    # Only passed puzzles keep diagrams. An unknown gets a replay recipe, not a PV.
    for k, r in list(db.table('candidate').items()):
        verdict = db.table('verdict').get(k)
        if not verdict:
            continue
        if verdict['status'] == 'unknown' and 'origin' in r:
            db.put('retry', k, {x: v for x, v in r.items() if x != 'sfen'})
        else:
            db.put('retry', k, None)
        db.put('candidate', k, None)
    for k in list(db.table('material')):
        if any(x.endswith('/raw') for x in db.table('extracted').get(k, [])):
            db.put('material', k, None)
    db.save()


def retry_inputs(db, a):
    # Replay edits and the known prefix only. Never run another stage 1 search.
    import shogi
    from seeds import donors, propose
    raw = None
    for k, r in db.table('retry').items():
        if r['base'] == 'proposal':
            if raw is None:
                raw = donors(a.upstream)
            sfen = propose(r['source'][3], raw)[2]
        else:
            sfen = db.table('verified')[r['origin'][0]]['sfen']
        b = shogi.Board(sfen)
        for move in r['path']:
            b.push_usi(move)
        yield k, dict(r, sfen=b.sfen().rsplit(' ', 1)[0]+' 1')
    for i, n, s, method, donor, row, _ in json.loads(Path('.longmate/queue.json').read_bytes())['retry']:
        k = identity(s)
        if db.table('verdict').get(k, {}).get('status') == 'unknown':
            yield k, dict(sfen=s, plies=n, source=[method, donor, row, i])


def verify(db, a):
    verdicts, proofs = db.table('verdict'), db.table('verified')
    todo = [(k, r) for k, r in sorted(db.table('candidate').items(), key=lambda item: item[0] in verdicts)
            if k not in proofs and (k not in verdicts or
                                    (a.retry and verdicts[k]['status'] == 'unknown'))]
    # A matrix worker owns only candidates extracted from its reserved proposal batch.
    if a.batch:
        roots = {k for k, r in db.table('material').items() if r.get('batch') == a.batch}
        todo = [(k, r) for k, r in todo if r.get('origin', [None])[0] in roots]
    if a.retry:
        if a.batch:
            raise ValueError('batch-scoped verification cannot retry historical candidates')
        todo = list(dict(todo + [(k, r) for k, r in retry_inputs(db, a)
                                 if verdicts[k]['status'] == 'unknown']).items())
    if a.max_checks:
        todo = todo[:a.max_checks]
    blocked = set(external_ids()) | set(db.table('donors')) if todo else set()
    stats, micros = Counter(), Counter()
    tasks = []

    def chunks():
        for start in range(0, len(todo), 64):
            tasks.clear()
            queries = []
            for k, r in todo[start:start+64]:
                if identity(r['sfen']) != k:
                    raise ValueError('candidate ID mismatch')
                if k in blocked:
                    db.put('retry', k, None)
                    db.put('verdict', k, dict(status='failed', reason='exact_or_mirror'))
                    stats['exact_or_mirror'] += 1
                    continue
                attempt = verdicts.get(k, {}).get('attempts', 0)
                n = r['plies']
                cap, ms = budget(n, attempt)
                queries.append(f"{n} {cap} {ms} {r['sfen']}")
                tasks.append((k, r, attempt))
            yield queries

    for results in requests('check', chunks(), a.jobs):
        for (k, r, attempt), line in zip(tasks, results, strict=True):
            reason, nodes, cuts, ties, us, *pv = line.split()
            if not reason.startswith('unknown_'):
                db.put('retry', k, None)
            stats[reason] += 1
            micros[reason] += int(us)
            if reason == 'accepted':
                if len(pv) != r['plies'] or int(cuts) <= 0:
                    raise ValueError('bad engine proof')
                db.put('verified', k, dict(r, id=k, pv=pv, engine=SHIDARE, solver_nodes=int(nodes),
                    verification=dict(status='verified', removals=int(cuts), ties=int(ties))))
                status = 'passed'
            elif reason.startswith('unknown_'):
                status = 'unknown'
            elif reason in {'invalid', 'initial_check', 'no_mate', 'too_long', 'shorter',
                            'alternate_final', 'alternate_attack', 'removable', 'surplus'}:
                status = 'failed'
            else:
                raise ValueError('unknown engine response '+reason)
            db.put('verdict', k, dict(status=status, reason=reason, attempts=attempt+1,
                                     nodes=int(nodes), us=int(us)))
        db.save()
    if not a.keep_work:
        compact(db)
    return dict(outcomes=dict(stats), engine_us=dict(micros), verified=len(proofs))
