"""Turn the observer output into attack-defense pairs. Only recorded data is read."""
import re
from collections import Counter, defaultdict, deque
from common import lure_order

SLIDERS={'B','R','L','+B','+R'}
MAJOR={'B','R','+B','+R'}


def sq(x):
    return (ord(x[1])-97)*9+9-int(x[0])


def rel(t,k):
    return t%9-k%9,t//9-k//9


def sign(x):
    return (x>0)-(x<0)


def direction(t,k):
    return tuple(map(sign,rel(t,k)))


def distance(t,k):
    return max(map(abs,rel(t,k)))


def board(sfen):
    b={}
    i=0
    for token in re.findall(r'\+?[a-zA-Z]|[1-9]',sfen.split()[0]):
        if token.isdigit():
            i+=int(token)
        else:
            b[i]=(i+1,token)
            i+=1
    assert i==81
    return b


def pattern(e):
    # Joint reflection: never mirror the components independently.
    def orient(dx):
        def xy(a):
            return (a[0]*dx,a[1]) if a is not None else None
        return (e['type'],e['was'],xy(e['from']),xy(e['to']),xy(e['dir']),e['distance'],
                tuple(e['modes']),tuple(sorted((p,xy(d)) for p,d in e['support_dirs'])),
                e['defense'],xy(e['kingdir']),e['capture'],e['drop'],e['promote'])
    return min(orient(1),orient(-1))


def routes(squares,k):
    return tuple(sorted(rel(t,k) for t in squares))


def failure(row, i, alt, deep):
    if alt=='-':
        return 'none'
    if deep:
        for result in deep[:2]:
            if result and result[0]==alt and result[1]:
                return result[1][0][2]
    if row['full']:
        return 'dfpn_unique'
    if alt in row['hints'][i]:
        return 'tree'
    return 'verified_unique'  # source verification applies to the designated length


def events(row, deep, cfg):
    pv=row['pv']
    cells=board(row['s'])
    pocket=defaultdict(deque)
    for num,p in re.findall(r'(\d*)([A-Z])',row['s'].split()[2]):
        pocket[p].extend([None]*int(num or 1))
    blocks=set()
    out=[]
    last_move={}
    for i,(king,prior,after,count,checks,attackers,guards) in enumerate(row['obs']):
        m=pv[2*i]
        r=pv[2*i+1] if 2*i+1<len(pv) else None
        info=deep[i] if deep else None
        dst=sq(m[2:4])
        drop=m[1]=='*'
        src=None if drop else sq(m[:2])
        ambiguous=False
        reuse=None
        if drop:
            who,was=82+2*i,m[0]
            ambiguous=len(pocket[was])>1
            reuse=pocket[was].popleft()
        else:
            who,was=cells.pop(src)
        cap=cells.get(dst)
        if cap:
            pocket[cap[1][-1].upper()].append((i,cap[0],cap[0] in blocks))
        cells[dst]=who,('+' if m.endswith('+') else '')+was
        if not attackers:
            raise ValueError('missing checker: '+row['id'])
        checkers=[(cells[t][0],cells[t][1],t) for t,_ in attackers]
        main=next((a for a in checkers if a[2]==dst),checkers[0])
        focus,kind,where=main
        modes=set()
        for _,p,t in checkers:
            modes.add('contact' if distance(t,king)==1 else 'knight' if p=='N' else 'ray')
            if t!=dst:
                modes.add('discovered')
        if drop:modes.add('drop')
        if len(checkers)>=2:modes.add('double')
        support={s for _,ss in attackers for s in ss}
        cover={s for t,ss in guards for s in ss}
        linked=support|cover
        fixed={(cells[s][0],s) for s in linked if cells[s][1] in SLIDERS and
               cells[s][0] not in {who,*[a[0] for a in checkers]} and
               (any(s in ss and distance(t,s)>1 for t,ss in guards+attackers))}
        alt=lure_order(row['obs'][i],m,cfg['choice'])
        # Bounded human-choice prior, independent of the number of legal checks.
        total=sum(cfg['choice'])
        lure=alt[0][1] if alt else '-'
        natural=alt[0][0]/max(1,total) if alt else 0
        trace=next((v for v in info[:2] if v and v[0]==lure),None) if info else None
        check_set={c[0] for c in checks}
        variants=sorted(c for c in check_set if c[:2]==m[:2] and c[2:4]!=m[2:4])
        can_promote=(not drop and was in ('P','L','N','S','B','R') and min(src,dst)<27
                     and not m.endswith('+'))
        promo=(failure(row,i,m+'+',info) if m+'+' in check_set else 'noncheck') if can_promote else 'none'
        move_to=sq(r[2:4]) if r else None
        move_from=sq(r[:2]) if r and r[1]!='*' else None
        took=bool(r and cells.get(move_to))
        isking=move_from==king
        interpose=bool(r and not isking and not took and any(
            pc in SLIDERS and direction(t,king)==direction(move_to,king)
            and distance(t,king)==distance(t,move_to)+distance(move_to,king)
            and 0<distance(move_to,king)<distance(t,king)
            and (rel(t,king)[0]*rel(move_to,king)[1]==rel(t,king)[1]*rel(move_to,king)[0])
            for _,pc,t in checkers))
        defense=('mate' if not r else 'king_take' if isking and took else 'king' if isking
                 else 'capture' if took else 'block_drop' if interpose and r[1]=='*'
                 else 'block_move' if interpose else 'other')
        # The given PV already proves one longest reply. Extra replies need exact distances.
        others=info[2] if info else []
        res=len(pv)-2*i-2
        known=[d for _,status,d in others if status=='mate' and 1<=d<=res]
        ties=int(bool(r))+sum(d==res for d in known)
        strong=int(bool(r))+sum(d>=max(1,res-2) for d in known)
        gaps=max(0,count-bool(r)-len(known))
        state=('none' if not r else 'exact' if not gaps else 'uncomputed' if not info
               else 'budget' if any(x[1]=='budget' for x in others) else 'unknown')
        if row.get('ties')==0 and r:ties=1
        origin=src if src is not None else dst
        structure=tuple(sorted((p,rel(t,king)) for t,(_,p) in cells.items()
                               if distance(t,king)<=2 and t not in (dst,king)))
        delayed=[(cells[t][0],last_move[cells[t][0]]) for t in support|cover
                 if cells[t][0] in last_move and i-last_move[cells[t][0]]>=2 and cells[t][0]!=who]
        e=dict(i=i,m=m,r=r,king=king,was=was,who=who,dst=dst,focus=focus,type=kind,where=where,
               checkers=checkers,guards=[(cells[t][0],cells[t][1],t) for t in sorted(cover)],
               support=[(cells[t][0],cells[t][1],t) for t in sorted(support)],
               support_dirs=[(cells[t][1],direction(t,where)) for t in support],
               fixed=fixed,modes=sorted(modes),capture=bool(cap),promote=m.endswith('+'),drop=drop,
               direction=direction(where,king),distance=distance(dst,origin),dir=direction(dst,origin),
               defense=defense,kingdir=direction(move_to,king) if isking else None,
               before=routes(prior,king),after=routes(after,king),blocked=set(prior)-set(after),
               opened=set(after)-set(prior),taken=move_to==dst,interpose=interpose,
               nchecks=len(checks),variants=variants,promo=promo,
               limitation=Counter(failure(row,i,c,info) for c in variants),
               natural=natural,lure=lure,natural_count=sum(w>=cfg['natural']*total for w,_ in alt),
               lure_failure=failure(row,i,lure,info),
               depth=len(trace[1]) if trace and trace[1] else None,
               refutation=trace,probe=trace[2] if trace else 'none' if not alt else 'uncomputed',
               replies=count,longest=ties if not gaps or row.get('ties')==0 else None,
               strong=strong if not gaps else None,defense_status=state,extra=others,
               inventory=tuple(sorted((k,len(v)) for k,v in pocket.items() if v)),
               reuse=reuse,ambiguous=ambiguous,shape=structure,delayed=sorted(delayed))
        e['from']=rel(src,king) if src is not None else None
        e['to']=rel(dst,king)
        e['pattern']=pattern(e)
        out.append(e)
        last_move[who]=i
        if r:
            token=(83+2*i,r[0].lower()) if move_from is None else cells.pop(move_from)
            cells[move_to]=(token[0],('+' if r.endswith('+') else '')+token[1])
            if interpose:blocks.add(token[0])
            e['defender']=cells[move_to]
        else:e['defender']=None
    return out
