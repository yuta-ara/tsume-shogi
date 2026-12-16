"""Verify a Pages deployment. Only GitHub's auto-created staging for this SHA is removed."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request

repo = os.environ['GITHUB_REPOSITORY']
sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
base = 'https://yuta-ara.github.io/tsume-shogi/'


def api(path):
    return json.loads(subprocess.check_output(['gh', 'api', f'repos/{repo}/{path}']))


def verify(path):
    local = Path(path).read_bytes()
    for i in range(4):
        try:
            with urllib.request.urlopen(base+path+'?v='+sha+str(i), timeout=20) as response:
                if response.read() == local:
                    return True
        except OSError:
            pass
        time.sleep(2)
    raise RuntimeError(path)


for tick in range(60):
    current = [r for r in api(f'actions/runs?head_sha={sha}&per_page=50')['workflow_runs']
               if r['path']=='dynamic/pages/pages-build-deployment' and r['head_sha']==sha]
    if any(r['conclusion']=='success' for r in current):
        break
    if not current and tick == 4 and api('git/refs/heads/main')['object']['sha']==sha:
        subprocess.run(['gh','api','--method','POST',f'repos/{repo}/pages/builds'],check=True)
    time.sleep(6)
else:
    raise RuntimeError('deployment not complete')

manifest = json.loads(Path('data/selected/manifest.json').read_text())
assert manifest['total'] == sum(g['count'] for g in manifest['groups']) > 0
files = ['index.html','review.html','data/selected/review.json','tsume-engine.js','data/selected/manifest.json','data/selected/report.json']
files += ['data/selected/'+b['file'] for g in manifest['groups'] for b in g['batches']]
with ThreadPoolExecutor(4) as pool:
    print('Verified files', sum(pool.map(verify, files)), 'puzzles', manifest['total'], flush=True)
for run in current:
    if run['status'] != 'completed':
        continue
    for a in api(f"actions/runs/{run['id']}/artifacts")['artifacts']:
        if a['name']=='github-pages' and not a['expired']:
            subprocess.run(['gh','api','--method','DELETE',f"repos/{repo}/actions/artifacts/{a['id']}"],check=True)
verify('data/selected/manifest.json')
verify(files[-1])
