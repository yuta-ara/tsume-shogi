"""Transfer matrix job results using temporary Git branches, not Actions artifacts."""
import argparse,json
from collections import Counter
from pathlib import Path
from split_puzzles import split
from curate_interest import select, emit, PLIES, VERSION

ROOT=Path("data/interest-v2")
def read(folder):
    mf=folder/"manifest.json"
    if not mf.exists(): return []
    return [r for g in json.loads(mf.read_text())["groups"] for b in g["batches"] for r in json.loads((folder/b["file"]).read_text())]

def seed(ply,dst):
    for folder,target in [(ROOT,dst),(ROOT/"expert",dst/"expert")]:
        rows=[r for r in read(folder) if r["plies"]==ply]
        if rows: split(rows,target,True)
    saved=ROOT/"parallel-checkpoints"/f"ply{ply:02d}.json"
    if saved.exists():
        emit(dst/"checkpoint.json",json.loads(saved.read_text()))
    # The previous serial run used the same v2 filter. Reuse completed shard
    # pairs for this length; partial shards remain eligible for rescan.
    elif (ROOT/"checkpoint.json").exists():
        old=json.loads((ROOT/"checkpoint.json").read_text())
        if old.get("version")==VERSION:
            done=[v for v in old["done"] if f"/ply{ply:02d}/" in v]
            emit(dst/"checkpoint.json",{"version":VERSION,"done":done,"metadata":{},"quality_rejected":{},"graph_candidates":0,"seconds":0})

def merge(src):
    rows={r["id"]:r for r in read(ROOT)+read(ROOT/"expert")}
    reports={};completed=[]
    for n in PLIES:
        d=src/f"ply{n:02d}"
        cp=d/"checkpoint.json"
        if not cp.exists():continue
        for r in read(d)+read(d/"expert"):
            assert r["plies"]==n and r["verification"]["status"]=="verified"
            assert r["expert"]==all(r["expert_conditions"].values())
            rows[r["id"]]=r
        emit(ROOT/"parallel-checkpoints"/f"ply{n:02d}.json",json.loads(cp.read_text()))
        if (d/"report.json").exists():reports[n]=json.loads((d/"report.json").read_text())
        completed.append(n)
    if not completed: raise RuntimeError("No completed partition checkpoints")
    # Keep both top-ranked normal and expert candidates, deduplicated by the
    # existing translated/reflected line signature.
    normal={n:select([r for r in rows.values() if r["plies"]==n],1000) for n in PLIES}
    expert={n:select([r for r in rows.values() if r["plies"]==n and r["expert"]],1000) for n in PLIES}
    for groups,folder in [(normal,ROOT),(expert,ROOT/"expert")]:
        final=[r for n in PLIES for r in groups[n]]
        if final:split(final,folder,True)
    hist=Counter(int(r["interest_score"]//10)*10 for group in normal.values() for r in group)
    emit(ROOT/"parallel-report.json",{"version":VERSION,"completed_partitions":completed,"accepted":{n:len(v) for n,v in normal.items()},"expert_accepted":{n:len(v) for n,v in expert.items()},"score_histogram":dict(hist),"reports_by_length":reports,"metadata_note":"metadata scan is repeated per length; do not add source row counts","note":"failed/missing partitions retain previous published data"})
    print("PARALLEL RESULT",json.dumps({"normal":{n:len(v) for n,v in normal.items()},"expert":{n:len(v) for n,v in expert.items()},"completed":completed}))

if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="action",required=True)
    s=sub.add_parser("seed");s.add_argument("ply",type=int,choices=PLIES);s.add_argument("path",type=Path)
    m=sub.add_parser("merge");m.add_argument("path",type=Path)
    a=p.parse_args()
    if a.action=="seed":seed(a.ply,a.path)
    else:merge(a.path)
