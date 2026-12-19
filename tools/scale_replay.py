"""Recompute an exported study in an isolated temp directory. Never calls the API."""

import argparse
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from research.scale_report import build
from tools.scale_run import dump, lines


def replay(source):
    records = list(lines(source / 'bank.jsonl'))
    bank = {c['id']: c for c in records}
    if len(bank) != len(records):
        raise ValueError('duplicate scene IDs')
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / 'calls.jsonl').write_bytes((source / 'requests.jsonl').read_bytes())
        grouped = {}
        for row in lines(source / 'pools.jsonl'):
            stage = row.pop('stage')
            if not re.fullmatch('[ABD][123]', stage):
                raise ValueError('unexpected stage')
            grouped.setdefault(stage, []).append(dump(row))
        for name, rows in grouped.items():
            (root / (name + '.jsonl')).write_text('\n'.join(rows) + '\n', encoding='utf8')
        build(root, bank)
        if json.loads((source / 'summary.json').read_text(encoding='utf8')) != json.loads(
            (root / 'results/summary.json').read_text(encoding='utf8')
        ):
            raise ValueError('summary changed')
        if list(lines(source / 'rounds.jsonl')) != list(lines(root / 'results/rounds.jsonl')):
            raise ValueError('rounds changed')
        print('Offline replay matched all rounds and summary.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    replay(parser.parse_args().source)
