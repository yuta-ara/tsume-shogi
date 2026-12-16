"""Independent initial-diagram eligibility policy; never change evidence or ratings."""
import gzip
import json
from collections import Counter

MIN_LONG_PLIES = 7
TARGET = 10000
SCORE_EXEMPT_MIN_PLIES = 35
FORBIDDEN = ('+P', '+L', '+N', '+S')

def allowed(sfen):
    board = sfen.split()[0].upper()
    return not any(piece in board for piece in FORBIDDEN)

def eligible_ids(inputs):
    result = set()
    seen = set()
    for _, path, full in inputs:
        raw = path.read_bytes()
        records = (json.loads(line)[1] for line in gzip.decompress(raw).splitlines()) if full else json.loads(raw)
        for row in records:
            k = row['id']
            if k in seen:
                raise ValueError('duplicate source ID: '+k)
            seen.add(k)
            if allowed(row['sfen']):
                result.add(k)
    return result, seen

def select(rows, cfg, eligible, result):
    above = [r for r in rows if r['score'] >= cfg['threshold']]
    accepted = {r['id'] for r in rows if r['id'] in eligible and
                (r['plies'] >= SCORE_EXEMPT_MIN_PLIES or r['score'] >= cfg['threshold'])}
    exempt = sum(r['id'] in accepted and r['plies'] >= SCORE_EXEMPT_MIN_PLIES for r in rows)
    counts = Counter(r['plies'] for r in rows if r['id'] in accepted)
    long_count = sum(v for n,v in counts.items() if n >= MIN_LONG_PLIES)
    result['above_threshold_before_filter'] = len(above)
    result['keep'] = len(accepted)
    for n, row in result['lengths'].items():
        row['above_threshold_before_filter'] = row['keep']
        row['keep'] = counts[int(n)]
    result['selection'] = dict(forbidden_initial_pieces=list(FORBIDDEN), threshold=cfg['threshold'],
        eligible_before_score=len(eligible), excluded_initial_board=len(rows)-len(eligible),
        excluded_initial_board_above_threshold=sum(r['id'] not in eligible for r in above),
        score_exempt_minimum_plies=SCORE_EXEMPT_MIN_PLIES, qualified_score_exempt=exempt,
        qualified_all=len(accepted), minimum_long_plies=MIN_LONG_PLIES,
        qualified_long=long_count, target_long=TARGET, remaining=max(0,TARGET-long_count),
        complete=long_count>=TARGET)
    return accepted

if __name__ == '__main__':
    assert allowed('1+R1+b5/9 b P 1')
    for p in FORBIDDEN:
        for q in (p,p.lower()):
            assert not allowed(q+'8/9 b - 1')
    assert allowed('9/9 b P 1')
    rows=[dict(id='a',score=75,plies=11),dict(id='b',score=90,plies=15),
          dict(id='c',score=74.99,plies=15),dict(id='d',score=80,plies=3),
          dict(id='e',score=0,plies=35),dict(id='f',score=74,plies=33),
          dict(id='g',score=0,plies=37)]
    report={'lengths':{3:{'keep':1},11:{'keep':1},15:{'keep':1},33:{'keep':0},35:{'keep':0},37:{'keep':0}}}
    assert select(rows,{'threshold':75},{'a','c','d','e','f'},report)=={'a','d','e'}
    assert report['selection']['qualified_long']==2
    assert report['keep']==3 and report['selection']['remaining']==9998
    assert report['selection']['qualified_score_exempt']==1
    print('PASS initial diagram filter, both colors, allowed dragon/horse, inclusive 75, 35+ score exemption, and 7+ target')
