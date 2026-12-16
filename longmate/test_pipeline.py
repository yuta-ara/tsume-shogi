"""Regression checks. No production writes. Invoke 'evidence' on a release candidate."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from identity import identity
from run import main
from store import CONFIG, DATA, ROOT, Store, catalog, digest, encode


def evidence():
    old = {r['id']: r for r in catalog()}
    db = Store()
    assert db.meta['import']['verified'] <= len(db.table('verified'))
    assert len(old) <= len(db.table('verified'))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # A new threshold and weight affect only scores in an isolated copy.
        state = root/'state'
        shutil.copytree(ROOT, state)
        cfg = json.loads((CONFIG/'score.json').read_bytes())
        cfg['weights']['king_steps'] += 1
        custom = root/'new.json'
        custom.write_bytes(encode(cfg))
        # With cached metrics this command must work without node, shogi, or any solver.
        with patch('subprocess.Popen', side_effect=AssertionError('unexpected process')):
            main(['score', '--state', str(state), '--score-config', str(custom)])
            new = Store(state)
            assert all(new.meta['shards'][name] == shards
                       for name, shards in db.meta['shards'].items() if name != 'scores')
            for k, row in old.items():
                assert new.table('scores')[k]['total'] == row['interest_score']+row['features']['king_steps']
            before = (state/'index.json').read_bytes()
            limit = root/'limited.json'
            limit.write_bytes(encode({'default_limit': 1, 'limits': {'15': 2}}))
            main(['publish', '--state', str(state), '--output', str(root/'sample'),
                  '--publish-config', str(limit)])
            rows = list(catalog(root/'sample'))
            for n in {r['plies'] for r in old.values()}:
                selected = [r for r in rows if r['plies'] == n]
                all_scores = [new.table('scores')[k]['total'] for k, v in
                              new.table('verified').items() if v['plies'] == n]
                assert [r['interest_score'] for r in selected] == sorted(all_scores, reverse=True)[:2 if n==15 else 1]
            assert before == (state/'index.json').read_bytes()
            main(['publish', '--output', str(root/'same')])
        rebuilt = {r['id']: r for r in catalog(root/'same')}
        assert all(rebuilt.get(k)==r for k, r in old.items())
        assert len(rebuilt)==len(db.table('verified'))==len(db.table('scores'))
        assert set(db.table('scores'))==set(db.table('verified'))
        for k, r in db.table('verdict').items():
            assert (r['status']=='passed') == (k in rebuilt)
        assert not db.table('candidate') and not db.table('material')
        assert all('sfen' not in r and 'pv' not in r for r in db.table('retry').values())
        print('PASS unchanged published rows',len(old),'new proofs',len(rebuilt)-len(old),
              'verified and scored',len(rebuilt))


def integration(upstream):
    from extract import positions
    s='9/4P3+S/4G+S1k1/7N1/4L2P1/6+N2/9/9/7L1 b G2r2b2g2s2n2l16p 1'
    result = subprocess.check_output(['./check'],input=f'19 500000 2000 {s}\n',text=True)
    assert result.startswith('alternate_attack'),result
    trace = subprocess.check_output(['./material'],input=f'19 500000 2000 8 2 {s}\n',text=True)
    lines = []
    for line in trace.strip().split('|')[1:]:
        parent, ply, *moves = line.split()
        lines.append([int(parent),int(ply),moves])
    candidates = list(positions({'sfen':s,'lines':lines},15))
    assert any(line==0 and ply==2 for _,_,line,ply,_ in candidates)
    assert any(line>0 and lines[line][0]>0 for _,_,line,_,_ in candidates)
    print('PASS alternative attack retained for recursive extraction',len(candidates))
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp)/'state'
        out = Path(tmp)/'game'
        args = ['--state', str(state), '--output', str(out), '--upstream',upstream,
                '--batch','smoke', '--limit','12']
        main(['migrate', *args])
        # Interrupt after one real checkpoint. The next invocation must pick up the same cursor.
        save = Store.save
        def interrupt(db):
            save(db)
            raise InterruptedError
        with patch.object(Store, 'save', interrupt):
            try:
                main(['generate', *args, '--limit', '33'])
            except InterruptedError:
                pass
        assert Store(state).meta['requests']['smoke']['done']==32
        resume = args[:-1]+['33']
        main(['generate', *resume])
        assert Store(state).meta['requests']['smoke']['done']==33
        main(['extract', *resume])
        count = len(Store(state).table('candidate'))
        main(['extract', *resume, '--reextract'])
        assert count==len(Store(state).table('candidate'))>0
        main(['verify', *resume, '--max-checks','2','--keep-work'])
        assert len(Store(state).table('verdict'))==Store(state).meta['import']['retry']+2
        main(['all', *resume])
        assert len(list(catalog(out)))>Store(state).meta['import']['verified']
        before = digest((state/'index.json').read_bytes()+(out/'manifest.json').read_bytes())
        main(['all', *resume])
        assert before == digest((state/'index.json').read_bytes()+(out/'manifest.json').read_bytes())
        from verify import retry_inputs
        from argparse import Namespace
        db = Store(state)
        for k, r in retry_inputs(db, Namespace(upstream=upstream)):
            assert k==identity(r['sfen'])
        print('PASS interrupted resume, incremental verify, retry identity and idempotent all')


if __name__ == '__main__':
    if sys.argv[1]=='evidence':
        evidence()
    else:
        integration(sys.argv[1])
