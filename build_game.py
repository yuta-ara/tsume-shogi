"""Generate the static game tree using cshogi, with no runtime backend."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
import cshogi
from generate_tsume import candidate, verify, position, Solver, BudgetExceeded, identity, BLACK, WHITE

def tree(board, depth, solver, extra=2):
    # Every legal defending move is examined; the game uses a longest defense.
    assert board.turn == BLACK
    moves = {}
    wins = []
    for move in list(board.legal_moves):
        usi = cshogi.move_to_usi(move)
        board.push(move)
        try:
            if not board.is_check():
                moves[usi] = {"kind":"noncheck"}
                continue
            after = board.sfen()
            d = solver.distance(board, depth-1)
            if d is None:
                # Stronger filter: reject alternative mates up to extra plies.
                if solver.distance(board, depth-1+extra) is not None:
                    raise ValueError("extended alternate mate")
                reply = None
                for m in list(board.legal_moves):
                    board.push(m)
                    try:
                        escape = solver.distance(board, max(0,depth-2)) is None
                        if escape:
                            reply = {"move":cshogi.move_to_usi(m),"sfen":board.sfen()}
                    finally:
                        board.pop()
                    if reply:
                        break
                moves[usi] = {"kind":"wrong","sfen":after,"reply":reply}
                continue
            wins.append(usi)
            defenses = list(board.legal_moves)
            if not defenses:
                if d != 0 or any(board.pieces_in_hand[BLACK]):
                    raise ValueError("mate with surplus hand")
                moves[usi] = {"kind":"mate","sfen":after}
                continue
            branches=[]
            for m in defenses:
                board.push(m)
                try:
                    remaining=solver.distance(board,depth-2)
                    if remaining is None:
                        raise ValueError("unproved defense")
                    node=tree(board,remaining,solver,extra)
                    branches.append((remaining,{"move":cshogi.move_to_usi(m),"sfen":board.sfen(),"next":node}))
                finally:
                    board.pop()
            # All branches are checked, including shorter ones. Only maximum
            # length defenses are selected in the game.
            longest=max(x[0] for x in branches)
            moves[usi]={"kind":"correct","sfen":after,"replies":[x[1] for x in branches if x[0]==longest]}
        finally:
            board.pop()
    if len(wins)!=1:
        raise ValueError("not unique")
    return {"sfen":board.sfen(),"remaining":depth,"moves":moves}

def build(counts, seed, trials, budget):
    result=[]
    seen=set()
    for length,count in counts:
        rng=random.Random(seed+length)
        n=0
        for _ in range(trials):
            if n>=count: break
            cells,hand=candidate(rng,length)
            key=identity(cells,hand)
            if key in seen: continue
            try:
                row=verify(cells,hand,length,budget)
                if not row: continue
                board=position(cells,hand)
                node=tree(board,length,Solver(budget))
            except (BudgetExceeded,ValueError):
                continue
            row.update({"tree":node,"verification":"unique-within-depth-plus-two; all-terminal-hands-empty; piece-removal"})
            seen.add(key)
            result.append(row)
            n+=1
        print(f"{length} ply: {n}/{count}",flush=True)
        if n < min(count,10):
            raise RuntimeError(f"not enough accepted {length}-ply puzzles")
        if n != count:
            print("Reached trial limit; preserving only verified problems.",flush=True)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--count",type=int,default=100)
    p.add_argument("--five",type=int,default=0)
    p.add_argument("--seed",type=int,default=20261215)
    p.add_argument("--trials",type=int,default=150000)
    p.add_argument("--budget",type=int,default=100000)
    p.add_argument("--output",type=Path,default=Path("puzzles.json"))
    a=p.parse_args()
    counts=[(1,a.count),(3,a.count)]+([(5,a.five)] if a.five else [])
    rows=build(counts,a.seed,a.trials,a.budget)
    a.output.write_text(json.dumps(rows,separators=(",",":"),ensure_ascii=False)+"\n",encoding="utf-8")
