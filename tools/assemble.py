"""Validate transport receipts and build a deterministic training set.

Curate handoff: curate shards (wave 2) carry verdict rows bound to
real generator rows by source_id + source_sha256. A generator row
enters the dataset ONLY if a curate verdict APPROVEs that exact
id+hash. Deterministic-fallback generator rows are quarantined
regardless of verdict. Dedupe by normalized text hash.
"""
import collections
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'orchestrator'))
from orchestrate import assign, unique, validate_proposal

generation = int(os.environ['GEN'])
limit = int(os.environ['ROWS'])
roles = ['generate'] * 10 + ['curate'] * 4 + ['eval'] * 3 + ['quantize', 'admin', 'orchestrate']
seen = set()
counts = collections.Counter()
receipts = []
shards = {}
proposal = dict(action='generate_shard', role='generator', generation=generation + 1,
                params=dict(seed=generation + 1, count=limit))
for i, role in enumerate(roles):
    path = Path(f'incoming/shard-{i}.jsonl')
    _h = hashlib.sha256(); lines = []
    with open(path, 'rb') as _f:  # streamed: never whole-file in RAM
        for _line in _f:
            _h.update(_line); lines.append(_line.rstrip(b'\n'))
    raw_sha = _h.hexdigest()
    with open(str(path) + '.provenance.json') as _f:
        receipt = json.load(_f)
    # Curate rows = partition of generator rows (variable); all other
    # roles produce exactly ROWS rows.
    rows_ok = (receipt['rows'] == len(lines)) if role == 'curate' else (len(lines) == limit)
    if (receipt['sha256'] != raw_sha or receipt['role'] != role
            or receipt['rows'] != len(lines) or not rows_ok):
        raise ValueError('shard mismatch')
    receipts.append(receipt)
    counts.update(receipt['counts'])
    shards[i] = [json.loads(line) for line in lines]

approved = {}
verdict_counts = collections.Counter()
for i, role in enumerate(roles):
    if role != 'curate':
        continue
    for row in shards[i]:
        verdict_counts[row['verdict']] += 1
        if row['verdict'] == 'APPROVE':
            approved[row['source_id']] = row['source_sha256']

quarantined = rejected = 0
with open('dataset.jsonl', 'w') as out:
    for i, role in enumerate(roles):
        for row in shards[i]:
            text = row['text'].strip()
            if role == 'orchestrate':
                try:
                    params = json.loads(text, object_pairs_hook=unique)
                    candidate = dict(proposal, params=params)
                    validate_proposal(candidate)
                    if set(params) == {'seed', 'count'} and params['count'] <= limit:
                        proposal = candidate
                        break
                except (ValueError, RecursionError):
                    pass
            if role != 'generate' or not text:
                continue
            if row.get('rung') == 'deterministic-fallback':
                quarantined += 1
                continue
            if approved.get(row['id']) != hashlib.sha256(row['text'].encode()).hexdigest():
                rejected += 1  # no APPROVE verdict for this exact row
                continue
            key = hashlib.sha256(re.sub(r'\s+', ' ', text.lower()).encode()).hexdigest()
            if key not in seen:
                seen.add(key)
                out.write(json.dumps(row, sort_keys=True) + '\n')
if not seen:
    raise ValueError('empty dataset: no generator row passed curation')
Path('dataset.manifest.json').write_text(json.dumps(dict(
    rows=len(seen), shards=20, rung_counts=counts, verdicts=verdict_counts,
    quarantined_fallback=quarantined, rejected_uncurated=rejected,
    per_shard=receipts), sort_keys=True))
Path('next-plan.json').write_text(json.dumps(assign(generation + 1)))
Path('next-proposal.json').write_text(json.dumps(proposal))
