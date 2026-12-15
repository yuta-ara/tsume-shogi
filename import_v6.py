"""Import selected v6 sound puzzles, including the original solution graph."""
import argparse
from collections import Counter, defaultdict
from fnmatch import fnmatch
import json
from pathlib import Path
import random
import re
import time
import pyarrow.parquet as pq
from huggingface_hub import HfApi, hf_hub_download
import yaml

REPO="tokoroten-jp/generated-tsume-shogi"
REV="v6"
PLIES=(1,3,5,7,9)
FLAGS=("has_yozume","has_yozume_in_variation","final_move_alternatives","has_dual","has_koma_amari","is_reducible","has_inert_piece","has_futile_interposition")
COLS=["id","sfen","mate_ply","main_line","is_representative","unique_first_move","defense_coverage_verified","pipeline_version","judge_engine","origins","solver_nodes","solver_nodes_kind","solver_nodes_proof","solver_nodes_non_futile","has_tesuji",*FLAGS]

def download(path):
    return hf_hub_download(REPO,path,repo_type="dataset",revision=REV)

def parse(sfen):
    field,turn,hand,*rest=sfen.split()
    cells=[]
    for rank in field.split("/"):
        row=[]; promoted=False
        for c in rank:
            if c.isdigit(): row.extend([""]*int(c))
            elif c=="+": promoted=True
            else:
                row.append(("+" if promoted else "")+c)
                promoted=False
        if len(row)!=9 or promoted: raise ValueError("rank")
        cells.extend(row)
    if len(cells)!=81: raise ValueError("board")
    hands=Counter()
    for n,c in re.findall(r"(\d*)([RBGSNLPrbgsnlp])",hand):
        hands[c]+=int(n or 1)
    return cells,turn,hands

def key(sfen):
    b,t,h=parse(sfen)
    return tuple(b),t,tuple(sorted((p,n) for p,n in h.items() if n))

def encode(cells,turn,hands,ply=1):
    ranks=[]
    for y in range(9):
        s=""; n=0
        for p in cells[y*9:y*9+9]:
            if not p: n+=1
            else:
                if n: s+=str(n); n=0
                s+=p
        if n: s+=str(n)
        ranks.append(s)
    h="".join((str(hands[p]) if hands[p]>1 else "")+p for p in "RBGSNLPrbgsnlp" if hands[p]>0)
    return "/".join(ranks)+" "+turn+" "+(h or "-")+" "+str(ply)

def apply(sfen,usi):
    cells,turn,hands=parse(sfen)
    def sq(s):
        if not re.fullmatch(r"[1-9][a-i]",s): raise ValueError("square")
        return (ord(s[1])-97)*9+9-int(s[0])
    if not re.fullmatch(r"(?:[RBGSNLP]\*|[1-9][a-i])[1-9][a-i]\+?",usi): raise ValueError("USI")
    target=sq(usi[2:4]); upper=turn=="b"
    def own(p): return bool(p) and p[-1].isupper()==upper
    if usi[1]=="*":
        p=usi[0] if upper else usi[0].lower()
        if hands[p]<=0 or cells[target] or usi.endswith("+"): raise ValueError("drop")
        hands[p]-=1
    else:
        src=sq(usi[:2]); p=cells[src]
        if not own(p) or own(cells[target]): raise ValueError("ownership")
        capture=cells[target]
        if capture:
            c=capture[-1]
            if c.upper()=="K": raise ValueError("king capture")
            hands[c.upper() if upper else c.lower()]+=1
        cells[src]=""
        if usi.endswith("+"):
            if p.startswith("+") or p.upper() not in "RB SNLP".replace(" ",""): raise ValueError("promotion")
            p="+"+p
    cells[target]=p
    return encode(cells,"w" if upper else "b",hands,int(sfen.split()[-1])+1)

def king_square(sfen):
    cells,turn,hands=parse(sfen)
    if turn!="b" or cells.count("k")!=1 or "K" in cells: return None
    if any(p.startswith("+") and p[-1].upper() not in "RB" for p in cells): return None
    i=cells.index("k")
    return (9-i%9,i//9+1) if i%9>=6 and i//9<3 else None

def eligible(r):
    n=r["mate_ply"]
    if n not in PLIES or not r["is_representative"] or not r["unique_first_move"] or not r["defense_coverage_verified"]: return False
    if any(r[k] is not False for k in FLAGS): return False
    if n>1 and (r["pipeline_version"] not in {"0.18.0","0.19.0"} or r["judge_engine"]!="kh"): return False
    return king_square(r["sfen"]) is not None

def convert(row, raw):
    solution=json.loads(raw)
    graph=solution["graph"]
    nodes=graph["nodes"]
    nodes={str(n["id"]):n for n in (nodes.values() if isinstance(nodes,dict) else nodes)}
    def get(i): return nodes[str(i)]
    root=get(graph["root"])
    if key(root["sfen"])!=key(row["sfen"]): raise ValueError("root mismatch")
    def attack(node, depth, sfen):
        if node["side"]!="attack" or node["distance"]!=depth or key(node["sfen"])!=key(sfen): raise ValueError("attack")
        moves={}; wins=0
        for m in node["moves"]:
            u=m["usi"]
            after=apply(sfen,u)
            if m["outcome"]=="UNKNOWN": raise ValueError("unknown attack")
            if m["outcome"]=="MATE" and m.get("distance")==depth:
                wins+=1
                if depth==1:
                    if any(p.isupper() and n for p,n in parse(after)[2].items()): raise ValueError("surplus hand")
                    if m.get("next") is not None:
                        terminal=get(m["next"])
                        if key(terminal["sfen"])!=key(after) or terminal["distance"]!=0: raise ValueError("terminal")
                    moves[u]={"kind":"mate","sfen":after}
                else:
                    d=get(m["next"])
                    if d["side"]!="defense" or key(d["sfen"])!=key(after) or d["distance"]!=depth-1: raise ValueError("defense")
                    replies=[]
                    for v in d["moves"]:
                        if v["outcome"]!="MATE" or v.get("next") is None: raise ValueError("defense branch")
                        child=get(v["next"]); rem=child["distance"]
                        rs=apply(after,v["usi"])
                        if not isinstance(rem,int) or not 1<=rem<=depth-2: raise ValueError("distance")
                        sub=attack(child,rem,rs)
                        replies.append((rem,{"move":v["usi"],"sfen":rs,"next":sub}))
                    if not replies or max(r for r,_ in replies)!=depth-2: raise ValueError("missing longest reply")
                    moves[u]={"kind":"correct","sfen":after,"replies":[r for rem,r in replies if rem==depth-2]}
            else:
                if m["outcome"]=="MATE": raise ValueError("slower mate")
                ref=m.get("refutation")
                if not isinstance(ref,str) or not ref: raise ValueError("missing refutation")
                moves[u]={"kind":"wrong","sfen":after,"reply":{"move":ref,"sfen":apply(after,ref)}}
        if wins!=1: raise ValueError("not unique")
        return {"sfen":sfen,"remaining":depth,"moves":moves}
    pv=row["main_line"].split()
    if len(pv)!=row["mate_ply"]: raise ValueError("line length")
    tree=attack(root,row["mate_ply"],row["sfen"])
    # The main line must replay through the converted longest-response tree.
    node=tree
    for i in range(0,len(pv),2):
        m=node["moves"][pv[i]]
        if i==len(pv)-1:
            if m["kind"]!="mate": raise ValueError("line terminal")
        else:
            node=next(r["next"] for r in m["replies"] if r["move"]==pv[i+1])
    return {"id":row["id"],"sfen":row["sfen"],"plies":row["mate_ply"],"pv":pv,
            "tree":tree,"source":"Generated Tsume-Shogi v6","origins":row["origins"],
            "judge_engine":row["judge_engine"],"solver_nodes":row["solver_nodes"],"solver_nodes_kind":row["solver_nodes_kind"],"solver_nodes_proof":row["solver_nodes_proof"],"solver_nodes_non_futile":row["solver_nodes_non_futile"],"has_tesuji":row["has_tesuji"]}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--count",type=int,default=1000)
    p.add_argument("--light-shards",type=int,default=2)
    p.add_argument("--tree-shards",type=int,default=2)
    p.add_argument("--output",type=Path,default=Path("puzzles.json"))
    a=p.parse_args()
    if min(a.count,a.light_shards,a.tree_shards)<1: p.error("positive limits")
    start=time.monotonic()
    files=HfApi().list_repo_files(REPO,repo_type="dataset",revision=REV)
    card=Path(download("README.md")).read_text()
    metadata=yaml.safe_load(card.split("---",2)[1])
    cfg=next(c for c in metadata["configs"] if c["config_name"]=="default")
    patterns=[]
    for entry in cfg["data_files"]:
        if entry["split"]=="train":
            paths=entry["path"]
            patterns.extend([paths] if isinstance(paths,str) else paths)
    light=sorted(f for f in files if f.endswith(".parquet") and any(fnmatch(f,p) for p in patterns))
    if not light: raise RuntimeError("no v6 light shards")
    selected={n:{} for n in PLIES}
    print("light shard candidates",len(light),flush=True)
    for f in light[:a.light_shards]:
        print("Reading",f,flush=True)
        for batch in pq.ParquetFile(download(f)).iter_batches(batch_size=16384,columns=COLS):
            for r in batch.to_pylist():
                if eligible(r): selected[r["mate_ply"]][r["id"]]=r
    print("eligible metadata", {n:len(r) for n,r in selected.items()},flush=True)
    result=[]; rejects=Counter()
    for n in PLIES:
        buckets=defaultdict(list)
        # Fetch only a bounded number of tree shards per mate length.
        prefix=f"solution_tree/default/ply{n:02d}/train-part-"
        paths=sorted(f for f in files if f.startswith(prefix) and f.endswith(".parquet"))
        cap=(a.count+8)//9
        for f in paths[:a.tree_shards]:
            print("Reading",f,flush=True)
            for batch in pq.ParquetFile(download(f)).iter_batches(batch_size=2048,columns=["id","solution"]):
                for item in batch.to_pylist():
                    row=selected[n].get(item["id"])
                    if row is None: continue
                    k=king_square(row["sfen"])
                    if len(buckets[k])>=cap*2: continue
                    try: converted=convert(row,item["solution"])
                    except (ValueError,KeyError,TypeError,StopIteration,IndexError,RecursionError) as e:
                        rejects[str(e)[:120]]+=1
                        continue
                    buckets[k].append(converted)
                if sum(min(cap,len(b)) for b in buckets.values())>=a.count: break
            if sum(min(cap,len(b)) for b in buckets.values())>=a.count: break
        rng=random.Random(20261215+n)
        for b in buckets.values():
            b.sort(key=lambda r:r["solver_nodes"] or 0)
            # Spread picks across difficulty quantiles, rather than just the easiest.
        chosen=[]
        keys=sorted(buckets)
        while len(chosen)<a.count and any(buckets.values()):
            for k in keys:
                b=buckets[k]
                if b and len(chosen)<a.count:
                    chosen.append(b.pop(rng.randrange(len(b))))
        print("ACCEPTED",n,len(chosen),"king",dict(Counter(king_square(r["sfen"]) for r in chosen)),flush=True)
        if len(chosen)<a.count:
            print(f"{n}: only {len(chosen)}/{a.count}; retaining verified rows; rejections={rejects}",flush=True)
        if not chosen: raise RuntimeError(f"{n}: no verified rows")
        result.extend(chosen)
    assert len({r["id"] for r in result})==len(result)
    a.output.write_text(json.dumps(result,separators=(",",":"),ensure_ascii=False)+"\n",encoding="utf-8")
    print("TOTAL",len(result),"bytes",a.output.stat().st_size,"seconds",round(time.monotonic()-start,2),"rejections",rejects,flush=True)

if __name__=="__main__":
    main()
