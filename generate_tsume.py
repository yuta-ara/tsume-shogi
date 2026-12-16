"""Offline strict bounded tsume generator. Never run on Cloudflare.
Requires cshogi. All remaining material belongs to the defender.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import time
import cshogi

ORDER = "RBGSNLP"
TOTAL = Counter(dict(R=2, B=2, G=4, S=4, N=4, L=4, P=18))
BLACK, WHITE = cshogi.BLACK, cshogi.WHITE

def sfen(cells, hand, turn="b"):
    rest = TOTAL.copy()
    for p in cells.values():
        if p.upper() != "K":
            rest[p.upper()] -= 1
    rest.subtract(hand)
    if min(rest.values()) < 0:
        raise ValueError("invalid inventory")
    rows = []
    for y in range(9):
        row, empty = "", 0
        for x in range(9):
            p = cells.get((x,y))
            if p is None:
                empty += 1
            else:
                row += (str(empty) if empty else "") + p
                empty = 0
        rows.append(row + (str(empty) if empty else ""))
    h = ""
    for counts, lower in [(hand, False), (rest, True)]:
        for p in ORDER:
            n = counts[p]
            if n:
                h += (str(n) if n > 1 else "") + (p.lower() if lower else p)
    return "/".join(rows) + " " + turn + " " + (h or "-") + " 1"

def position(cells, hand):
    # Reject pre-existing check on either king and dead pieces / double pawns.
    for (x,y), p in cells.items():
        if (p in "PL" and y == 0) or (p == "N" and y < 2):
            return None
        if (p in "pl" and y == 8) or (p == "n" and y > 6):
            return None
        if p in "Pp" and sum(q == p and xx == x for (xx,yy),q in cells.items()) > 1:
            return None
    try:
        b = cshogi.Board(sfen(cells, hand))
        if b.is_check():
            return None
        # Do not construct an invalid side-to-move position for the search.
        if cshogi.Board(sfen(cells, hand, "w")).is_check() or not b.is_ok():
            return None
        return b
    except (ValueError, RuntimeError):
        return None

class BudgetExceeded(Exception):
    pass

class Solver:
    def __init__(self, budget=40000):
        self.budget = budget
        self.nodes = 0
        self.cache = {}

    def distance(self, board, depth):
        """Minimax mate distance <= depth, else None. Attacker must check."""
        key = (board.sfen().rsplit(" ",1)[0], depth)
        if key in self.cache:
            return self.cache[key]
        self.nodes += 1
        if self.nodes > self.budget:
            raise BudgetExceeded()
        black = board.turn == BLACK
        if not black and not board.is_check():
            return None
        moves = list(board.legal_moves)
        if not moves:
            return 0 if not black and board.is_check() else None
        if depth == 0:
            return None
        best = None
        if black:
            checking=set(board.check_moves)
            moves=[move for move in moves if move in checking]
        for move in moves:
            board.push(move)
            try:
                d = self.distance(board, depth-1) if not black or board.is_check() else None
            finally:
                board.pop()
            if black:
                if d is not None:
                    best = d+1 if best is None else min(best,d+1)
                    if best == 1:
                        break
            else:
                if d is None:
                    self.cache[key] = None
                    return None
                best = d+1 if best is None else max(best,d+1)
        self.cache[key] = best
        return best

    def certify(self, board, depth):
        """Unique checking attack at every branch within its remaining bound.
        Reject any longest defense line ending with surplus attacker hand.
        Returns (principal variation, empty hand on all longest lines) or None.
        """
        if depth == 0:
            if board.turn != WHITE or not board.is_check() or list(board.legal_moves):
                return None
            return ([], not any(board.pieces_in_hand[BLACK]))
        black = board.turn == BLACK
        choices = []
        moves=list(board.legal_moves)
        if black:
            checking=set(board.check_moves)
            moves=[move for move in moves if move in checking]
        for move in moves:
            board.push(move)
            try:
                d = self.distance(board, depth-1) if not black or board.is_check() else None
                if d is None:
                    if not black:
                        return None
                    continue
                choices.append((move,d))
            finally:
                board.pop()
        if not choices or (black and len(choices)!=1):
            return None
        longest = max(d for _,d in choices)
        pv, clean = None, True
        for move,d in choices:
            board.push(move)
            try:
                # Use the original remaining budget, not just the shortest
                # mate length, for checking alternatives on shorter defenses.
                result = self.certify(board, depth-1 if black else d)
            finally:
                board.pop()
            if result is None:
                return None
            line, empty = result
            if d == longest:
                clean = clean and empty
                if pv is None:
                    pv = [cshogi.move_to_usi(move)] + line
        return (pv, clean) if pv is not None else None

def identity(cells, hand):
    a = sfen(cells,hand)
    b = sfen({(8-x,y):p for (x,y),p in cells.items()},hand)
    return sha256(min(a,b).encode()).hexdigest()

def verify(cells, hand, length, budget):
    board = position(cells,hand)
    if board is None:
        return None
    solver = Solver(budget)
    if solver.distance(board,length) != length:
        return None
    proof = solver.certify(board,length)
    if proof is None or not proof[1] or len(proof[0]) != length:
        return None
    # Any mate within the target length after removing an individual piece
    # is rejected. Removed material goes to the defender's hand.
    for square,p in cells.items():
        if p in "Kk":
            continue
        reduced = dict(cells)
        del reduced[square]
        other = position(reduced,hand)
        if other is not None and Solver(budget).distance(other,length) is not None:
            return None
    for p,n in hand.items():
        if n:
            reduced = hand.copy()
            reduced[p] -= 1
            other = position(cells,reduced)
            if other is not None and Solver(budget).distance(other,length) is not None:
                return None
    return {"id":identity(cells,hand),"sfen":board.sfen(),"plies":length,
            "pv":proof[0],"verification":"bounded-unique-minimal-v1"}

def candidate(rng, length):
    kx,ky = rng.randrange(9),rng.randrange(3)
    cells = {(kx,ky):"k", (8,8):"K"}
    nearby = [(x,y) for y in range(min(9,ky+5))
              for x in range(max(0,kx-3),min(9,kx+4))
              if (x,y) not in cells]
    remaining = TOTAL.copy()
    hand = Counter()
    for xy in rng.sample(nearby,rng.randint(1,3 if length==1 else 4)):
        p = rng.choice([p for p in "RBGGSNLP" if remaining[p]])
        cells[xy] = p
        remaining[p] -= 1
    for _ in range(rng.randint(0,1 if length==1 else 2)):
        p = rng.choice([p for p in "RBGGSNLP" if remaining[p]])
        hand[p] += 1
        remaining[p] -= 1
    return cells,hand

def generate(length,count,trials,seed,budget,seen,output):
    rng = random.Random(seed+length)
    accepted, exhausted = 0,0
    start = time.monotonic()
    for i in range(trials):
        if accepted >= count:
            break
        cells,hand = candidate(rng,length)
        key = identity(cells,hand)
        if key in seen:
            continue
        try:
            row = verify(cells,hand,length,budget)
        except BudgetExceeded:
            exhausted += 1
            continue
        if row:
            accepted += 1
            seen.add(key)
            print(json.dumps(row,ensure_ascii=False),flush=True)
            if output:
                with output.open("a",encoding="utf-8") as file:
                    file.write(json.dumps(row,ensure_ascii=False)+"\n")
    print(json.dumps({"plies":length,"accepted":accepted,"trials":i+1,
                      "budget_rejected":exhausted,"seconds":round(time.monotonic()-start,2)}),flush=True)
    return accepted

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plies",type=int,nargs="+",default=[1,3])
    p.add_argument("--count",type=int,default=10)
    p.add_argument("--trials",type=int,default=10000)
    p.add_argument("--seed",type=int,default=20261215)
    p.add_argument("--budget",type=int,default=40000)
    p.add_argument("--output",type=Path)
    args = p.parse_args()
    if any(n<1 or n%2==0 or n>11 for n in args.plies) or min(args.count,args.trials,args.budget)<1:
        p.error("positive count/trials/budget; odd plies 1..11")
    seen = set()
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        if args.output.exists():
            with args.output.open(encoding="utf-8") as file:
                seen.update(json.loads(line)["id"] for line in file if line.strip())
    for length in args.plies:
        generate(length,args.count,args.trials,args.seed,args.budget,seen,args.output)

if __name__ == "__main__":
    main()
