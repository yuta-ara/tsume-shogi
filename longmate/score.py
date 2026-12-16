"""Stage 4. Only verified evidence and feature counts are needed for rescoring."""
import json
from pathlib import Path
import subprocess
from store import digest, encode


def points(features, config):
    w = config['weights']
    if set(w) != set(features):
        raise ValueError('feature schema mismatch')
    parts = {name: value*w[name] for name, value in features.items()}
    parts['first'] = w['first'] if features['first'] >= config['first_min'] else 0
    parts['exchanges'] = max(0, config['exchange_max'] + parts['exchanges'])
    parts['alternatives'] = min(config['alternatives_max'], parts['alternatives'])
    return parts


def score(db, a):
    cfg = json.loads(a.score_config.read_bytes())
    version = str(cfg['version'])+'-'+digest(encode(cfg))[:16]
    verified, metrics, scores = db.table('verified'), db.table('metrics'), db.table('scores')
    todo = [k for k in sorted(verified) if a.rescore or a.refresh_metrics
            or scores.get(k, {}).get('version') != version]
    for start in range(0, len(todo), 512):
        group = todo[start:start+512]
        missing = [k for k in group if k not in metrics or a.refresh_metrics]
        if missing:
            output = subprocess.check_output(['node', str(Path(__file__).with_name('features.cjs'))],
                                             input=encode([verified[k] for k in missing]))
            for k, values in zip(missing, json.loads(output), strict=True):
                db.put('metrics', k, values)
        for k in group:
            parts = points(metrics[k], cfg)
            db.put('scores', k, dict(version=version, points=parts, total=sum(parts.values())))
        db.save()
    db.meta['scoring'] = dict(version=version, config=cfg)
    db.save()
    return dict(version=version, scored=len(todo), total=len(scores))
