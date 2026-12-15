"""Separate standard/expert collections. Preserve the original v6 catalog.
Only accept source-verified puzzles, with explicit checks on the main line and graph.
"""
import argparse
from collections import Counter, defaultdict
from fnmatch import fnmatch
import json
from pathlib import Path
import random
import time
import pyarrow.parquet as pq
from huggingface_hub import HfApi
import yaml
import import_v6 as src
from split_puzzles import split

def square(s):
    return (ord(s[1])-97)*9+9-int(s[0])

def line_stats(row):
    s=row["sfen"]
    pv=row["main_line"].split()
    if len(pv)!=row["mate_ply"]: raise ValueError("line length")
    board,_,_=src.parse(s)
    capture=bool(board[square(pv[0][2:4])])
    sacrifices=[]
    for i,m in enumerate(pv):
        s=src.apply(s,m)
        if i%2==0 and i+1<len(pv):
            reply=pv[i+1]
            if reply[1]!="*" and reply[2:4]==m[2:4]:
                sacrifices.append(i+1)
    return capture,sacrifices

def graph_stats(row,raw):
    g=json.loads(raw)["graph"]
    ns=g["nodes"]
    nodes={str(n["id"]):n for n in (ns.values() if isinstance(ns,dict) else ns)}
    root=nodes[str(g["root"])]
    first=row["main_line"].split()[0]
    m=next(m for m in root["moves"] if m["usi"]==first)
    d=nodes[str(m["next"])]
    if root["side"]!="attack" or d["side"]!="defense": raise ValueError("sides")
    # Attack graph contains checking moves; defense graph covers legal evasions.
    return len({m["usi"] for m in root["moves"]}),len({m["usi"] for m in d["moves"]})

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--light-shards",type=int,default=8)
    p.add_argument("--tree-shards",type=int,default=10)
    p.add_argument("--output",type=Path,default=Path("data"))
    a=p.parse_args()
    start=time.monotonic()
    plies=(3,5,7,9)
    files=HfApi().list_repo_files(src.REPO,repo_type="dataset",revision=src.REV)
    card=Path(src.download("README.md")).read_text()
    cfg=next(c for c in yaml.safe_load(card.split("---",2)[1])["configs"] if c["config_name"]=="default")
    patterns=[]
    for entry in cfg["data_files"]:
        if entry["split"]=="train":
            paths=entry["path"];patterns.extend([paths] if isinstance(paths,str) else paths)
    light=sorted(f for f in files if f.endswith(".parquet") and any(fnmatch(f,p) for p in patterns))
    selected={n:{} for n in plies}
    for f in light[:a.light_shards]:
        print("metadata",f,flush=True)
        for batch in pq.ParquetFile(src.download(f)).iter_batches(batch_size=16384,columns=src.COLS):
            for r in batch.to_pylist():
                n=r["mate_ply"]
                if n not in selected or not src.eligible(r): continue
                try: capture,sacs=line_stats(r)
                except (ValueError,KeyError,IndexError): continue
                standard=not capture
                expert=n>=5 and len(sacs)>=2 and sacs[0]==1
                if standard or expert: selected[n][r["id"]]=(r,standard,expert,sacs)
    print("eligible",{n:len(x) for n,x in selected.items()},flush=True)
    results={"standard":[],"expert":[]}
    rejected=Counter()
    for n in plies:
        buckets={mode:defaultdict(list) for mode in results}
        goals={"standard":300,"expert":100 if n>=5 else 0}
        paths=sorted(f for f in files if f.startswith(f"solution_tree/default/ply{n:02d}/train-part-") and f.endswith(".parquet"))
        def enough():
            return all(sum(map(len,buckets[m].values()))>=goals[m]*2 for m in goals)
        seen=set()
        for f in paths[:a.tree_shards]:
            print("graph",n,f,flush=True)
            for batch in pq.ParquetFile(src.download(f)).iter_batches(batch_size=2048,columns=["id","solution"]):
                for item in batch.to_pylist():
                    if item["id"] in seen or item["id"] not in selected[n]: continue
                    r,standard,expert,sacs=selected[n][item["id"]]
                    try:
                        checks,replies=graph_stats(r,item["solution"])
                        if checks<5 or replies<3: continue
                        row=src.convert(r,item["solution"])
                    except (ValueError,KeyError,TypeError,StopIteration,IndexError,RecursionError) as e:
                        rejected[str(e)[:120]]+=1;continue
                    seen.add(item["id"])
                    row.update({"first_check_count":checks,"first_defense_count":replies,"sacrifice_plies":sacs,"first_move_capture":not standard})
                    k=src.king_square(row["sfen"])
                    if standard: buckets["standard"][k].append(row)
                    if expert: buckets["expert"][k].append(row)
                if enough(): break
            if enough(): break
        for mode,goal in goals.items():
            if not goal: continue
            rng=random.Random(20261215+n+(100 if mode=="expert" else 0))
            b=buckets[mode]
            for v in b.values(): rng.shuffle(v)
            chosen=[]
            while len(chosen)<goal and any(b.values()):
                for k in sorted(b):
                    if b[k] and len(chosen)<goal: chosen.append(b[k].pop())
            print("ACCEPTED",mode,n,len(chosen),"/",goal,flush=True)
            for r in chosen:
                assert r["first_check_count"]>=5 and r["first_defense_count"]>=3
                if mode=="standard": assert not r["first_move_capture"]
                else: assert len(r["sacrifice_plies"])>=2 and r["sacrifice_plies"][0]==1
            results[mode].extend(chosen)
    for mode,rows in results.items():
        if rows: split(rows,a.output/mode,True)
        print("TOTAL",mode,len(rows),flush=True)
    print("seconds",round(time.monotonic()-start,2),"rejected",rejected,flush=True)

if __name__=="__main__": main()
