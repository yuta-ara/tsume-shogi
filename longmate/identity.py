from hashlib import sha256
from collections import defaultdict
import re

REV = '9403424c70576de5825015c793e708552f4147cc'
SHIDARE = 'a13dc2e06fd6edff4ff553d153626b53fe6ca64c'
def key(sfen):
    """Keep turn, promotion, absolute squares and both hands. Ignore move counter."""
    board, turn, hands, *_ = sfen.split()
    mirror = '/'.join(''.join(re.findall(r'\+?.', row)[::-1]) for row in board.split('/'))
    counts = defaultdict(int)
    for n, p in re.findall(r'(\d*)([a-zA-Z])', hands):
        counts[p] += int(n or 1)
    hand = ''.join(str(counts[p]) + p for p in sorted(counts))
    return ' '.join((min(board, mirror), turn, hand))


def identity(sfen):
    return sha256(key(sfen).encode()).hexdigest()
