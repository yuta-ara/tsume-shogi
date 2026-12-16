"""Long mate workflow. The CLI imports only the requested stage."""
import argparse
from importlib import import_module
from pathlib import Path
import json
import time
import fcntl

from store import CONFIG, DATA, ROOT, Store

STAGES = ('generate', 'extract', 'verify', 'score', 'publish')


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage', choices=('migrate', 'all', 'compact', *STAGES))
    p.add_argument('--state', type=Path, default=ROOT)
    p.add_argument('--output', type=Path, default=DATA)
    p.add_argument('--upstream', type=Path, default=Path('upstream'))
    p.add_argument('--batch', help='stable request ID, reuse for resume, change for new material')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--limit', type=int, default=12, help='proposal slots, not number of accepted puzzles')
    p.add_argument('--branches', type=int, default=8)
    p.add_argument('--depth', type=int, default=2)
    p.add_argument('--minimum', type=int, choices=range(11, 62, 2), default=15)
    p.add_argument('--from-verified', action='store_true')
    p.add_argument('--reextract', action='store_true')
    p.add_argument('--retry', action='store_true', help='also try previously inconclusive cases once')
    p.add_argument('--max-checks', type=int, default=0)
    p.add_argument('--keep-work', action='store_true')
    p.add_argument('--rescore', action='store_true')
    p.add_argument('--refresh-metrics', action='store_true')
    p.add_argument('--score-config', type=Path, default=CONFIG/'score.json')
    p.add_argument('--publish-config', type=Path, default=CONFIG/'publish.json')
    return p


def main(argv=None):
    p = parser()
    a = p.parse_args(argv)
    if a.stage in ('all', 'generate') and not a.batch:
        p.error('set --batch to a stable name')
    if a.jobs < 1 or a.limit < 1 or min(a.branches, a.depth, a.max_checks) < 0 or a.depth > 32:
        p.error('invalid resource limits')
    if a.from_verified and a.stage != 'extract':
        p.error('--from-verified is for extract only')
    a.state.mkdir(exist_ok=True, parents=True)
    # Directory lock avoids a persistent lock file and concurrent writers on Linux.
    import os
    fd = os.open(a.state, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = Store(a.state)
        if a.stage != 'migrate' and not db.meta.get('import'):
            p.error('run migrate before using this store')
        for stage in STAGES if a.stage == 'all' else [a.stage]:
            start = time.monotonic()
            if stage == 'migrate':
                from migrate import migrate
                result = migrate(db)
            elif stage == 'compact':
                from verify import compact
                compact(db)
                result = db.meta['counts']
            else:
                result = getattr(import_module(stage), stage)(db, a)
            print(json.dumps(dict(stage=stage, seconds=round(time.monotonic()-start, 3),
                                  result=result, counts=db.meta.get('counts', {}))), flush=True)
    finally:
        os.close(fd)


if __name__ == '__main__':
    main()
