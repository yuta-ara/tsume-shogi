"""Two independent passes: PV observations, then optional selected DFPN queries."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import subprocess
import time
from common import HERE,ROOT,sources,sha,dump,pack,unpack,read_source,lure_order,json

CFG=json.loads((HERE/'probe.json').read_bytes())
CODE=sha((HERE/'observe.cpp').read_bytes()+(HERE/'common.py').read_bytes()+HERE.joinpath('extract.py').read_bytes())
PROC=None


def ask(row, deep):
    global PROC
    if PROC is None:
        PROC=subprocess.Popen(['./observe'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    args=['D' if deep else 'L',str(CFG['nodes']),str(CFG['checks']),str(len(row['pv'])),row['s'],*row['pv']]
    if deep:
        for i, obs in enumerate(row['obs']):
            m=row['pv'][i*2]
            ranked=lure_order(obs,m,CFG['choice'])
            alt=ranked[0][1] if ranked else '-'
            promo=m+'+' if any(x[0]==m+'+' for x in obs[4]) else '-'
            defense=row['pv'][i*2+1] if 2*i+1<len(row['pv']) else '-'
            args.extend([alt,row['hints'][i].get(alt,'-'),promo,defense,str(int(row['full']))])
    print(' '.join(args),file=PROC.stdin,flush=True)
    try:
        out=json.loads(PROC.stdout.readline())
        if len(out)!=(len(row['pv'])+1)//2:
            raise ValueError('truncated observation')
        return out
    except Exception as e:
        raise ValueError(row['id']) from e


def worker(job):
    deep,(name,path,full)=job
    light=ROOT/'light'/(name+'.gz')
    tag=[CODE,sha(path.read_bytes())]
    rows=unpack(light,tag)
    if rows is None:
        if deep:
            raise ValueError('run light extraction first: '+name)
        rows=read_source(path,full)
        old={r['id']:r for r in unpack(light) or [] if r.get('code')==CODE}
        for r in rows:
            prev=old.get(r['id'])
            if prev and (prev['s'],prev['pv'])==(r['s'],r['pv']):
                r['obs']=prev['obs']
            else:
                r['obs']=ask(r,False)
            r['code']=CODE
        pack(light,tag,rows)
        return name,len(rows),len(rows)
    if not deep:
        return name,len(rows),0
    target=ROOT/'deep'/(name+'.gz')
    stamp=[tag,CFG]
    if unpack(target,stamp) is not None:
        return name,len(rows),0
    old={k:(key,data) for k,key,data in unpack(target) or []}
    values=[]
    fresh=0
    for r in rows:
        # Do not depend on scoring or publication parameters.
        key=sha(dump([CODE,CFG,r['s'],r['pv'],r['hints'],r['full']]))
        before=old.get(r['id'])
        if before and before[0]==key:
            deep_data=before[1]
        else:
            deep_data=ask(r,True)
            fresh+=1
        values.append([r['id'],key,deep_data])
    pack(target,stamp,values)
    return name,len(rows),fresh


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('stage', choices=['light','deep'])
    ap.add_argument('--jobs',type=int,default=4)
    a=ap.parse_args()
    start=time.monotonic()
    total=fresh=0
    jobs=list(sources())
    with ProcessPoolExecutor(a.jobs) as pool:
        for i,(name,n,changed) in enumerate(pool.map(worker,[(a.stage=='deep',s) for s in jobs])):
            total+=n
            fresh+=changed
            if i%50==0 or i+1==len(jobs):
                print(a.stage,i+1,name,'rows',total,'updated',fresh,'seconds',round(time.monotonic()-start,2),flush=True)
    if not total:
        raise ValueError('no sources')
