"""Stage 2. Replay recorded lines only. Never launch a search."""
from collections import defaultdict
import shogi

from identity import identity

VERSION = 1


def positions(item, minimum):
    # A line is [parent line number, absolute divergence ply, replacement moves].
    lines = item['lines']
    children = defaultdict(list)
    for i, (parent, offset, moves) in enumerate(lines):
        if (i == 0 and (parent, offset) != (-1, 0)) or (i and not 0 <= parent < i):
            raise ValueError('invalid branch parent')
        children[parent].append(i)

    def walk(index, prefix):
        _, offset, tail = lines[index]
        if offset > len(prefix) or offset < 0:
            raise ValueError('branch outside parent')
        moves = prefix[:offset]+tail
        if len(moves) % 2 == 0:
            raise ValueError('mate must end with an attack')
        b = shogi.Board(item['sfen'])
        for ply, m in enumerate(moves):
            remaining = len(moves)-ply
            # Never impose a different branch's remaining length on its common prefix.
            if (not index or ply > offset) and ply % 2 == 0 and minimum <= remaining <= 61:
                s = b.sfen().rsplit(' ', 1)[0]+' 1'
                yield s, remaining, index, ply, moves[:ply]
            b.push_usi(m)
        for child in children[index]:
            yield from walk(child, moves)

    if lines:
        yield from walk(0, [])
    elif item['status'] == 'unknown':
        # A trace timeout says nothing about the root's mathematical suitability.
        yield item['sfen'], item['target'], -1, 0, []


def extract(db, a):
    total = before = len(db.table('candidate'))
    scanned = 0
    roots = db.table('verified') if a.from_verified else db.table('material')
    stamp = f'{VERSION}/{a.minimum}/'+('verified' if a.from_verified else 'raw')
    for root, item in sorted(list(roots.items())):
        if not a.from_verified and a.batch and item['batch'] != a.batch:
            continue
        if not a.reextract and stamp in db.table('extracted').get(root, []):
            continue
        if a.from_verified:
            item = dict(item, lines=[[-1, 0, item['pv']]])
        for s, n, line, ply, path in positions(item, a.minimum):
            k = identity(s)
            link = [root, line, ply]
            old = db.table('links').get(k, [])
            if link not in old:
                db.put('links', k, old+[link])
            if k in db.table('verified') or k in db.table('candidate') or k in db.table('verdict'):
                continue
            db.put('candidate', k, dict(sfen=s, plies=n, source=item['source'], origin=link,
                                        path=path, base='proof' if a.from_verified else 'proposal'))
            total += 1
        db.put('extracted', root, sorted(set(db.table('extracted').get(root, [])) | {stamp}))
        scanned += 1
        if scanned % 256 == 0:
            db.save()
    db.save()
    return dict(roots=scanned, new=total-before)
