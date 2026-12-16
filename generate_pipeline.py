"""Generate original tsume positions, then independently validate exported records."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
import time
import cshogi
import shogi
from generate_tsume import TOTAL, position, sfen, verify, identity, Solver, BudgetExceeded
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
        promoted=False
        for p in rank:
            if p=="+": promoted=True;continue
            if p.isdigit(): x+=int(p)
            else:
                cells[x,y]=("+" if promoted else "")+p; x+=1; promoted=False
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

TARGET=10000

def pattern(row):
    # Relative to the initial king, invariant to translation and reflection.
    board=shogi.Board(row["sfen"])
    k=next(i for i in range(81) if board.piece_at(i) and board.piece_at(i).symbol()=="k")
    def xy(u):
        return (9-int(u[0])-k%9,ord(u[1])-97-k//9)
    def norm(sign):
        return tuple((u[0] if u[1]=="*" else (sign*xy(u[:2])[0],xy(u[:2])[1]),
                      sign*xy(u[2:4])[0],xy(u[2:4])[1],u.endswith("+")) for u in row["pv"])
    return min(repr(norm(1)),repr(norm(-1)))

def adoption(row):
    b=shogi.Board(row["sfen"])
    checks=0
    for m in list(b.legal_moves):
        b.push(m)
        checks+=int(b.is_check())
        b.pop()
    if checks<3: raise ValueError("first_checks_below_three")
    pv=row["pv"]
    sacrifices=0
    for i in range(0,len(pv)-2,2):
        u,v,n=pv[i:i+3]
        taken=v[1]!="*" and v[2:4]==u[2:4]
        recaptured=n[1]!="*" and n[2:4]==v[2:4]
        if i==0 and taken and recaptured: raise ValueError("initial_simple_exchange")
        if taken and not recaptured: sacrifices+=1
    if sacrifices<1: raise ValueError("no_sacrifice")
    return {"first_check_choices":checks,"nonrecaptured_sacrifices":sacrifices}

def seed_positions():
    # Existing licensed long diagrams are mutation seeds, never copied as new puzzles.
    folder=Path("data/interest-v4")
    m=folder/"manifest.json"
    if not m.exists(): return [],set()
    seeds=[];known=set()
    for g in json.loads(m.read_text())["groups"]:
        if g["plies"]<11: continue
        for batch in g["batches"]:
            for r in json.loads((folder/batch["file"]).read_text()):
                known.add(pattern(r))
                if "+" in r["sfen"].split()[0]: continue
                try:
                    cells,hand=reconstruct(r["sfen"])
                    if "K" not in cells.values():
                        sq=next((xy for xy in [(8,8),(0,8),(4,8)] if xy not in cells),None)
                        if sq is None: continue
                        cells[sq]="K"
                    seeds.append((r["plies"],cells,hand))
                except ValueError: continue
    return seeds,known

def square(xy):
    return str(9-xy[0])+chr(97+xy[1])

def same_board(a,b):
    return a.sfen().rsplit(" ",1)[0]==b.sfen().rsplit(" ",1)[0]

def reverse_two(rng, cells, hand):
    """Prepend a legal checking move and king evasion to an existing mate.
    Restore a captured attacking piece in some candidates (sacrifice).
    Every reverse construction is validated by forward replay.
    """
    goal=position(cells,hand)
    if goal is None: return None
    kx,ky=next(xy for xy,p in cells.items() if p=="k")
    dest=(kx,ky)
    neighbors=[(kx+dx,ky+dy) for dx in (-1,0,1) for dy in (-1,0,1)
               if (dx or dy) and 0<=kx+dx<9 and 0<=ky+dy<9 and (kx+dx,ky+dy) not in cells]
    rng.shuffle(neighbors)
    for old in neighbors[:4]:
        base=dict(cells);base.pop(dest);base[old]="k"
        remaining=TOTAL.copy()
        for p in base.values():
            if p.upper()!="K": remaining[p.upper()]-=1
        remaining.subtract(hand)
        available=[p for p in "RBGGSNLP" if remaining[p]>0]
        restored=[None]+rng.sample(available,min(3,len(available)))
        rng.shuffle(restored)
        for captured in restored:
            mid=dict(base)
            if captured: mid[dest]=captured
            try:
                after=cshogi.Board(sfen(mid,hand,"w"))
                if not after.is_check(): continue
                reply=square(old)+square(dest)
                if reply not in {cshogi.move_to_usi(m) for m in after.legal_moves}: continue
                after.push_usi(reply)
                if not same_board(after,goal): continue
                after.pop()
                targets=[xy for xy,p in mid.items() if p.isupper() and p!="K"]
                if captured: targets=[dest]+[xy for xy in targets if xy!=dest]
                else: rng.shuffle(targets)
                for target in targets[:5]:
                    p=mid[target]
                    options=[None]+[(x,y) for x in range(9) for y in range(9)
                                    if (x,y) not in mid and max(abs(x-target[0]),abs(y-target[1]))<=4]
                    rng.shuffle(options)
                    for origin in options[:14]:
                        prev=dict(mid);prev.pop(target);held=hand.copy()
                        if origin is None:
                            held[p]+=1;attack=p+"*"+square(target)
                        else:
                            prev[origin]=p;attack=square(origin)+square(target)
                        try:
                            before=position(prev,held)
                            if before is None: continue
                            if attack not in {cshogi.move_to_usi(m) for m in before.check_moves}: continue
                            if attack not in {cshogi.move_to_usi(m) for m in before.legal_moves}: continue
                            before.push_usi(attack)
                            if not same_board(before,after): continue
                            return prev,held
                        except (ValueError,RuntimeError): continue
            except (ValueError,RuntimeError): continue
    return None

def mutate(rng,seeds,length):
    # Most candidates extend a real solution by exactly two plies.
    parents=[s for s in seeds if s[0]==length-2]
    if parents and rng.random()<0.85:
        _,cells,hand=rng.choice(parents)
        predecessor=reverse_two(rng,cells,hand)
        if predecessor is not None: return (*predecessor,True)
    options=[s for s in seeds if s[0]==length] or [s for s in seeds if abs(s[0]-length)<=2] or seeds
    if not options or rng.random()<0.05: return (*candidate(rng,length),False)
    _,cells,hand=rng.choice(options)
    cells=dict(cells);hand=hand.copy()
    kx,ky=next(xy for xy,p in cells.items() if p=="k")
    nearby=[(x,y) for x in range(max(0,kx-4),min(9,kx+5))
            for y in range(max(0,ky-3),min(9,ky+5)) if (x,y) not in cells]
    movable=[xy for xy,p in cells.items() if p not in ("K","k")]
    op=rng.randrange(4)
    if op==0 and movable and nearby:
        xy=rng.choice(movable);cells[rng.choice(nearby)]=cells.pop(xy)
    elif op==1 and movable:
        xy=rng.choice(movable);p=cells[xy];q=rng.choice("RBGGSNLP");cells[xy]=q.lower() if p.islower() else q
    elif op==2 and nearby:
        cells[rng.choice(nearby)]=rng.choice("RBGGSNLP")
    else:
        p=rng.choice("RBGGSNLP")
        if hand[p] and rng.random()<.5: hand[p]-=1
        else: hand[p]+=1
    return cells,hand,True

def generate(a):
    rng=random.Random(a.seed)
    previous=read_catalog(a.out)
    seen={r["id"] for r in previous}
    seeds,known=seed_positions()
    for r in previous:
        cells,hand=reconstruct(r["sfen"]);seeds.append((r["plies"],cells,hand))
    known.update(pattern(r) for r in previous)
    remaining=max(0,TARGET-len(previous))
    print("TARGET",TARGET,"already",len(previous),"seed_positions",len(seeds),flush=True)
    report={}
    # Native C++ df-pn is a candidate filter, never the sole acceptance proof.
    with a.raw.open("w") as f:
        for length in a.plies:
            dfpn=cshogi.DfPn(length, min(a.budget, 100000))
            short=cshogi.DfPn(length-2, min(a.budget, 100000))
            end=time.monotonic()+a.seconds
            count=attempts=0
            rejects=Counter()
            tried=set()
            print("START",length,"parents",sum(p[0]==length-2 for p in seeds),flush=True)
            while remaining>0 and count<a.count and attempts<a.trials and time.monotonic()<end:
                attempts+=1
                cells,hand,derived=mutate(rng,seeds,length)
                try:
                    key=identity(cells,hand)
                    if key in seen or key in tried:
                        rejects["duplicate_candidate"]+=1;continue
                    tried.add(key)
                    board=position(cells,hand)
                    if board is None or len(list(board.check_moves))<3:
                        rejects["invalid_or_few_checks"]+=1;continue
                    if not dfpn.search(board):
                        rejects["native_no_mate_or_unknown"]+=1;continue
                    rejects["native_mate"]+=1
                    if short.search(board):
                        rejects["native_short_mate"]+=1;continue
                    # The native candidate has the requested length or is unresolved
                    # at the shorter bound. Keep it as a generation seed, not a puzzle.
                    if len([x for x in seeds if x[0]==length])<3000:
                        seeds.append((length,dict(cells),hand.copy()))
                    row=verify(cells,hand,length,a.budget)
                    if not row:
                        rejects["strict_proof_failed"]+=1;continue
                    if pattern(row) in known:
                        rejects["duplicate_pattern"]+=1;continue
                    row["adoption"]=adoption(row)
                    row["source"]="Mutated from Generated Tsume-Shogi v6 (CC BY 4.0)" if derived else "Random original generation"
                    row["tree"]=tree(position(cells,hand),length,Solver(a.budget))
                except BudgetExceeded:
                    rejects["proof_budget_exhausted"]+=1;continue
                except (ValueError,RuntimeError) as e:
                    rejects["rejected:"+str(e)[:90]]+=1;continue
                f.write(json.dumps(row,separators=(",",":"))+"\n");f.flush()
                seen.add(key);known.add(pattern(row));count+=1;remaining-=1
            report[length]={"candidates":attempts,"generated":count,**rejects}
            print("GENERATED",length,report[length],flush=True)
    a.stats.write_text(json.dumps(report))

def check(a):
    previous=read_catalog(a.out)
    if any(r["plies"]<11 or r.get("adoption")!=adoption(r) for r in previous): raise ValueError("short puzzle in long catalog")
    seen={r["id"] for r in previous}
    _,known=seed_positions()
    known.update(pattern(r) for r in previous)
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
            if pattern(row) in known or adoption(row)!=row["adoption"]: raise ValueError("adoption or pattern mismatch")
        except (BudgetExceeded,ValueError,RuntimeError,KeyError):
            rejected[length]+=1;continue
        row["verification"]="cshogi exhaustive bounded proof + python-shogi independent legal replay"
        seen.add(row["id"]);known.add(pattern(row));accepted.append(row)
    counts=Counter(r["plies"] for r in previous)
    merged=list(previous)
    for row in accepted:
        n=row["plies"]
        if len(merged)<TARGET: merged.append(row);counts[n]+=1
    report={"seed":a.seed,"generation":json.loads(a.stats.read_text()),
            "verified_new":dict(Counter(r["plies"] for r in accepted)),
            "check_rejected":dict(rejected),"catalog_counts":dict(counts),"total":len(merged),"target":TARGET,"remaining":max(0,TARGET-len(merged)),"target_met":len(merged)==TARGET,
            "limits":"Bounded mate search; alternatives up to +2 plies; no complete proof of arbitrarily long alternate mates or all aesthetic criteria."}
    print("VERIFIED",json.dumps(report),flush=True)
    a.out.mkdir(parents=True,exist_ok=True)
    if merged and accepted:
        m=split(merged,a.out,False)
        keep={b["file"] for g in m["groups"] for b in g["batches"]}
        for f in a.out.glob("ply*-*.json"):
            if f.name not in keep: f.unlink()
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("stage",choices=["generate","check"])
    p.add_argument("--plies",nargs="+",type=int,default=[15,17,19,21,13,11,23,25,27,29,31])
    p.add_argument("--count",type=int,default=10000)
    p.add_argument("--seconds",type=int,default=180)
    p.add_argument("--trials",type=int,default=100000)
    p.add_argument("--budget",type=int,default=1000000)
    p.add_argument("--seed",type=int,default=20261216)
    p.add_argument("--raw",type=Path,default=Path("generated-candidates.jsonl"))
    p.add_argument("--stats",type=Path,default=Path("generated-stats.json"))
    p.add_argument("--out",type=Path,default=Path("data/generated-python-qualified"))
    a=p.parse_args()
    if any(n<11 or n%2==0 or n>99 for n in a.plies) or min(a.count,a.seconds,a.trials,a.budget)<1:
        p.error("positive limits and odd plies 11..99 required")
    (generate if a.stage=="generate" else check)(a)
