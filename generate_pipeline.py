"""Generate original tsume positions, then independently validate exported records."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
import time
import cshogi
import shogi
from generate_tsume import TOTAL, position, verify, identity, Solver, BudgetExceeded
from build_game import tree
from split_puzzles import split

def candidate(rng, length):
    # Both upper and central ranks; all unused material is in the defender hand.
    kx, ky = rng.randrange(9), rng.randrange(6)
    cells = {(kx, ky): "k", (8, 8): "K"}
    nearby = [(x,y) for x in range(max(0,kx-3), min(9,kx+4))
              for y in range(max(0,ky-2), min(9,ky+5)) if (x,y) not in cells]
    remaining = TOTAL.copy()
    hand = Counter()
    for xy in rng.sample(nearby, rng.randint(1, 3 if length==1 else min(6, length//2+3))):
        p = rng.choice([p for p in "RBGGSNLP" if remaining[p]])
        cells[xy] = p.lower() if length>=5 and rng.random()<0.15 else p
        remaining[p] -= 1
    for _ in range(rng.randint(0, 1 if length==1 else 3)):
        p = rng.choice([p for p in "RBGGSNLP" if remaining[p]])
        hand[p] += 1
        remaining[p] -= 1
    return cells, hand

def canonical(sfen):
    return shogi.Board(sfen).sfen().rsplit(" ",1)[0]

def independent(row):
    # A different legal-move implementation checks the complete exported tree.
    def walk(b, node, remaining):
        if canonical(node["sfen"]) != canonical(b.sfen()) or node["remaining"] != remaining:
            raise ValueError("node mismatch")
        legal = {m.usi() for m in b.legal_moves}
        if set(node["moves"]) != legal:
            raise ValueError("legal move coverage mismatch")
        wins = 0
        for u, data in node["moves"].items():
            b.push(shogi.Move.from_usi(u))
            try:
                kind = data["kind"]
                if kind == "noncheck":
                    if b.is_check(): raise ValueError("noncheck mismatch")
                    continue
                if not b.is_check() or canonical(data["sfen"]) != canonical(b.sfen()):
                    raise ValueError("attack mismatch")
                if kind == "mate":
                    wins += 1
                    if remaining != 1 or any(b.legal_moves) or b.pieces_in_hand[0]:
                        raise ValueError("not clean mate")
                    continue
                if kind not in ("correct","wrong"): raise ValueError("unknown move")
                replies = data["replies"] if kind=="correct" else [data["reply"]]
                if kind=="correct":
                    wins += 1
                    if not replies or remaining<3: raise ValueError("missing defenses")
                for r in replies:
                    if not r: raise ValueError("missing escape")
                    m = shogi.Move.from_usi(r["move"])
                    if not b.is_legal(m): raise ValueError("illegal defense")
                    b.push(m)
                    try:
                        if canonical(r["sfen"]) != canonical(b.sfen()):
                            raise ValueError("defense mismatch")
                        if kind=="correct": walk(b,r["next"],remaining-2)
                    finally: b.pop()
            finally: b.pop()
        if wins != 1: raise ValueError("not unique")
    b = shogi.Board(row["sfen"])
    walk(b,row["tree"],row["plies"])
    if len(row["pv"]) != row["plies"]: raise ValueError("PV length")
    for i,u in enumerate(row["pv"]):
        m=shogi.Move.from_usi(u)
        if not b.is_legal(m): raise ValueError("illegal PV")
        b.push(m)
        if i%2==0 and not b.is_check(): raise ValueError("PV not checking")
    if not b.is_check() or any(b.legal_moves) or b.pieces_in_hand[0]:
        raise ValueError("PV not clean mate")

def reconstruct(sfen):
    diagram, turn, hands, _ = sfen.split()
    if turn != "b": raise ValueError("turn")
    cells = {}
    for y, rank in enumerate(diagram.split("/")):
        x=0
        for p in rank:
            if p.isdigit(): x+=int(p)
            else: cells[x,y]=p; x+=1
        if x!=9: raise ValueError("rank")
    hand=Counter()
    n=""
    for p in hands:
        if p.isdigit(): n+=p
        else:
            if p in TOTAL: hand[p]+=int(n or "1")
            n=""
    return cells,hand

def read_catalog(out):
    m=out/"manifest.json"
    if not m.exists(): return []
    return [r for g in json.loads(m.read_text())["groups"] for b in g["batches"]
            for r in json.loads((out/b["file"]).read_text())]

def generate(a):
    rng=random.Random(a.seed)
    seen={r["id"] for r in read_catalog(a.out)}
    report={}
    with a.raw.open("w") as f:
        for length in a.plies:
            end=time.monotonic()+a.seconds
            count=attempts=0
            rejects=Counter()
            while count<a.count and attempts<a.trials and time.monotonic()<end:
                attempts+=1
                cells,hand=candidate(rng,length)
                try:
                    key=identity(cells,hand)
                    if key in seen: continue
                    row=verify(cells,hand,length,a.budget)
                    if not row: continue
                    row["tree"]=tree(position(cells,hand),length,Solver(a.budget))
                except (BudgetExceeded,ValueError,RuntimeError):
                    rejects["search_rejected"]+=1; continue
                f.write(json.dumps(row,separators=(",",":"))+"\n");f.flush()
                seen.add(key);count+=1
            report[length]={"candidates":attempts,"generated":count,**rejects}
            print("GENERATED",length,report[length],flush=True)
    a.stats.write_text(json.dumps(report))

def check(a):
    previous=read_catalog(a.out)
    if any(r["plies"]<11 for r in previous): raise ValueError("short puzzle in long catalog")
    seen={r["id"] for r in previous}
    accepted=[]; rejected=Counter()
    for line in a.raw.read_text().splitlines():
        row=json.loads(line)
        try:
            cells,hand=reconstruct(row["sfen"])
            length=row["plies"]
            if length<11 or length%2==0 or length>99: raise ValueError("long puzzles only")
            if identity(cells,hand)!=row["id"] or row["id"] in seen:
                raise ValueError("duplicate or identity mismatch")
            proof=verify(cells,hand,length,a.budget)
            if not proof or proof["pv"]!=row["pv"]: raise ValueError("proof mismatch")
            if tree(position(cells,hand),length,Solver(a.budget))!=row["tree"]:
                raise ValueError("tree mismatch")
            independent(row)
        except (BudgetExceeded,ValueError,RuntimeError,KeyError):
            rejected[length]+=1;continue
        row["verification"]="cshogi exhaustive bounded proof + python-shogi independent legal replay"
        seen.add(row["id"]);accepted.append(row)
    counts=Counter(r["plies"] for r in previous)
    merged=list(previous)
    for row in accepted:
        n=row["plies"]
        if counts[n]<10000: merged.append(row);counts[n]+=1
    report={"seed":a.seed,"generation":json.loads(a.stats.read_text()),
            "verified_new":dict(Counter(r["plies"] for r in accepted)),
            "check_rejected":dict(rejected),"catalog_counts":dict(counts),"total":len(merged),
            "limits":"Bounded mate search; alternatives up to +2 plies; no complete proof of arbitrarily long alternate mates or all aesthetic criteria."}
    print("VERIFIED",json.dumps(report),flush=True)
    if not accepted: raise RuntimeError("No newly verified puzzles; existing catalog unchanged")
    m=split(merged,a.out,False)
    keep={b["file"] for g in m["groups"] for b in g["batches"]}
    for f in a.out.glob("ply*-*.json"):
        if f.name not in keep: f.unlink()
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("stage",choices=["generate","check"])
    p.add_argument("--plies",nargs="+",type=int,default=[11,13,15,17,19,21])
    p.add_argument("--count",type=int,default=3)
    p.add_argument("--seconds",type=int,default=60)
    p.add_argument("--trials",type=int,default=100000)
    p.add_argument("--budget",type=int,default=60000)
    p.add_argument("--seed",type=int,default=20261216)
    p.add_argument("--raw",type=Path,default=Path("generated-candidates.jsonl"))
    p.add_argument("--stats",type=Path,default=Path("generated-stats.json"))
    p.add_argument("--out",type=Path,default=Path("data/generated-python-long"))
    a=p.parse_args()
    if any(n<11 or n%2==0 or n>99 for n in a.plies) or min(a.count,a.seconds,a.trials,a.budget)<1:
        p.error("positive limits and odd plies 11..99 required")
    (generate if a.stage=="generate" else check)(a)
