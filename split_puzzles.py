"""Split verified rows into immutable 100-question JSON batches and a manifest."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

def dump(value):
    return (json.dumps(value,ensure_ascii=False,separators=(",",":"))+"\n").encode()

def split(rows, out, curated):
    assert rows and len({r["id"] for r in rows})==len(rows)
    groups=defaultdict(list)
    for r in rows:
        assert r["plies"]%2==1 and len(r["pv"])==r["plies"] and r["tree"]["sfen"]==r["sfen"]
        if curated:
            assert r["source"]=="Generated Tsume-Shogi v6"
            assert isinstance(r["solver_nodes"],int) and r["solver_nodes"]>=0
        groups[r["plies"]].append(r)
    out.mkdir(parents=True,exist_ok=True)
    manifest={"version":1,"source":"v6" if curated else "prototype","total":len(rows),"groups":[]}
    for n,group in sorted(groups.items()):
        batches=[]
        for i in range(0,len(group),100):
            chunk=group[i:i+100]
            data=dump(chunk)
            name=f"ply{n:02d}-{i//100+1:03d}-{sha256(data).hexdigest()[:12]}.json"
            (out/name).write_bytes(data)
            batches.append({"file":name,"count":len(chunk),"first":i+1,"last":i+len(chunk),"bytes":len(data)})
        manifest["groups"].append({"plies":n,"count":len(group),"batches":batches})
    (out/"manifest.json").write_bytes(dump(manifest))
    print("PACKED",len(rows),"questions",sum(len(g["batches"]) for g in manifest["groups"]),"batches",sum(b["bytes"] for g in manifest["groups"] for b in g["batches"]),"bytes")
    return manifest

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("input",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--curated",action="store_true")
    a=p.parse_args()
    split(json.loads(a.input.read_text()),a.output,a.curated)
