"""Transfer matrix job results using temporary Git branches, not Actions artifacts."""
import argparse,json,os
from collections import Counter
from pathlib import Path
from split_puzzles import split
from curate_interest import select, emit, PLIES, VERSION

ROOT=Path(os.environ.get("TSUME_CATALOG_ROOT","data/interest-v4"))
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
    # Reuse earlier completed partitions if an individual runner fails.
    for n in range(10):
        d=ROOT/"bucket-checkpoints"/f"part{n:02d}"
        if (d/"checkpoint.json").exists():
            for r in read(d): rows[r["id"]]=r
            if (d/"report.json").exists(): reports[n]=json.loads((d/"report.json").read_text())
    for n in range(10):
        d=src/f"part{n:02d}"
        if not (d/"checkpoint.json").exists():continue
        part=read(d)
        for r in part:
            assert r["verification"]["status"]=="verified"
            assert r["expert"]==all(r["expert_conditions"].values())
            rows[r["id"]]=r
        import shutil
        dst=ROOT/"bucket-checkpoints"/f"part{n:02d}"
        if dst.exists(): shutil.rmtree(dst)
        shutil.copytree(d,dst)
        if (d/"report.json").exists():reports[n]=json.loads((d/"report.json").read_text())
        completed.append(n)
    if not completed: raise RuntimeError("No completed partitions")
    # Retain prior published puzzles in their existing catalog; new run has its own catalog.
    from curate_interest import clean_split
    # Preserve expert representatives if a similar ordinary puzzle exists.
    experts=select([r for r in rows.values() if r["expert"]],len(rows)+1)
    from curate_interest import sig
    expert_sigs={sig(r) for r in experts}
    ordinary=select([r for r in rows.values() if not r["expert"] and sig(r) not in expert_sigs],len(rows)+1)
    final=sorted(ordinary+experts,key=lambda r:(-r["interest_score"],r["id"]))
    target=ROOT
    if final:clean_split(final,target)
    # Expert puzzles are already included in the main catalog.
    import shutil
    if (target/"expert").exists(): shutil.rmtree(target/"expert")
    emit(target/"report.json",{"completed_partitions":completed,"accepted":dict(Counter(r["plies"] for r in final)),"expert_accepted":dict(Counter(r["plies"] for r in experts)),"total":len(final),"scan_complete":len(reports)==10 and all(r.get("scan_complete",False) for r in reports.values()),"remaining_graph_pairs":sum(r.get("remaining_graph_pairs",0) for r in reports.values()),"reports":reports})
    if len(reports)==10 and all(r.get("scan_complete",False) for r in reports.values()):
        shutil.rmtree(ROOT/"bucket-checkpoints",ignore_errors=True)
    print("PARALLEL RESULT",len(final),len(experts),completed)

if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="action",required=True)
    s=sub.add_parser("seed");s.add_argument("ply",type=int,choices=range(10));s.add_argument("path",type=Path)
    m=sub.add_parser("merge");m.add_argument("path",type=Path)
    a=p.parse_args()
    if a.action=="seed":seed(a.ply,a.path)
    else:merge(a.path)
