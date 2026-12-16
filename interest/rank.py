"""Absolute merit plus robust contrast within a length, with a spread floor for ties."""
import math
from collections import defaultdict,Counter
from statistics import median,mean
from measures import clamp


def groups(rows, key):
    out=defaultdict(list)
    for r in rows:out[key(r)].append(r)
    return out


def sigmoid(z):
    return 100/(1+math.exp(-max(-40,min(40,z))))


def calibrated(raw,center,spread,c):
    absolute=sigmoid((raw-c['center'])/c['scale'])
    relative=sigmoid(c['contrast']*(raw-center)/spread)
    return round((1-c['relative'])*absolute+c['relative']*relative,2)


def rank(rows,cfg):
    c=cfg['calibration']
    refs={}
    for n,group in groups(rows,lambda r:r['plies']).items():
        center=median(r['raw'] for r in group)
        spread=max(c['min_spread'],1.4826*median(abs(r['raw']-center) for r in group))
        refs[n]=[center,spread]
        for r in group:
            r['score']=calibrated(r['raw'],center,spread,c)
    rows.sort(key=lambda r:(-r['score'],r['id']))
    for i,r in enumerate(rows):r['rank']=i+1
    return refs


def ranks(xs):
    out=[0]*len(xs)
    order=sorted(range(len(xs)),key=xs.__getitem__)
    i=0
    while i<len(order):
        j=i+1
        while j<len(order) and xs[order[i]]==xs[order[j]]:j+=1
        for k in order[i:j]:out[k]=(i+j+1)/2
        i=j
    return out


def rho(x,y):
    if len(x)<2:return None
    pairs=list(zip(ranks(x),ranks(y)))
    avg=(len(x)+1)/2
    den=math.sqrt(sum((i-avg)**2 for i,_ in pairs)*sum((j-avg)**2 for _,j in pairs))
    return round(sum((i-avg)*(j-avg) for i,j in pairs)/den,4) if den else None


def human(rows,labels):
    data=[(labels[r['id']],r['score']) for r in rows if r['id'] in labels]
    if len(data)<2:return {'n':len(data),'spearman':None,'pair_agreement':None}
    pairs=[(a-c)*(b-d) for i,(a,b) in enumerate(data) for c,d in data[:i] if a!=c]
    return dict(n=len(data),spearman=rho(*zip(*data)),pair_agreement=(
        sum(1 if x>0 else .5 if x==0 else 0 for x in pairs)/len(pairs) if pairs else None))


def summary(rows,cfg,labels):
    def avg(seq):
        v=list(seq)
        return round(mean(v),2) if v else None
    def cohort(group):
        return dict(n=len(group),keep=sum(r['score']>=cfg['threshold'] for r in group),
                    mean=avg(r['score'] for r in group),min=min(r['score'] for r in group),
                    max=max(r['score'] for r in group))
    by_n=groups(rows,lambda r:r['plies'])
    out=cohort(rows)
    out['lengths']={k:cohort(v) for k,v in sorted(by_n.items())}
    out['human']=human(rows,labels)
    out['frequency']={t:sum(r['counts'][t]>0 for r in rows) for t in rows[0]['counts']}
    out['examples']={n:[[r['id'],r['score'],r['variety'],round(r['repeat'],3),r['effective']] for r in (v[0],v[-1])] for n,v in sorted(by_n.items())}
    out['with_simple_exchange']=sum(r['exchanges']>0 for r in rows)
    out['with_innovation']=[sum(r['novelty'][i]>0 for r in rows) for i in range(3)]
    out['models']={}
    reference={}
    for k,v in by_n.items():
        c=median(r['raw'] for r in v)
        reference[k]=(c,max(4.,1.4826*median(abs(r['raw']-c) for r in v)))
    for r in rows:
        r['mixed40']=calibrated(r['raw'],*reference[r['plies']],dict(cfg['calibration'],relative=.60))

    # Matched comparison at the same length. No labels are inferred from the score.
    for field in ('additive','initial','six','raw','mixed40','score'):
        values=[r[field] for r in rows]
        diffs=[]
        for n,group in by_n.items():
            a=[r[field] for r in group if r['repeat']>=.35 and r['variety']<=6]
            b=[r[field] for r in group if r['repeat']<.15 and r['variety']>=9]
            if a and b:
                diffs.append([n,len(a),len(b),round(mean(b)-mean(a),2)])
        out['models'][field]=dict(length_rho=rho([r['plies'] for r in rows],values),
            at_ceiling=sum(x>=100 for x in values),at_floor=sum(x<=0 for x in values),
            same_length_gap=avg(v[-1] for v in diffs),contrasts=sorted(diffs))
    # Within-length pair comparisons independent of compression labels.
    for field in ('mixed40','score'):
        d=[]
        for n,group in sorted(by_n.items()):
            lo=[r[field] for r in group if r['fixed']>=3 and not r['counts']['T06']]
            hi=[r[field] for r in group if r['fixed']==0 and r['counts']['T06'] and
                r['counts']['T01']-r['exchanges']>=2]
            if len(lo)>=5 and len(hi)>=5:d.append([n,len(lo),len(hi),round(mean(hi)-mean(lo),2)])
        out['models'][field].update(fixed_vs_rich=d,fixed_gap=avg(x[-1] for x in d))
    for field in ('search','defenses'):
        c=Counter()
        for r in rows:c.update(r[field])
        out[field]=c
    return out
