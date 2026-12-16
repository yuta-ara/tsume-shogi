"""Generate, certify and append new positions. Run from the repository root."""
import argparse
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import threading
import time

from seeds import REV, SHIDARE, key, donors, propose

OUT = Path('data/longmate')
STATE = Path('.longmate')
TARGET = 10000
FEATURES = 'first sacrifices exchanges blocks nonpromotions limited_drops limited_moves king_steps surprises alternatives'.split()
local = threading.local()
processes = []


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':')) + '\n'


def read(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def records(root):
    for g in read(root/'manifest.json', {'groups': []})['groups']:
        for b in g['batches']:
            yield from json.loads((root/b['file']).read_text())


def worker():
    local.engine = subprocess.Popen(['./check'], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, text=True)
    processes.append(local.engine)


def certify(task):
    i, n, s, method, donor, row, attempt = task
    cap = (35000 if n < 45 else 75000) * 3**attempt
    engine = local.engine
    print(n, cap, 700 * 3**attempt, s, file=engine.stdin, flush=True)
    status, nodes, cuts, ties, us, *rest = engine.stdout.readline().split()
    if status != 'accepted':
        return status, int(us), None
    values = list(map(int, rest[:10]))
    pv = rest[10:]
    if len(pv) != n or not int(cuts):
        raise RuntimeError('broken engine record')
    first, sac, exchange, block, decline, drop, move, walk, surprise, tries = values
    score = (8*(first >= 3) + 7*sac + max(0, 10-2*exchange) + 4*block +
             9*decline + 3*drop + 3*move + walk + 3*surprise + min(30, tries))
    return status, int(us), {
        'id': sha256(key(s).encode()).hexdigest(), 'sfen': s, 'pv': pv, 'plies': n,
        'source': [method, donor, row, i], 'solver_nodes': int(nodes),
        'interest_score': score, 'features': dict(zip(FEATURES, values)),
        'verification': {'status': 'verified', 'removals': int(cuts), 'ties': int(ties)}
    }


def append(manifest, additions):
    groups = {g['plies']: g for g in manifest['groups']}
    by_n = defaultdict(list)
    for r in additions:
        by_n[r['plies']].append(r)
    for n, rows in by_n.items():
        g = groups.setdefault(n, dict(plies=n, count=0, batches=[]))
        rows.sort(key=lambda r: -r['interest_score'])
        for i in range(0, len(rows), 100):
            chunk = rows[i:i+100]
            data = dump(chunk).encode()
            name = f'ply{n:02}-{sha256(data).hexdigest()[:16]}.json'
            (OUT/name).write_bytes(data)
            g['batches'].append(dict(file=name, count=len(chunk), first=g['count']+1,
                                     last=g['count']+len(chunk), bytes=len(data)))
            g['count'] += len(chunk)
            manifest['total'] += len(chunk)
    manifest['groups'] = [groups[k] for k in sorted(groups)]
    (OUT/'manifest.json').write_text(dump(manifest))


def publish(total):
    def git(*args):
        subprocess.run(['git', *args], check=True)
    git('add', '--', str(OUT), str(STATE))
    git('commit', '-m', f'Checkpoint {total}/{TARGET} native-verified long mates')
    for attempt in range(3):
        git('pull', '--rebase', 'origin', 'main')
        if not subprocess.call(['git', 'push', 'origin', 'HEAD:main']):
            return
        time.sleep(3)
    raise RuntimeError('could not push checkpoint')


def run(a):
    start = time.monotonic()
    OUT.mkdir(parents=True, exist_ok=True)
    STATE.mkdir(exist_ok=True)
    manifest = read(OUT/'manifest.json', dict(version=1, source=REV, engine=SHIDARE,
                                              total=0, groups=[]))
    initial = manifest['total']
    if initial >= TARGET:
        return
    sources = donors(a.upstream)
    known = {key(s) for group in sources[0].values() for s, _ in group}
    for name in ['interest-v4', 'interest-v4-left', 'generated-python-qualified', 'longmate']:
        for r in records(Path('data')/name):
            known.add(key(r['sfen']))
    state = read(STATE/'queue.json', dict(cursor=0, retry=[]))
    cursor = state['cursor']
    retry = deque(state['retry'])
    staged = {key(t[2]) for t in retry}
    results, micros, methods = Counter(), Counter(), Counter()
    added, batch = [], []
    last = start
    def checkpoint():
        nonlocal last
        old = {b["file"] for g in manifest["groups"] for b in g["batches"]}
        append(manifest, batch)
        fresh = [b["file"] for g in manifest["groups"] for b in g["batches"] if b["file"] not in old]
        (STATE/'queue.json').write_text(dump(dict(cursor=cursor, retry=list(retry))))
        elapsed = time.monotonic()-start
        report = dict(run=os.getenv('GITHUB_RUN_ID', 'local'), initial=initial,
                      total=manifest['total'], target=TARGET, remaining=TARGET-manifest['total'],
                      new=len(added), by_length=dict(Counter(added)), outcomes=dict(results),
                      engine_us=dict(micros), accepted_by_method=dict(methods),
                      elapsed_seconds=round(elapsed, 3), new_per_second=round(len(added)/elapsed, 3),
                      pending=len(retry), cursor=cursor)
        (OUT/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        (STATE/(report['run']+'-'+str(initial)+'.json')).write_text(dump(report))
        print('CHECKPOINT', dump(report), flush=True)
        if batch:
            subprocess.run(['node', 'longmate/replay.cjs', str(OUT), *fresh],
                           check=True)
        if a.push:
            publish(manifest['total'])
        batch.clear()
        last = time.monotonic()

    with ThreadPoolExecutor(a.jobs, initializer=worker) as pool:
        while len(added) < min(a.limit, TARGET-initial) and time.monotonic()-start < a.seconds:
            tasks = []
            count = min(64, TARGET-initial-len(added), a.limit-len(added))
            if retry and cursor//64 % 12 == 5:
                tasks.append(retry.popleft())
            while len(tasks) < count:
                task = propose(cursor, sources)
                cursor += 1
                if not task:
                    results['proposal_unavailable'] += 1
                    continue
                k = key(task[2])
                if k in known or k in staged:
                    results['exact_or_mirror'] += 1
                    continue
                staged.add(k)
                tasks.append(task)
            for task, (status, us, row) in zip(tasks, pool.map(certify, tasks)):
                results[status] += 1
                micros[status] += us
                if status.startswith('unknown_'):
                    task[-1] = min(2, task[-1]+1)
                    retry.append(task)
                if row:
                    batch.append(row)
                    methods[task[3]] += 1
                    added.append(row['plies'])
            if len(batch) >= (2000 if manifest['total'] else 280) or time.monotonic()-last > 90:
                checkpoint()
    if batch or manifest['total'] == initial:
        checkpoint()
    if not added:
        raise RuntimeError('zero additions while below target')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--upstream', required=True)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--limit', type=int, default=TARGET)
    p.add_argument('--seconds', type=int, default=2700)
    p.add_argument('--push', action='store_true')
    try:
        run(p.parse_args())
    finally:
        for proc in processes:
            proc.stdin.close()
            proc.wait()
