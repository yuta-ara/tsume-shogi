"""Resumable, bounded artistic curation; publish only verified rows.
The source is pinned to v6. Each completed metadata/graph shard combination is
checkpointed. Run a wider range later to increase coverage, not lower quality.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
import json, os, subprocess, time, math, hashlib, re
from pathlib import Path
import pyarrow.parquet as pq
from huggingface_hub import HfApi
import yaml
import shogi
import import_v6 as src
from split_puzzles import split

PLIES=(5,7,9,11,13)
src.PLIES=PLIES
VERSION="3.0-expert-definition"
TOTAL_SOURCE=13_751_163

def emit(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    tmp.replace(path)

def simple(row):
    pv=row["main_line"].split()
    if len(pv)!=row["mate_ply"]: return False
    if len(pv)>=3 and pv[1][1]!="*" and pv[1][2:4]==pv[0][2:4] and pv[2][1]!="*" and pv[2][2:4]==pv[1][2:4]: return False
    return True

def quality_reason(r):
    # Mutually exclusive first-failure counts; order is explicit.
    if not r["is_representative"]: return "duplicate_source"
    if not r["unique_first_move"]: return "first_move_not_unique"
    if not r["defense_coverage_verified"]: return "defense_unverified"
    for flag in src.FLAGS:
        if r[flag] is not False: return flag
    if r["pipeline_version"] not in {"0.18.0","0.19.0"} or r["judge_engine"]!="kh": return "untrusted_source_version"
    cells,turn,hands=src.parse(r["sfen"])
    if turn!="b" or cells.count("k")!=1 or "K" in cells: return "invalid_initial_kings"
    k=cells.index("k")
    region=os.environ.get("TSUME_KING_REGION","right")
    if region=="middle-ranks":
        if not 3<=k//9<6: return "king_outside_1d_9f"
    elif region in {"right","left-center"}:
        if k//9>=3 or (k%9<6 if region=="right" else k%9>=6):
            return "king_outside_1a_3c" if region=="right" else "king_outside_4a_9c"
    else: raise RuntimeError("invalid TSUME_KING_REGION")
    if any(p.startswith("+") and p[-1].upper() not in "RB" for p in cells): return "initial_promoted_piece"
    return None

def library_verify(row):
    """Independent python-shogi move legality for the main line and all exported
    longest branches. Source graph proof covers shorter defenses separately."""
    def replay(board,node):
        if src.key(board.sfen())!=src.key(node["sfen"]): raise ValueError("library position mismatch")
        for u,m in node["moves"].items():
            if m["kind"] not in ("correct","mate"): continue
            move=shogi.Move.from_usi(u)
            if not board.is_legal(move): raise ValueError("library illegal attack")
            board.push(move)
            if not board.is_check(): raise ValueError("library no check")
            if src.key(board.sfen())!=src.key(m["sfen"]): raise ValueError("library attack mismatch")
            if m["kind"]=="mate":
                if any(board.legal_moves): raise ValueError("library not mate")
            else:
                for r in m["replies"]:
                    move=shogi.Move.from_usi(r["move"])
                    if not board.is_legal(move): raise ValueError("library illegal defense")
                    board.push(move);replay(board,r["next"]);board.pop()
            board.pop()
    b=shogi.Board(row["sfen"])
    replay(b,row["tree"])
    for i,u in enumerate(row["pv"]):
        m=shogi.Move.from_usi(u)
        if not b.is_legal(m): raise ValueError("library PV illegal")
        b.push(m)
        if i%2==0 and not b.is_check(): raise ValueError("library PV noncheck")
    if not b.is_check() or any(b.legal_moves): raise ValueError("library PV not mate")
    return True

def score_chunk(chunk):
    results=[];rejects=Counter()
    proc=subprocess.Popen(["node","score_interest.cjs"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf-8",bufsize=1)
    try:
        for r,raw in chunk:
            try:
                row=src.convert(r,raw)
                nodes=row.get("solver_nodes")
                if type(nodes) is not int or nodes<0:
                    rejects["invalid_solver_nodes"]+=1;continue
                library_verify(row)
                proc.stdin.write(json.dumps({"row":row,"raw":raw},separators=(",",":"))+"\n");proc.stdin.flush()
                line=proc.stdout.readline()
                if not line: raise RuntimeError("scorer exited")
                out=json.loads(line)
                if not out["ok"]: rejects[out["reason"]]+=1;continue
                row=out["row"]
                # Preserve the original exact integer across JavaScript scoring.
                row["solver_nodes"]=nodes
                row["verification"]["library"]="python-shogi 1.1.1: legal main line and longest branches"
                results.append(row)
            except (ValueError,KeyError,TypeError,StopIteration,IndexError,RecursionError) as e:
                rejects[str(e)[:100]]+=1
    finally:
        proc.stdin.close()
        proc.wait(timeout=30)
    return results,rejects

def sig(row):
    # Translation/reflection invariant movement pattern relative to initial king.
    cells,_,_=src.parse(row["sfen"]);k=cells.index("k");kx,ky=k%9,k//9
    def xy(s): return (9-int(s[0])-kx,ord(s[1])-97-ky)
    def pattern(sign):
        out=[]
        for m in row["pv"]:
            x,y=xy(m[2:4]);from_=m[0] if m[1]=="*" else (sign*xy(m[:2])[0],xy(m[:2])[1])
            out.append((from_,sign*x,y,m.endswith("+")))
        return json.dumps(out,separators=(",",":"))
    return min(pattern(1),pattern(-1))

def select(rows,goal):
    chosen=[];seen=set();lines=set()
    # Source representatives already remove near-identical diagrams. Additional
    # translated/reflected solution patterns are suppressed at selection.
    for r in sorted(rows,key=lambda r:(-r["interest_score"],r["id"])):
        if r["id"] in seen or sig(r) in lines: continue
        seen.add(r["id"]);lines.add(sig(r));chosen.append(r)
        if len(chosen)>=goal: break
    return chosen

def clean_split(rows,folder):
    m=split(rows,folder,True)
    keep={b["file"] for g in m["groups"] for b in g["batches"]}
    for f in folder.glob("ply*-*.json"):
        if f.name not in keep: f.unlink()

def main():
    global PLIES
    p=argparse.ArgumentParser()
    p.add_argument("--plies",type=int,nargs="+",default=None)
    p.add_argument("--partition",type=int,default=0)
    p.add_argument("--partitions",type=int,default=1)
    p.add_argument("--total-goal",type=int,default=0)
    p.add_argument("--normal-cap",type=int,default=0)
    p.add_argument("--goal",type=int,default=1000)
    p.add_argument("--light-shards",type=int,default=4)
    p.add_argument("--tree-shards",type=int,default=3)
    p.add_argument("--seconds",type=int,default=420)
    p.add_argument("--workers",type=int,default=2)
    p.add_argument("--output",type=Path,default=Path("data/interest-v2"))
    a=p.parse_args()
    start=time.monotonic();deadline=start+a.seconds
    cp=a.output/"checkpoint.json"
    progress=json.loads(cp.read_text()) if cp.exists() else {"version":VERSION,"done":[],"metadata":{},"quality_rejected":{},"graph_candidates":0,"seconds":0}
    if progress["version"]!=VERSION: raise RuntimeError("score version changed; use new output")
    prior_seconds=progress["seconds"]
    existing={}
    for folder in (a.output,a.output/"expert"):
        mf=folder/"manifest.json"
        if mf.exists():
            for g in json.loads(mf.read_text())["groups"]:
                for b in g["batches"]:
                    for r in json.loads((folder/b["file"]).read_text()):existing[r["id"]]=r
    files=HfApi().list_repo_files(src.REPO,repo_type="dataset",revision=src.REV)
    PLIES=tuple(sorted(set(a.plies or [int(m.group(1)) for f in files if (m:=re.match(r"solution_tree/default/ply(\d+)/train-part-",f)) and int(m.group(1))>=3 and int(m.group(1))%2])))
    src.PLIES=PLIES
    card=Path(src.download("README.md")).read_text()
    cfg=next(c for c in yaml.safe_load(card.split("---",2)[1])["configs"] if c["config_name"]=="default")
    patterns=[]
    for entry in cfg["data_files"]:
        if entry["split"]=="train":
            v=entry["path"];patterns.extend([v] if isinstance(v,str) else v)
    light=sorted(f for f in files if f.endswith(".parquet") and any(fnmatch(f,p) for p in patterns))
    chosen_light=light[:a.light_shards]
    if not chosen_light: raise RuntimeError("no light shards")
    selected={n:{} for n in PLIES};rejects=Counter(progress["quality_rejected"]);done=set(progress["done"])
    for f in chosen_light:
        if time.monotonic()>=deadline: break
        stats=Counter()
        for batch in pq.ParquetFile(src.download(f)).iter_batches(batch_size=16384,columns=src.COLS):
            for r in batch.to_pylist():
                stats["read"]+=1
                if r["mate_ply"] not in PLIES: continue
                stats["target_length"]+=1
                try:
                    reason=quality_reason(r)
                    if reason: stats["source_quality_excluded"]+=1;stats["reject:"+reason]+=1;continue
                    if not simple(r): stats["initial_exchange"]+=1;continue
                except (ValueError,IndexError,KeyError):stats["invalid_line"]+=1;continue
                stats["eligible"]+=1
                if int.from_bytes(hashlib.sha256(str(r["id"]).encode()).digest()[:8],"big")%a.partitions!=a.partition: continue
                selected[r["mate_ply"]][r["id"]]=(r,f)
        progress["metadata"][f]=dict(stats)
        print("METADATA",f,dict(stats),flush=True)
    available={n:sorted(f for f in files if f.startswith(f"solution_tree/default/ply{n:02d}/train-part-") and f.endswith(".parquet")) for n in PLIES}
    def checkpoint():
        nonlocal existing
        progress["seconds"]=round(prior_seconds+time.monotonic()-start,2)
        all_rows=list(existing.values())
        if a.normal_cap:
            # Keep up to 1000 ordinary puzzles per bucket, plus every distinct expert.
            ordinary=select([r for r in all_rows if not r["expert"]],a.normal_cap)
            expert_rows=select([r for r in all_rows if r["expert"]],len(all_rows)+1)
            expert_sigs={sig(r) for r in expert_rows}
            limited=[r for r in ordinary if sig(r) not in expert_sigs]+expert_rows
        else:
            limited=select(all_rows,a.total_goal) if a.total_goal else all_rows
            expert_rows=select([r for r in limited if r["expert"]],len(limited)+1)
        groups={n:select([r for r in limited if r["plies"]==n],len(limited)+1) for n in PLIES}
        final=[r for n in PLIES for r in groups[n]]
        experts={n:[r for r in final if r["plies"]==n and r["expert"]] for n in PLIES}
        expert_rows=[r for n in PLIES for r in experts[n]]
        if final:clean_split(final,a.output)
        if expert_rows and os.environ.get("TSUME_NO_EX_COPY")!="1":clean_split(expert_rows,a.output/"expert")
        existing={r["id"]:r for r in final+expert_rows}
        progress["done"]=sorted(done);progress["quality_rejected"]=dict(rejects)
        emit(cp,progress)
        tech=Counter(t for r in final for t in r["techniques"])
        hist=Counter(f"{int(r['interest_score']//10)*10:02d}-{int(r['interest_score']//10)*10+9:02d}" for r in final)
        required={lf+"|"+f for n in PLIES for f in available[n][:a.tree_shards] for lf in {lf for _,lf in selected[n].values()}}
        report={"remaining_graph_pairs":len(required-done),"scan_complete":len(progress["metadata"])==len(light) and not(required-done),"normal_cap_per_bucket":a.normal_cap,"source":src.REPO,"revision":src.REV,"source_default_total":TOTAL_SOURCE,"source_light_shards":len(light),"source_graph_shards":{n:len(v) for n,v in available.items()},
            "metadata_read":sum(s["read"] for s in progress["metadata"].values()),"metadata_quality_excluded":sum(s.get("source_quality_excluded",0)+s.get("invalid_line",0) for s in progress["metadata"].values()),
            "initial_conditions_excluded":sum(s.get("initial_exchange",0) for s in progress["metadata"].values()),"metadata_rejections_by_condition":dict(sum((Counter({k[7:]:v for k,v in s.items() if k.startswith("reject:")}) for s in progress["metadata"].values()),Counter())),"graph_candidates_processed":progress["graph_candidates"],"quality_pass_attempts":progress.get("quality_pass_attempts",0),"expert_pass_attempts":progress.get("expert_pass_attempts",0),"graph_rejections":dict(rejects),
            "accepted":{n:len(v) for n,v in groups.items()},"expert_accepted":{n:len(v) for n,v in experts.items()},"expert_subset":True,"score_histogram":dict(hist),"techniques":dict(tech),
            "best":{n:{"id":v[0]["id"],"score":v[0]["interest_score"],"sfen":v[0]["sfen"],"pv":v[0]["pv"]} for n,v in groups.items() if v},
            "unread_source_rows":TOTAL_SOURCE-sum(s["read"] for s in progress["metadata"].values()),"elapsed_seconds_current":round(time.monotonic()-start,2),"cumulative_completed_seconds":progress["seconds"],
            "quality_policy":"strict source flags, all stored proof nodes and legal coverage independently checked, python-shogi replay; source KH supplies no-longer-mate verdict","artistic_policy":"original 20 weights sum to 100; no human calibration; local causal estimates marked","checkpoint_pairs":len(done),"target_per_length":a.goal,"provisional_min_interest":None,"graph_processed_count_kind":"attempts; partially completed shards can be replayed"}
        emit(a.output/"report.json",report);print("RESULT",json.dumps(report,ensure_ascii=False),flush=True)
    # Round robin by length; short time budget cannot starve 11/13-ply classes.
    for index in range(a.tree_shards):
        for n in PLIES:
            if time.monotonic()>=deadline:checkpoint();return
            if index>=len(available[n]):continue
            f=available[n][index]
            active={k:(r,lf) for k,(r,lf) in selected[n].items() if lf+"|"+f not in done}
            if not active:continue
            pairs={lf+"|"+f for _,lf in active.values()}
            print("GRAPH",n,f,"candidates",len(active),flush=True)
            completed=True
            with ThreadPoolExecutor(max_workers=a.workers) as pool:
                for batch in pq.ParquetFile(src.download(f)).iter_batches(batch_size=1024,columns=["id","solution"]):
                    if time.monotonic()>=deadline:completed=False;break
                    items=[(active[x["id"]][0],x["solution"]) for x in batch.to_pylist() if x["id"] in active and x["id"] not in existing]
                    chunks=[items[i::a.workers] for i in range(a.workers)]
                    for rows,rej in pool.map(score_chunk,[c for c in chunks if c]):
                        rejects.update(rej)
                        for r in rows:existing[r["id"]]=r
                        progress["quality_pass_attempts"]=progress.get("quality_pass_attempts",0)+len(rows)
                        progress["expert_pass_attempts"]=progress.get("expert_pass_attempts",0)+sum(r["expert"] for r in rows)
                    progress["graph_candidates"]+=len(items)
                    if a.total_goal and len(existing)>=a.total_goal and len(select(list(existing.values()),a.total_goal))>=a.total_goal:
                        completed=False;break
            if completed:done.update(pairs)
            progress["seconds"]=round(prior_seconds+time.monotonic()-start,2)
            checkpoint()
            if not completed or (a.total_goal and len(existing)>=a.total_goal):return
    checkpoint()

if __name__=="__main__":main()
