"""Small atomic, content-addressed snapshots. Only dirty partitions are rewritten."""
import gzip
import json
import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

DATA = Path('data/longmate')
ROOT = Path('.longmate/v2')
CONFIG = Path(__file__).parent / 'config'


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'),
                       allow_nan=False) + '\n').encode()


def digest(data):
    return sha256(data).hexdigest()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, prefix='.writing-') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def catalog(root=DATA):
    manifest = json.loads((root/'manifest.json').read_bytes())
    total = 0
    for group in manifest['groups']:
        n = 0
        for b in group['batches']:
            data = (root/b['file']).read_bytes()
            rows = json.loads(data)
            if len(rows) != b['count'] or b.get('bytes', len(data)) != len(data):
                raise ValueError(b['file'])
            for row in rows:
                if row['plies'] != group['plies'] or len(row['pv']) != row['plies']:
                    raise ValueError(row['id'])
                yield row
            n += len(rows)
        if n != group['count']:
            raise ValueError('group count')
        total += n
    if manifest['total'] != total:
        raise ValueError('manifest count')


class Store:
    def __init__(self, root=ROOT):
        self.root = root
        self.index = root/'index.json'
        self.meta = json.loads(self.index.read_bytes()) if self.index.exists() else {
            'schema': 2, 'shards': {}, 'cursor': 0, 'requests': {}}
        if self.meta['schema'] != 2:
            raise ValueError('unknown storage schema')
        self.data = {}
        self.dirty = set()

    def table(self, name):
        if name not in self.data:
            rows = {}
            for bucket, sha in self.meta['shards'].get(name, {}).items():
                raw = gzip.decompress((self.root/name/f'{bucket}-{sha}.jsonl.gz').read_bytes())
                if digest(raw) != sha:
                    raise ValueError(f'bad checksum: {name}/{bucket}')
                for line in raw.splitlines():
                    k, value = json.loads(line)
                    if k[:1] != bucket or k in rows:
                        raise ValueError(f'bad id: {k}')
                    rows[k] = value
            self.data[name] = rows
        return self.data[name]

    def put(self, name, k, value):
        rows = self.table(name)
        if value == rows.get(k):
            return
        if value is None:
            del rows[k]
        else:
            rows[k] = value
        self.dirty.add((name, k[0]))

    def save(self):
        for name, bucket in sorted(self.dirty):
            rows = self.data[name]
            keys = sorted(k for k in rows if k.startswith(bucket))
            shards = self.meta['shards'].setdefault(name, {})
            if not keys:
                shards.pop(bucket, None)
                continue
            raw = b''.join(encode([k, rows[k]]) for k in keys)
            sha = digest(raw)
            path = self.root/name/f'{bucket}-{sha}.jsonl.gz'
            if not path.exists():
                atomic(path, gzip.compress(raw, compresslevel=5, mtime=0))
            shards[bucket] = sha
        self.meta['counts'] = {**self.meta.get('counts', {}),
                               **{k: len(v) for k, v in self.data.items() if v or k in self.meta['shards']}}
        data = encode(self.meta)
        if not self.index.exists() or self.index.read_bytes() != data:
            atomic(self.index, data)
        # The index is committed last. A crash before replacing it leaves the old snapshot usable.
        for name, bucket in self.dirty:
            live = self.meta['shards'][name].get(bucket)
            for path in (self.root/name).glob(f'{bucket}-*.jsonl.gz'):
                if path.name != f'{bucket}-{live}.jsonl.gz':
                    path.unlink()
        self.dirty.clear()
