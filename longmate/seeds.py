"""Deterministic proposals. Only a new native proof can promote a proposal."""
import hashlib
import json
import random
import re
from collections import defaultdict
from pathlib import Path

import shogi

REV = '9403424c70576de5825015c793e708552f4147cc'
SHIDARE = 'a13dc2e06fd6edff4ff553d153626b53fe6ca64c'
GOLD = (shogi.GOLD, shogi.PROM_PAWN, shogi.PROM_LANCE, shogi.PROM_KNIGHT, shogi.PROM_SILVER)
UNPROMOTE = {prom: base for base, prom in enumerate(shogi.PIECE_PROMOTED) if prom}


def key(sfen):
    """Keep turn, promotion, absolute squares and both hands. Ignore move counter."""
    board, turn, hands, *_ = sfen.split()
    mirror = '/'.join(''.join(re.findall(r'\+?.', row)[::-1]) for row in board.split('/'))
    counts = defaultdict(int)
    for n, p in re.findall(r'(\d*)([a-zA-Z])', hands):
        counts[p] += int(n or 1)
    hand = ''.join(str(counts[p]) + p for p in sorted(counts))
    return ' '.join((min(board, mirror), turn, hand))


def donors(root):
    data = Path(root) / 'data/tsumeshogi'
    rows = {}
    motifs = []
    for report in sorted(data.glob('validation_long_*.json')):
        for item in json.loads(report.read_text())['files']:
            n = item['target_plies']
            raw = (data / item['file']).read_bytes()
            if hashlib.sha256(raw).hexdigest() != item['sha256']:
                raise ValueError(item['file'])
            group = []
            for line in raw.decode().splitlines():
                if not line.strip() or line.startswith('#'):
                    continue
                s, moves = line.split(' moves ')
                pv = moves.split()
                if len(pv) != n:
                    raise ValueError('invalid donor length')
                group.append((s, pv))
                # Two-ply sacrifice motifs, indexed relative to the capturing king.
                if pv[0][1] == '*' and pv[0][2:] == pv[1][2:]:
                    m = shogi.Move.from_usi(pv[1])
                    if max(abs(m.from_square//9-m.to_square//9),
                           abs(m.from_square%9-m.to_square%9)) == 1:
                        motifs.append((shogi.Move.from_usi(pv[0]).drop_piece_type,
                                       m.from_square//9-m.to_square//9,
                                       m.from_square%9-m.to_square%9))
            rows[n] = group
    if set(rows) != set(range(15, 70, 2)) or not motifs:
        raise ValueError('incomplete ShogiBoardQ sources')
    return rows, sorted(set(motifs))


def mutate(b, rng):
    # Same initial mobility, different capture, drop and interposition possibilities.
    squares = [i for i, t in enumerate(b.pieces) if t in GOLD]
    rng.shuffle(squares)
    for sq in squares:
        pc = b.piece_at(sq)
        old = UNPROMOTE.get(pc.piece_type, pc.piece_type)
        choices = [x for x in range(1, 6) if x != old and b.pieces_in_hand[1][x]]
        if choices:
            new = rng.choice(choices)
            b.remove_piece_from_hand(new, 1)
            b.add_piece_into_hand(old, 1)
            b.set_piece_at(sq, shogi.Piece(shogi.PIECE_PROMOTED[new] or new, pc.color))
            return True
    return False


def extend(b, motifs, rng):
    # Undo the king's capture of a checking drop. Splice a donor motif onto
    # another position, or construct a predecessor by reversing a new sacrifice.
    k = b.king_squares[1]
    if motifs:
        choices = list(motifs)
    else:
        choices = [(x, dy, dx) for x in (1, 2, 4, 5, 6, 7)
                   for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy]
    rng.shuffle(choices)
    for t, dy, dx in choices:
        y, x = k//9 + dy, k%9 + dx
        if not (0 <= y < 9 and 0 <= x < 9 and b.pieces_in_hand[1][t]):
            continue
        prev = y*9 + x
        if b.pieces[prev]:
            continue
        b.remove_piece_at(k)
        b.set_piece_at(prev, shogi.Piece(shogi.KING, 1))
        b.remove_piece_from_hand(t, 1)
        b.add_piece_into_hand(t, 0)
        drop = shogi.Move(None, k, drop_piece_type=t)
        if not b.is_attacked_by(0, prev) and b.is_legal(drop):
            b.push(drop)
            ok = b.is_check() and b.is_legal(shogi.Move(prev, k))
            b.pop()
            if ok:
                return True
        b.remove_piece_from_hand(t, 0)
        b.add_piece_into_hand(t, 1)
        b.remove_piece_at(prev)
        b.set_piece_at(k, shogi.Piece(shogi.KING, 1))
    return False


def propose(i, sources):
    rows, motifs = sources
    rng = random.Random(i + 600001)
    # Visit all 24 priority lengths once per cycle, including 61.
    cycle, offset = divmod(i, 24)
    n = 15 + 2*((offset*7 + cycle) % 24)
    kind = rng.randrange(100)
    if kind < 48:
        skip = rng.choice((2, 2, 4, 6, 8))
        source = n+skip
        method = 'suffix'
    elif kind < 90 or n == 15:
        source = n
        method = 'mutation'
    else:
        source = n-2
        method = 'splice' if kind < 95 else 'reverse'
    j = rng.randrange(len(rows[source]))
    s, pv = rows[source][j]
    b = shogi.Board(s)
    if method == 'suffix':
        for u in pv[:skip]:
            b.push_usi(u)
    elif method == 'mutation':
        if not mutate(b, rng):
            return None
    elif not extend(b, motifs if method == 'splice' else None, rng):
        return None
    b.move_number = 1
    return [i, n, b.sfen(), method, source, j, 0]
