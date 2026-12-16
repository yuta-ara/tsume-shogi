"""Use the upstream ShogiBoardQ generator; validate only conclusive records."""
import argparse, json, random, re, subprocess, time, sys
from pathlib import Path
from collections import Counter
from hashlib import sha256
from concurrent.futures import ProcessPoolExecutor
import cshogi, shogi
from generate_pipeline import reconstruct, adoption, independent, pattern, read_catalog
from generate_tsume import verify, position, identity, Solver, BudgetExceeded
from build_game import tree
from split_puzzles import split

REV="9403424c70576de5825015c793e708552f4147cc"
TARGET=10000
OUT=Path("data/generated-python-qualified")
SOURCE="ShogiBoardQ (hnakada123), "+REV
def read_lines(path):
    if not path.exists(): return
    for line in path.read_text().splitlines():
        if " moves " not in line or line.startswith("#"): continue
        s,pv=line.strip().split(" moves ",1)
        if s.startswith("sfen "): s=s[5:]
        moves=pv.split()
        if len(moves)>=11 and len(moves)%2==1: yield s,moves

def candidates(upstream):
    for f in sorted((upstream/"data/tsumeshogi").glob("tsume_*ply_1000_*.txt")):
        yield from read_lines(f)

def key(s):
    return s.rsplit(" ",1)[0]

def seedfiles(a):
    work=a.work.resolve();work.mkdir(parents=True,exist_ok=True)
    allrows=list(candidates(a.upstream))
    if not allrows: raise RuntimeError("upstream seed collection missing")
    excluded=[s+" moves "+" ".join(pv) for s,pv in allrows]
    for root in (Path("data/interest-v4"),OUT):
        for r in read_catalog(root):
            if r["plies"]>=11: excluded.append(r["sfen"]+" moves "+" ".join(r["pv"]))
    (work/"excluded.txt").write_text("\n".join(excluded)+"\n")
    print("UPSTREAM DONORS",len(allrows),flush=True)
    for n in a.plies:
        # Existing certified long works are donors only, not newly generated questions.
        seeds=[s+" moves "+" ".join(pv) for s,pv in allrows if n-6<=len(pv)<=n-2]
        (work/f"seed{n}.txt").write_text("\n".join(seeds)+"\n")
        print("SEEDS",n,len(seeds),flush=True)

def run_cli(a):
    work=a.work.resolve()
    cli=a.cli.resolve()
    for n in a.plies:
        output=work/f"new{n}.txt";ck=work/f"grow{n}.json"
        cmd=[str(cli),"grow-tsume","--target-moves",str(n),
             "--max-positions","25","--beam-width","32","--branch-factor","48",
             "--max-attack-pieces","20","--max-defend-pieces","14","--step-timeout-ms","1500",
             "--verify-query-timeout-ms","5000","--verify-budget-seconds","90",
             "--seed-file",str(work/f"seed{n}.txt"),"--donor-file",str(work/"excluded.txt"),
             "--exclude-file",str(work/"excluded.txt"),"--checkpoint-path",str(ck),
             "--output-path",str(output),"--stdin-control"]
        print("CLI START",n,flush=True)
        with (work/f"cli{n}.jsonl").open("w") as log:
            proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=log,stderr=subprocess.STDOUT,text=True)
            try: proc.wait(timeout=a.seconds)
            except subprocess.TimeoutExpired:
                try: proc.stdin.write("stop\n");proc.stdin.flush()
                except BrokenPipeError: pass
                try: proc.wait(timeout=30)
                except subprocess.TimeoutExpired: proc.kill();proc.wait()
        if proc.returncode not in (0,-9,-15): 
            print((work/f"cli{n}.jsonl").read_text()[-4000:],flush=True)
            raise RuntimeError(f"upstream CLI failed {n}: {proc.returncode}")
        print("CLI RESULT",n,len(list(read_lines(output))),flush=True)

def prove(task):
    s,pv,origin,budget=task
    n=len(pv)
    try:
        # Replay on the actual kingless tsume diagram in python-shogi first.
        # Add a remote validation king only for cshogi and verify its effect independently.
        adoption({"sfen":s,"pv":pv})
        cells,hand=reconstruct(s)
        empty=[(x,y) for y in range(8,-1,-1) for x in range(9) if (x,y) not in cells]
        kings=[None] if "K" in cells.values() else empty[:]
        if "K" not in cells.values():
            k=next(xy for xy,p in cells.items() if p=="k")
            kings.sort(key=lambda xy:-(abs(xy[0]-k[0])+abs(xy[1]-k[1])))
        for sq in kings[:12]:
            c=dict(cells)
            if sq is not None:c[sq]="K"
            b=position(c,hand)
            if b is None:continue
            # Reject a dummy king that changes the supplied legal solution.
            test=cshogi.Board(b.sfen())
            legal=True
            for j,u in enumerate(pv):
                if u not in {cshogi.move_to_usi(m) for m in test.legal_moves}:legal=False;break
                test.push_usi(u)
                if j%2==0 and not test.is_check():legal=False;break
            if not legal or not test.is_check() or list(test.legal_moves) or any(test.pieces_in_hand[cshogi.BLACK]):continue
            proof=verify(c,hand,n,budget)
            if proof is None:return None,"strict_proof_failed"
            solver=Solver(budget)
            proof["tree"]=tree(b,n,solver)
            proof["adoption"]=adoption(proof)
            independent(proof)
            proof["source"]=SOURCE+"; "+origin
            proof["source_license"]="GPL-3.0 repository; generated/derived positions"
            proof["source_url"]="https://github.com/hnakada123/ShogiBoardQ/tree/"+REV+"/data/tsumeshogi"
            proof["verification"]="independent cshogi bounded proof and python-shogi replay; no unknown accepted"
            proof["solver_nodes"]=solver.nodes
            return proof,"accepted"
        return None,"validation_king_or_replay"
    except BudgetExceeded:return None,"proof_budget_exhausted"
    except (ValueError,RuntimeError,KeyError,StopIteration,IndexError) as e:return None,str(e)[:100]

def validate(a):
    prev=read_catalog(OUT)
    known={pattern(r) for r in prev}
    ids={r["id"] for r in prev}
    for r in read_catalog(Path("data/interest-v4")):
        if r["plies"]>=11:known.add(pattern(r))
    donors=list(candidates(a.upstream))
    upstream_patterns={pattern({"sfen":s,"pv":pv}) for s,pv in donors}
    known.update(upstream_patterns)
    tasks=[];staged=set()
    def add(s,pv,origin):
        if len(pv) not in a.plies:return
        r={"sfen":s,"pv":pv}
        try:
            k=pattern(r)
            if k in known or k in staged:return
            adoption(r)
        except (ValueError,KeyError,StopIteration):return
        staged.add(k);tasks.append((s,pv,origin,a.budget))
    for n in a.plies:
        for s,pv in read_lines(a.work/f"new{n}.txt"):add(s,pv,"new grow-tsume")
    # Novel suffixes of certified longer works: no existing upstream or local pattern is admitted.
    rng=random.Random(a.seed);rng.shuffle(donors)
    for s,pv in donors:
        if len(pv)<=min(a.plies):continue
        try:
            b=shogi.Board(s)
            for j,u in enumerate(pv[:-min(a.plies)]):
                m=shogi.Move.from_usi(u)
                if not b.is_legal(m):break
                b.push(m)
                if (j+1)%2==0 and len(pv)-j-1 in a.plies:
                    add(b.sfen(),pv[j+1:],"novel suffix of certified donor")
        except (ValueError,KeyError):continue
        if len(tasks)>=a.limit:break
    tasks=tasks[:a.limit]
    print("QUALIFIED CANDIDATES",len(tasks),flush=True)
    counts=Counter();accepted=[];start=time.monotonic()
    with ProcessPoolExecutor(max_workers=2) as pool:
        # Small batches preserve completed work and avoid queuing the entire corpus.
        for j in range(0,len(tasks),2):
            if time.monotonic()-start>a.verify_seconds or len(prev)+len(accepted)>=TARGET:break
            for row,reason in pool.map(prove,tasks[j:j+2]):
                counts[reason]+=1
                if row is None:continue
                k=pattern(row)
                if row["id"] in ids or k in known:counts["duplicate_after_proof"]+=1;continue
                if len(prev)+len(accepted)>=TARGET:continue
                known.add(k);ids.add(row["id"]);accepted.append(row)
                print("ACCEPT",row["plies"],row["id"],row["source"],flush=True)
    rows=prev+accepted
    OUT.mkdir(parents=True,exist_ok=True)
    if accepted:
        m=split(rows,OUT,False)
        keep={b["file"] for g in m["groups"] for b in g["batches"]}
        for f in OUT.glob("ply*-*.json"):
            if f.name not in keep:f.unlink()
    report={"strategy":"upstream grow-tsume + novel certified-line suffixes; strict independent proof",
            "upstream_revision":REV,"candidate_count":len(tasks),"outcomes":dict(counts),
            "new_by_length":dict(Counter(r["plies"] for r in accepted)),
            "catalog_counts":dict(Counter(r["plies"] for r in rows)),
            "total":len(rows),"target":TARGET,"remaining":TARGET-len(rows),
            "source_counts":dict(Counter(r["source"] for r in accepted))}
    (OUT/"library-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    print("RESULT",json.dumps(report,ensure_ascii=False),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("stage",choices=["seeds","grow","validate"])
    p.add_argument("--upstream",type=Path,required=True)
    p.add_argument("--cli",type=Path)
    p.add_argument("--work",type=Path,default=Path("library-work"))
    p.add_argument("--plies",type=int,nargs="+",default=[15,19,23,31,41,51,61])
    p.add_argument("--seconds",type=int,default=90)
    p.add_argument("--verify-seconds",type=int,default=480)
    p.add_argument("--budget",type=int,default=1000000)
    p.add_argument("--limit",type=int,default=1000)
    p.add_argument("--seed",type=int,default=20261216)
    a=p.parse_args()
    {"seeds":seedfiles,"grow":run_cli,"validate":validate}[a.stage](a)
