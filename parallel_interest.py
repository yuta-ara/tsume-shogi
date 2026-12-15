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

def seed(part,dst):
    saved=ROOT/"bucket-checkpoints"/f"part{part:02d}"
    if saved.exists():
        import shutil
        shutil.copytree(saved,dst,dirs_exist_ok=True)

def merge(src):
    rows={};reports={};completed=[]
    for n in range(10):
        d=src/f"part{n:02d}"
        if not (d/"checkpoint.json").exists():continue
        part=read(d)
        for r in part:
            assert r["verification"]["status"]=="verified"
            assert r["expert"]==all(r["expert_conditions"].values())
            rows[r["id"]]=r
        import shutil
        shutil.copytree(d,ROOT/"bucket-checkpoints"/f"part{n:02d}",dirs_exist_ok=True)
        if (d/"report.json").exists():reports[n]=json.loads((d/"report.json").read_text())
        completed.append(n)
    if not completed: raise RuntimeError("No completed partitions")
    # Retain prior published puzzles in their existing catalog; new run has its own catalog.
    final=select(list(rows.values()),5000)
    target=Path("data/interest-v3")
    if final:split(final,target,True)
    experts=[r for r in final if r["expert"]]
    if experts:split(experts,target/"expert",True)
    emit(target/"report.json",{"completed_partitions":completed,"accepted":dict(Counter(r["plies"] for r in final)),"expert_accepted":dict(Counter(r["plies"] for r in experts)),"total":len(final),"reports":reports})
    print("PARALLEL RESULT",len(final),len(experts),completed)

if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="action",required=True)
    s=sub.add_parser("seed");s.add_argument("ply",type=int,choices=range(10));s.add_argument("path",type=Path)
    m=sub.add_parser("merge");m.add_argument("path",type=Path)
    a=p.parse_args()
    if a.action=="seed":seed(a.ply,a.path)
    else:merge(a.path)
