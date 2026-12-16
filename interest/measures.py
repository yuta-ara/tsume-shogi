"""Interpretable indicators on cached pairs. All indices here count attacks from zero."""
from collections import Counter
from itertools import groupby
from math import log2
from statistics import mean
from trace import MAJOR, distance, direction

def clamp(x):
    return max(0.,min(1.,x))


def spans(xs):
    runs=[]
    start=0
    for value,group in groupby(xs):
        size=sum(1 for _ in group)
        if value is not None and value is not False:
            runs.append((start,size))
        start+=size
    return runs


def same(a,b,threshold=.77):
    if a==b:return True
    if not isinstance(a,tuple) or a[0]!=b[0]:return False
    weights=(0,1,2,3,2,1,2,1,2,2,1,1,1)
    return sum(w for w,x,y in zip(weights,a,b) if x==y)>=sum(weights)*threshold


def compress(xs,threshold=.77):
    """Minimum literal cost for a partition into literals or tandem repeats of period 1..10.
    Compare every copy to the first, avoiding drift through a series of near matches.
    """
    n=len(xs)
    costs=[0]+[n+1]*n
    parent=[None]*(n+1)
    for i in range(n):
        if costs[i]+1<costs[i+1]:
            costs[i+1]=costs[i]+1
            parent[i+1]=(i,0)
        for p in range(1,min(10,(n-i)//2)+1):
            for end in range(i+2*p,n+1,p):
                if not all(same(xs[i+j],xs[end-p+j],threshold) for j in range(p)):
                    break
                if costs[i]+p<=costs[end]:
                    costs[end]=costs[i]+p
                    parent[end]=(i,p)
    blocks=[]
    j=n
    while j:
        i,p=parent[j]
        if p:blocks.append((i,j,p))
        j=i
    return costs[n],blocks[::-1]


def entropy(xs):
    n=len(xs)
    h=-sum((v/n)*log2(v/n) for v in Counter(xs).values())
    return h,h/log2(n) if n>1 else 0.


def grams(xs):
    result={}
    for n in range(2,6):
        counts=Counter(tuple(xs[i:i+n]) for i in range(len(xs)-n+1))
        if counts:
            result[n]=dict(kinds=len(counts),counts=sorted(counts.values(),reverse=True),
                           repeat=1-len(counts)/sum(counts.values()))
    return result


def chain(e,f):
    # A stationary slider with a continuing role and repeated close checks.
    return bool(e['fixed'] & f['fixed'] and e['type']==f['type']
                and ('contact' in e['modes'] and 'contact' in f['modes'])
                and (e['focus']==f['focus'] or e['pattern'][3]==f['pattern'][3]))


def exchange(es,i):
    e=es[i]
    if not e['taken'] or i+1==len(es) or es[i+1]['dst']!=e['dst']:return False
    f=es[i+1]
    # Same attack square, same mechanism, no new flight control or opened line.
    return (set(e['modes'])-{'drop'}==set(f['modes'])-{'drop'}
            and e['after']==f['after'] and e['king']==f['king']
            and not f['promote'] and not f['interpose'] and e['fixed']==f['fixed'])


def T01(es,i):return es[i]['taken']
def T02(es,i):return i>0 and T01(es,i) and T01(es,i-1)
def T03(es,i):return T01(es,i) and es[i]['was'] in MAJOR
def T04(es,i):return es[i]['interpose']
def T05(es,i):return T12(es,i) and es[i]['reuse'][2]
def T06(es,i):return es[i]['promo']!='none'
def T07(es,i):return es[i]['drop'] and bool(es[i]['variants'])
def T08(es,i):return not es[i]['drop'] and bool(es[i]['variants'])
def T09(es,i):return 'discovered' in es[i]['modes']
def T10(es,i):return 'double' in es[i]['modes']
def T11(es,i):
    if not es[i]['kingdir'] or i+1==len(es):return False
    e,f=es[i:i+2]
    # Observable consequence of the lure: close the return square, or
    # force a king capture into a different checker's tactical continuation.
    closed=e['king'] in f['blocked']
    capture=e['taken'] and T13(es,i+1) and e['defense']=='king_take'
    return (closed or capture) and (T09(es,i+1) or T06(es,i+1) or T01(es,i+1)
            or T07(es,i+1) or f['defense']=='mate' or T10(es,i+1))
def T12(es,i):return es[i]['reuse'] is not None
def T13(es,i):return i>0 and es[i]['focus']!=es[i-1]['focus']
def T14(es,i):
    if not i:return False
    e,p=es[i],es[i-1]
    return (T05(es,i) or (T12(es,i) and (T01(es,i) or T07(es,i))) or
            (p['taken'] and (e['dst']==p['dst'] or T11(es,i-1)) and not p['exchange'])
            or (T09(es,i) and any(x[0]==p['who'] for x in e['checkers'])))
def T15(es,i):return bool(es[i]['blocked'])
def T16(es,i):
    e=es[i]
    return i==len(es)-1 and e['natural']>=e['threshold'] and e['lure_failure'] not in ('none','unknown')
TACTICS=(T01,T02,T03,T04,T05,T06,T07,T08,T09,T10,T11,T12,T13,T14,T15,T16)


def cycle(es,start,end,period):
    # Measure change of role across corresponding phases, not board displacement.
    transitions=[]
    for i in range(start+period,end,period):
        prev,cur=es[i-period:i],es[i:i+period]
        flights=any(a['after']!=b['after'] for a,b in zip(prev,cur))
        structure=any(a['shape']!=b['shape'] for a,b in zip(prev,cur))
        hands=prev[-1]['inventory']!=cur[-1]['inventory']
        mechanism=any((a['modes'],a['fixed'])!=(b['modes'],b['fixed']) for a,b in zip(prev,cur))
        fresh=bool(set().union(*(t['tags'] for t in cur))-set().union(*(t['tags'] for t in prev)))
        payoff=any(start<=j<i+period-1 for f in es[max(end,len(es)-3):]
                   for _,j in f['delayed'])
        if end==len(es):
            payoff=any(start<=j<len(es)-2 for _,j in es[-1]['delayed'])
        signals=[flights,structure,hands,mechanism,fresh,payoff]
        # Structure alone earns no relief. Require independent functional evidence.
        functional=sum((flights,hands,mechanism,fresh,payoff))
        credit=0 if functional<2 else min(.75,.12*functional+.14*payoff+.08*structure)
        transitions.append([*map(int,signals),round(credit,3)])
    return transitions


def analyze(es,cfg):
    n=len(es)
    tags={t.__name__:[] for t in TACTICS}
    for i,e in enumerate(es):
        e['exchange']=exchange(es,i)
        e['threshold']=cfg['natural']
    for i,e in enumerate(es):
        e['tags']=set()
        for detector in TACTICS:
            if detector(es,i):
                tags[detector.__name__].append(i)
                e['tags'].add(detector.__name__)
    run=spans([e['focus'] for e in es])
    lengths=[l for _,l in run]
    patterns=[e['pattern'] for e in es]
    unique={}
    ids=[unique.setdefault(p,len(unique)) for p in patterns]
    exact,_=compress(patterns,1)
    L,segments=compress(patterns,cfg['similarity'])
    mono=[0.]*n
    cycles=[]
    credit=0
    for a,b,p in segments:
        progress=cycle(es,a,b,p)
        relief=mean(t[-1] for t in progress)
        credit+=(b-a-p)*relief
        cycles.append([a,b,p,progress])
        for i in range(a,b):mono[i]=1-relief
    same_support=[False]+[chain(e,f) for e,f in zip(es,es[1:])]
    # A single shared ray between two unrelated checks is weak evidence.
    for a,size in spans(same_support):
        if size==1 and es[a-1]['focus']!=es[a]['focus']:same_support[a]=False
    directions=[e['kingdir'] for e in es if e['kingdir']]
    straight=spans([e['kingdir'] for e in es])
    forced=spans([e['nchecks']==1 for e in es])
    for runs,minimum,strength in ((spans(same_support),2,1.),(forced,3,.55),(straight,3,.65),(run,4,.65)):
        for start,length in runs:
            if length>=minimum:
                for j in range(start,start+length):
                    if not mono[j]:mono[j]=strength
    mono_runs=spans([v>=.5 for v in mono])
    longest=lambda rs:max([v for _,v in rs],default=0)
    units=grams(ids)
    h,hn=entropy(ids)
    switches=[i for i in range(1,n) if any(es[i][x]!=es[i-1][x] for x in ('capture','interpose','defense','focus'))]
    # X01 dependency graph: a piece placed earlier finally changes its function.
    graph=[]
    for i,e in enumerate(es):
        for piece,j in e['delayed']:
            if not any(piece in {s[0] for s in q['support']+q['guards']} for q in es[j+1:i]):
                graph.append([j,i,piece])
        if e['reuse']:graph.append([e['reuse'][0],i,e['reuse'][1]])
    # X02 voluntary release, then closure by a different attacker.
    releases=[i for i,e in enumerate(es) if len(e['opened'])>len(e['blocked']) and
              any(len(f['after'])<len(e['after']) and f['focus']!=e['focus'] for f in es[i+1:i+4])]
    # X03 finish breaks a previously repeated rhythm.
    breaks=[b for a,b,p in segments if 0<n-b<=3 and
            not same(patterns[b],patterns[b-p],cfg['similarity']) and
            es[b]['tags']-{'T01','T13','T15'}]
    m={
      'M01':dict(max=max(lengths),average=mean(lengths),share=sum(l for l in lengths if l>1)/n,
                 excess=sum(l-1 for l in lengths)/n,runs=run),
      'M02':dict(symbols=ids,patterns=list(unique),exact=1-exact/n,near=1-L/n),
      'M03':cycles,'M04':dict(N=n,L=L,ratio=L/n,repeat=1-L/n,adjusted=(n-L-credit)/n),
      'M05':dict(indices=[i for i,v in enumerate(same_support) if v],max=longest(spans(same_support))),
      'M06':dict(histogram=sorted(Counter(directions).items()),turns=sum(a!=b for a,b in zip(directions,directions[1:])),
                 max=longest(straight),moves=len(directions)),
      'M07':dict(runs=forced,max=longest(forced),share=sum(l for _,l in forced)/n),
      'M08':[i for i,e in enumerate(es) if e['exchange']],
      'M09':dict(max=longest(mono_runs),share=sum(l for _,l in mono_runs)/n,runs=mono_runs),
      'D01':dict(Counter(t for e in es for _,t,_ in e['checkers'])),
      'D02':len({s[0] for e in es for s in e['checkers']+e['support']+e['guards']}),
      'D03':dict(Counter(t for e in es for t in e['modes'])),
      'D04':dict(bits=h,normalized=hn),'D05':units,
      'D06':dict(types=sum(bool(v) for v in tags.values()),density=sum(len(v) for v in tags.values())/n),
      'C01':[e['nchecks'] for e in es], 'C02':[e['depth'] for e in es],
      'C03':[[e['lure'],e['natural'],e['natural_count']] for e in es],
      'C04':[[e['replies'],e['strong'],e['longest'],e['defense_status']] for e in es],
      'C05':switches,'C06':[i for i,e in enumerate(es) if e['natural']>=cfg['natural'] and
                e['tags']&{'T01','T06','T07','T08','T09'} and not e['exchange']],
      'X01':graph,'X02':releases,'X03':breaks}
    return m,tags
