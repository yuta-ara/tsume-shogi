"""Score from cached observations. No legal-move engine or DFPN dependency."""
import math
from statistics import mean
from collections import Counter
from trace import events
from measures import analyze,clamp,entropy


def norm(x, scale, cfg):
    z=max(0.,x)/scale
    mode=cfg['normalize']['mode']
    if mode=='linear':return clamp(z)
    if mode=='saturating':return z/(.5+z)
    if mode=='sqrt':return math.sqrt(clamp(z))
    raise ValueError(mode)


def combine(parts):
    available=[(w,v) for w,v in parts if v is not None]
    if not available:return None
    return sum(w*v for w,v in available)/sum(w for w,v in available)


def axes(es,m,tags,cfg):
    n=len(es)
    c=cfg['normalize']
    counts={}
    for (tag,indices),weight in zip(tags.items(),cfg['techniques'],strict=True):
        credit=0
        for i in indices:
            e=es[i]
            factor=1.
            if e['exchange'] and tag in ('T01','T02','T03','T11','T14'):
                factor=cfg['exchange_factor']
            if tag in ('T05','T12') and e['ambiguous']:factor*=.5
            if tag=='T06' and e['promo'] in ('tree','escape','outside','dfpn_unique','verified_unique'):factor+=cfg['limited_bonus']
            credit+=factor
        counts[tag]=weight*min(cfg['cap'],credit)
    T=norm(sum(counts.values()),c['tactics']*math.sqrt(n),cfg)
    modes=[tuple(e['modes']) for e in es]
    unigrams=m['D04']['normalized']
    kinds=norm(len(m['D01'])-1,min(c['kinds'],max(1,n-1)),cfg)
    varied=entropy(modes)[1]
    grams=[g['repeat'] for k,g in m['D05'].items() if int(k)<n]
    D=.27*kinds+.25*varied+.24*unigrams+.14*clamp((m['D02']-1)/n)+.10*clamp(m['D06']['types']/8)
    D*=1-c['ngram']*(mean(grams) if grams else 0)
    # Missing witness information is omitted, including partial budget failures.
    depths=[norm(e['depth'],min(c['depth'],n-i),cfg) for i,e in enumerate(es)
            if e['depth'] is not None and e['probe'] not in ('budget','unknown','uncomputed')]
    defenses=[clamp((e['strong']+e['longest']-2)/4) for e in es[:-1]
              if e['strong'] is not None and e['longest'] is not None]
    C=combine([(.24,mean(depths) if depths else None),
               (.26,mean(e['natural']*norm(e['natural_count'],c['choices'],cfg) for e in es)),
               (.21,mean(defenses) if defenses else None),
               (.12,len(m['C05'])/max(1,n-1)),(.17,len(m['C06'])/n)])
    last=es[-1]
    F=.3*last['natural']+.23*bool(last['tags']&{'T06','T07','T08','T09','T10'})+ \
      .22*bool(last['blocked'])+.25*bool(n>1 and last['focus']!=es[-2]['focus'])
    # Merge overlapping evidence by its maximum rather than summing all penalties.
    rep=m['M04']['adjusted']
    fixed=len(m['M05']['indices'])/n
    runner=m['M01']['excess']*min(1,(m['M01']['max']-1)/c['same'])
    straight=clamp((m['M06']['max']-1)/c['direction'])*m['M06']['max']/n
    # Discard duplicate evidence in M09 by using it only as a floor.
    relief=m['M04']['repeat']-rep
    M=max(rep, max(fixed,runner*.83,straight*.64)*(1-relief),
          len(m['M08'])/n,m['M09']['share']*.42*(1-relief))
    E=max(m['M07']['share'],.7*m['M07']['max']/n)+.28*sum(
        e['nchecks']>1 and e['natural_count']==0 for e in es)/n
    base=dict(T=T,D=D,C=C,F=F,M=M,E=clamp(E))
    x=cfg['innovation']
    delayed=norm(len({tuple(a[:2]) for a in m['X01'] if a[1]-a[0]>=2}),math.sqrt(n),cfg)
    release=norm(len(m['X02']),math.sqrt(n),cfg)
    improved=dict(base)
    improved['T']=T+(1-T)*(x['delay']*delayed+x['release']*release)
    improved['F']=F+(1-F)*x['break']*bool(m['X03'])
    improved['M']=max(0,M-.45*relief*max(delayed,release))
    return base,{k:clamp(v) for k,v in improved.items()},counts


def total(axis,weights):
    values={k:round(x*weights[k],5) for k,x in axis.items()}
    raw=weights['base']+sum(values.values())
    return round(clamp(raw/100)*100,3),values


def features(row,deep,cfg):
    es=events(row,deep,cfg)
    m,tags=analyze(es,cfg)
    # Independent additive benchmark with the former ten metrics, used only for comparison.
    old=(8*(es[0]['nchecks']>=3)+7*sum(e['taken'] and not e['capture'] and not e['exchange'] for e in es)
         +max(0,10-2*sum(e['taken'] and (e['capture'] or e['exchange']) for e in es))
         +4*len(tags['T04'])+9*len(tags['T06'])+3*(len(tags['T07'])+len(tags['T08']))
         +m['M06']['moves']+3*sum((e['taken'] and e['was'] in ('B','R')) or
              (e['nchecks']>=4 and not e['capture'] and not e['promote']) for e in es)
         +min(30,sum(m['C01'])-len(es)))
    keys=('who','focus','checkers','support','guards','defender','defense','promo','limitation',
          'probe','lure_failure','ambiguous','reuse','before','after')
    scoring_keys=('nchecks','exchange','ambiguous','promo','modes','depth','probe','strong','longest',
                  'natural','natural_count','blocked','focus')
    inputs=[{k:(bool(e[k]) if k=='blocked' else e[k]) for k in scoring_keys} for e in es]
    return dict(id=row['id'],plies=len(row['pv']),features=m,counts={k:len(v) for k,v in tags.items()},
                positions={k:[2*i+1+(k=='T04') for i in v] for k,v in tags.items()},
                track=[[e[k] for k in keys] for e in es],inputs=inputs,
                additive=old,mirror=row['mirror'])


def rate(f,cfg,version):
    m=f['features']
    es=[dict(e) for e in f['inputs']]
    tags={t:[(i-1)//2 for i in L] for t,L in f['positions'].items()}
    for e in es:e['tags']=set()
    for t,L in tags.items():
        for i in L:es[i]['tags'].add(t)
    base,advanced,points=axes(es,m,tags,cfg)
    chosen={'six':base,'mechanism':advanced}[cfg['model']]
    score,parts=total(chosen,cfg['axes'])
    six=total(base,cfg['axes'])[0]
    initial=dict(cfg,normalize=dict(cfg['normalize'],tactics=2.35))
    initial_score=total(axes(es,m,tags,initial)[0],cfg['axes'])[0]
    return dict(id=f['id'],plies=f['plies'],version=version,axes={k:round(v,6) for k,v in chosen.items()},
                points=parts,technique_credit=points,raw=round(cfg['axes']['base']+sum(parts.values()),5),
                six=six,initial=initial_score,additive=f['additive'],counts=f['counts'],
                repeat=m['M04']['repeat'],effective=m['M04']['L'],mono=m['M09']['max'],
                variety=m['D06']['types'],exchanges=len(m['M08']),fixed=m['M05']['max'],novelty=[len(m['X01']),len(m['X02']),len(m['X03'])],
                search=Counter(t[9] for t in f['track']),defenses=Counter(v[3] for v in m['C04']))
