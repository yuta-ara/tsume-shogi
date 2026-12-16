"""Combine certified catalogs, keep the highest-interest unique puzzles per ply."""
import argparse, json, math, shutil, tempfile
from collections import Counter, defaultdict
from pathlib import Path
from curate_interest import sig
from import_v6 import key
from split_puzzles import split

CAP=10000
ROOT=Path("data/interest-v4")
LEFT=Path("data/interest-v4-left")

def batches(folder):
    m=folder/"manifest.json"
    if not m.exists(): return
    manifest=json.loads(m.read_text())
    for g in manifest["groups"]:
        for b in g["batches"]:
            p=folder/b["file"]
            rows=json.loads(p.read_text())
            if len(rows)!=b["count"] or any(r["plies"]!=g["plies"] for r in rows):
                raise ValueError(f"invalid batch {p}")
            yield p, rows

def choose(entries):
    seen_id=set(); seen_board=set(); seen_line=set(); counts=Counter()
    dropped=Counter(); kept=[]
    for score, ident, ply, board, line, path, offset in sorted(entries,key=lambda e:(-e[0],e[1],str(e[5]),e[6])):
        if ident in seen_id or board in seen_board or line in seen_line:
            dropped["duplicate"]+=1
            continue
        if counts[ply]>=CAP:
            dropped["over_cap"]+=1
            continue
        seen_id.add(ident);seen_board.add(board);seen_line.add(line)
        counts[ply]+=1;kept.append((score,ident,ply,path,offset))
    return kept,counts,dropped

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--stages",type=Path)
    a=ap.parse_args()
    sources=[p for p in (ROOT,LEFT) if (p/"manifest.json").is_file()]
    stages=[]
    if a.stages:
        for p in sorted(a.stages.glob("part*")):
            if (p/"manifest.json").is_file(): sources.append(p)
            if (p/"report.json").is_file():
                r=json.loads((p/"report.json").read_text())
                stages.append({"partition":p.name,"scan_complete":r.get("scan_complete",False),"remaining_graph_pairs":r.get("remaining_graph_pairs"),"accepted":r.get("accepted",{})})
        if not stages: raise RuntimeError("No stage reports; leave published catalog unchanged")
    if not sources: raise RuntimeError("No source catalogs")
    entries=[];input_counts=Counter()
    for folder in sources:
        for path,rows in batches(folder):
            for i,r in enumerate(rows):
                if r["verification"]["status"]!="verified": raise ValueError(f"Unverified row {r['id']}")
                score=r["interest_score"]
                if not isinstance(score,(int,float)) or not math.isfinite(score): raise ValueError("Invalid interest score")
                ply=r["plies"]
                entries.append((score,str(r["id"]),ply,key(r["sfen"]),sig(r),path,i))
                input_counts[ply]+=1
    kept,counts,dropped=choose(entries)
    del entries
    if not kept: raise RuntimeError("No verified rows")
    # Keep at most one length in memory; rank all lengths globally by interest before selecting.
    by_ply=defaultdict(list)
    for item in kept: by_ply[item[2]].append(item)
    with tempfile.TemporaryDirectory(dir=".") as temp:
        out=Path(temp)/"catalog";out.mkdir()
        manifest={"version":1,"source":"v6","total":len(kept),"groups":[]}
        for ply,items in sorted(by_ply.items()):
            by_file=defaultdict(list)
            for order,(_,ident,_,path,offset) in enumerate(items):
                by_file[path].append((order,ident,offset))
            rows=[None]*len(items)
            for path,refs in by_file.items():
                batch=json.loads(path.read_text())
                for order,ident,offset in refs:
                    r=batch[offset]
                    if str(r["id"])!=ident: raise ValueError("Source changed")
                    rows[order]=r
            assert all(rows) and len(rows)<=CAP
            assert all(x["interest_score"]>=y["interest_score"] for x,y in zip(rows,rows[1:]))
            m=split(rows,out,True)
            manifest["groups"].extend(m["groups"])
            del rows
        (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,separators=(",",":"))+"\n")
        report={"policy":"global interest descending, unique id/initial position/translated or reflected solution pattern; max 10000 per length","input":dict(input_counts),"accepted":dict(counts),"removed":dict(dropped),"total":len(kept),"bytes":sum(b["bytes"] for g in manifest["groups"] for b in g["batches"]),"central_scan":stages,"central_scan_complete":len(stages)==10 and all(r["scan_complete"] for r in stages)}
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
        for folder in (ROOT,LEFT):
            if folder.exists(): shutil.rmtree(folder)
        out.rename(ROOT)
        print("FINAL",json.dumps(report,ensure_ascii=False),flush=True)

if __name__=="__main__": main()
