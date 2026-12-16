"""Read-only pilot. Source boards and generated diagrams stay on the runner.
Mine short exact mates from long reference lines; only report aggregate results.
"""
import argparse
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import random
import re
import sys
import time
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'longmate'))
from identity import identity, SHIDARE
from native import requests, budget
import shogi
import shogi.KIF
sys.path.insert(0, str(ROOT/'interest'))
from extract import ask
from rating import features, rate
from rank import calibrated
from selection import allowed

BASE = 'https://www.ne.jp/asahi/tetsu/toybox/kenkyu/'
TOTALS = {1:18,2:4,3:4,4:4,5:4,6:2,7:2}
UNPROMOTE = {prom:base for base,prom in enumerate(shogi.PIECE_PROMOTED) if prom}

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            self.urls.extend(v for k,v in attrs if k=='href' and v)

def get(url):
    time.sleep(.3)
    with urlopen(Request(url,headers={'User-Agent':'TsumeResearch/1.0 (bounded puzzle-format test)'}),timeout=10) as f:
        raw=f.read(2_000_001)
    if len(raw)>2_000_000: raise ValueError('file too large')
    for enc in ('utf-8-sig','cp932','euc_jp'):
        try: return raw.decode(enc)
        except UnicodeError: pass
    raise ValueError('unknown encoding')

def links(url):
    p=Links();p.feed(get(url))
    return list(dict.fromkeys(urljoin(url,x).split('#')[0] for x in p.urls
        if urljoin(url,x).startswith(BASE)))

def discover(stats):
    direct=[]; details=[]
    for i in range(1,12):
        try:
            for url in links(BASE+f'cholist{i}.htm'):
                if url.lower().endswith(('.kif','.kifu')):direct.append(url)
                elif re.search(r'/cho\d+[a-z]*\.htm$',url,re.I):details.append(url)
        except Exception: stats['index_fetch_error']+=1
    direct=list(dict.fromkeys(direct))
    # Include original/corrected versions found on detail pages; never require perfection.
    for url in list(dict.fromkeys(details))[:8]:
        try: direct.extend(x for x in links(url) if x.lower().endswith(('.kif','.kifu')))
        except Exception: stats['detail_fetch_error']+=1
    direct=list(dict.fromkeys(direct))
    stats['kif_links']=len(direct)
    # Spread requests across the length groups, not just the longest two.
    rng=random.Random(1729)
    rng.shuffle(direct)
    return direct

def modern(limit, stats, urls=None):
    direct=discover(stats) if urls is None else urls
    for url in direct[:limit]:
        try:
            text=get(url)
            text=re.split(r'(?m)^変化[：:]',text)[0]
            text=text.replace('攻方の持駒','先手の持駒').replace('玉方の持駒','後手の持駒')
            text=re.sub(r'(?m)^(?:後手|上手)の持駒[：:].*$', '後手の持駒：なし', text)
            text=re.sub(r'(?m)^手合割[：:].*$', '', text)
            r=shogi.KIF.Parser.parse_str(text)[0]
            if len(r['moves'])<300: raise ValueError('not a long reference line')
            b=shogi.Board(r['sfen']); b.turn=shogi.BLACK
            # Ordinary tsume convention: all remaining non-king pieces belong to defender.
            used=Counter(UNPROMOTE.get(t,t) for t in b.pieces if t)
            used.update(b.pieces_in_hand[shogi.BLACK])
            for t in TOTALS:
                count=TOTALS[t]-used[t]
                if count<0: raise ValueError('invalid inventory')
                old=b.pieces_in_hand[shogi.WHITE][t]
                for _ in range(old): b.remove_piece_from_hand(t,shogi.WHITE)
                if count:b.add_piece_into_hand(t,shogi.WHITE,count)
            yield ('modern',b.sfen(),r['moves'])
            stats['modern_loaded']+=1
        except Exception:
            stats['kif_parse_or_fetch_error']+=1

def historical(path,limit,stats):
    rows=[]
    for f in path.glob('collections/edo/*/problems/*.json'):
        r=json.loads(f.read_bytes()); pv=r.get('solution_usi')
        if isinstance(pv,list) and len(pv)>=61:
            rows.append((len(pv),r['sfen'],pv))
    stats['historical_long_available']=len(rows)
    for _,s,pv in sorted(rows,reverse=True)[:limit]:
        yield ('historical',s,pv)
        stats['historical_loaded']+=1

def sfen(b):
    return b.sfen().rsplit(' ',1)[0]+' 1'

def replay(s,pv):
    b=shogi.Board(s)
    positions=[]
    for i,u in enumerate(pv):
        m=shogi.Move.from_usi(u)
        if not b.is_legal(m):raise ValueError('illegal reference line')
        if i%2==0:
            if b.turn!=shogi.BLACK:raise ValueError('wrong side')
            positions.append((i,sfen(b)))
        b.push(m)
        if i%2==0 and not b.is_check():raise ValueError('not a checking move')
    return positions

def branches(s,pv,i):
    b=shogi.Board(s)
    # All legal checks are considered, including the intended check.
    for attack in list(b.legal_moves):
        b.push(attack)
        if b.is_check():
            for reply in list(b.legal_moves):
                if attack.usi()==pv[i] and i+1<len(pv) and reply.usi()==pv[i+1]:continue
                b.push(reply)
                yield sfen(b)
                b.pop()
        b.pop()

def main(a):
    stats=Counter(); rng=random.Random(42)
    roots={}; direct={}; by_kind=Counter()
    source_rows=list(modern(a.modern,stats))+list(historical(a.historical,a.historical_limit,stats))
    for kind,s,pv in source_rows:
        try: positions=replay(s,pv)
        except Exception:
            stats['replay_reject']+=1;continue
        stats['reference_plies']+=len(pv);by_kind[kind]+=1
        stats['attack_nodes']+=len(positions)
        for i,p in positions:
            n=len(pv)-i
            if 11<=n<=61: direct[identity(p)]=(p,n)
        # Stratified sample throughout the whole reference, not just its final 61 plies.
        stride=max(1,len(positions)//12)
        for i,p in positions[::stride]:
            roots.setdefault(identity(p),p)
            try:
                for q in branches(p,pv,i):
                    roots.setdefault(identity(q),q)
                    stats['branch_edges']+=1
            except Exception: stats['branch_enumeration_error']+=1
    stats['unique_roots']=len(roots);stats['direct_candidates']=len(direct)
    if not source_rows or not (roots or direct): raise RuntimeError('no replayable sources')
    # Exclude exact/mirror duplicates of existing verified positions.
    from store import Store
    from verify import external_ids
    known=set(Store().table('verified')) | set(external_ids()) | {identity(s) for _,s,_ in source_rows}
    keys=[k for k in roots if k not in known]
    rng.shuffle(keys);keys=keys[:a.probes]
    candidates={k:v for k,v in direct.items() if k not in known}
    def chunks(keys, make):
        for i in range(0,len(keys),32):yield [make(k) for k in keys[i:i+32]]
    query=lambda k: f'61 75000 700 8 2 {roots[k]}'
    for j,results in enumerate(requests('material',chunks(keys,query),a.jobs)):
        for k,result in zip(keys[j*32:(j+1)*32],results,strict=True):
            header,*lines=result.split('|');status=header.split()[0]
            stats['probe_'+status]+=1
            full=[]
            for line in lines:
                parent,offset,*tail=line.split()
                parent,offset=int(parent),int(offset)
                moves=(full[parent][:offset] if parent>=0 else [])+tail
                full.append(moves)
                b=shogi.Board(roots[k])
                for i,u in enumerate(moves):
                    n=len(moves)-i
                    if i%2==0 and 11<=n<=61:
                        p=sfen(b);key=identity(p)
                        if key not in known:candidates.setdefault(key,(p,n))
                    b.push_usi(u)
    stats['unique_candidates']=len(candidates)
    # Mix candidates across lengths, but do not relax mathematical constraints.
    keys=list(candidates);rng.shuffle(keys);keys=keys[:a.verify]
    cfg=json.loads((ROOT/'interest/settings.json').read_bytes())
    refs=json.loads((ROOT/'.interest/ranking.json').read_bytes())['refs']
    def check(k):
        p,n=candidates[k];cap,ms=budget(n)
        return f'{n} {cap} {ms} {p}'
    qualified=Counter()
    for j,results in enumerate(requests('check',chunks(keys,check),a.jobs)):
        for k,result in zip(keys[j*32:(j+1)*32],results,strict=True):
            status,nodes,cuts,ties,us,*pv=result.split()
            stats['verify_'+status]+=1
            if status!='accepted':continue
            p,n=candidates[k]
            if not allowed(p):
                stats['initial_filter_reject']+=1;continue
            row=dict(id=k,s=p,pv=pv,mirror=False,full=True,hints=[{} for _ in pv[::2]],
                     nodes=int(nodes),ties=int(ties))
            row['obs']=ask(row,False)
            deep=ask(row,True)
            f=features(row,deep,cfg); r=rate(f,cfg,'lab')
            if str(n) not in refs:
                stats['missing_calibration']+=1;continue
            score=calibrated(r['raw'],*refs[str(n)],cfg['calibration'])
            stats['scored']+=1
            if score>=75:qualified[n]+=1
    report=dict(stats=dict(stats),source_types=dict(by_kind),qualified_by_length=dict(qualified),
                qualified_75=sum(qualified.values()),target=10000,
                scope='pilot; fixed production calibration; no diagrams or moves published')
    print(json.dumps(report,indent=2),flush=True)
    Path(a.report).write_text(json.dumps(report,indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--historical',type=Path,required=True)
    p.add_argument('--modern',type=int,default=18)
    p.add_argument('--historical-limit',type=int,default=24)
    p.add_argument('--probes',type=int,default=512)
    p.add_argument('--verify',type=int,default=512)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--report',required=True)
    main(p.parse_args())
