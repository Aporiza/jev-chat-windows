"""Replay fixed synthetic candidate pools. Model labels, never participant ratings."""
import json
from itertools import permutations
from pathlib import Path
from core.recommend import rank


def replay(split='dev'):
    if split not in ('dev', 'challenge', 'holdout'):
        raise ValueError('Unknown replay set')
    path = Path(__file__).resolve().parents[1] / 'research' / 'fixtures' / f'dialogue-{split}.psv'
    rows = []
    for line in path.read_text(encoding='utf-8').splitlines():
        message, *choices, label = line.split('|')
        if not (len(set(choices)) == len(choices) == 3 and label in ('1', '2', '3')):
            raise ValueError('Expected a message, three distinct replies and a one-based label')
        answer = choices[int(label)-1]
        row = dict(message=message, reference=answer)
        for name, verify in [('baseline', False), ('current', True)]:
            replies = [rank(message, order, verify=verify)['reply'] for order in permutations(choices)]
            row[name] = dict(first=replies[0], matches=replies.count(answer), abstained=replies.count(''))
        rows.append(row)
    results = {}
    for name in ('baseline', 'current'):
        results[name] = dict(original_order=sum(r[name]['first']==r['reference'] for r in rows),
                             matches=sum(r[name]['matches'] for r in rows),
                             stable_matches=sum(r[name]['matches']==6 for r in rows),
                             abstained=sum(r[name]['abstained'] for r in rows))
    return dict(split=split, label_source='gpt-6.3-astra synthetic preference',
                messages=len(rows), permutations_per_message=6, **results, rows=rows)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split', choices=['dev', 'challenge', 'holdout'], default='dev')
    print(json.dumps(replay(parser.parse_args().split), ensure_ascii=False, indent=2))
