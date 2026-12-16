"""Stage 1. Persist raw mate search traces, even when the root has other solutions."""
from identity import identity, REV, SHIDARE
from native import requests, budget
from seeds import donors, propose


def generate(db, a):
    params = dict(limit=a.limit, branches=a.branches, depth=a.depth, donor=REV, engine=SHIDARE)
    job = db.meta['requests'].setdefault(a.batch, dict(params=params, start=db.meta['cursor'], done=0))
    if job['params'] != params:
        raise ValueError('batch exists with other parameters, use another --batch')
    if job['done'] == a.limit:
        return job
    sources = donors(a.upstream)
    if db.meta.get('donor_index') != REV:
        for group in sources[0].values():
            for s, _ in group:
                db.put('donors', identity(s), True)
        db.meta['donor_index'] = REV
    tasks = []

    def chunks():
        while job['done'] < a.limit:
            tasks.clear()
            lines = []
            job['chunk'] = min(32, a.limit-job['done'])
            for _ in range(job['chunk']):
                i = db.meta['cursor']
                db.meta['cursor'] += 1
                task = propose(i, sources)
                if task is None:
                    continue
                i, n, s, method, donor, row, _ = task
                k = identity(s)
                if k in db.table('material') or k in db.table('generated') or any(k == t[0] for t in tasks):
                    continue
                cap, ms = budget(n)
                tasks.append((k, dict(sfen=s, target=n, source=[method, donor, row, i],
                                      batch=a.batch, cap=cap, ms=ms)))
                lines.append(f'{n} {cap} {ms} {a.branches} {a.depth} {s}')
            yield lines

    for results in requests('material', chunks(), a.jobs):
        for (k, item), result in zip(tasks, results, strict=True):
            header, *lines = result.split('|')
            status, nodes, missed = header.split()
            trace = []
            for line in lines:
                parent, offset, *moves = line.split()
                trace.append([int(parent), int(offset), moves])
            db.put('material', k, dict(item, status=status, nodes=int(nodes),
                                       uncertain_branches=int(missed), lines=trace))
            db.put('generated', k, status)
        job['done'] += job.pop('chunk')
        job['stored'] = job.get('stored', 0)+len(tasks)
        db.save()
    return job
