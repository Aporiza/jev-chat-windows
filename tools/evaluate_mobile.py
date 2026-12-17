"""Aggregate one Android Research.export() JSONL: python3 -m tools.evaluate_mobile --input FILE."""
import json
import re
import sys
from collections import Counter


FIELDS = set('schema platform session trial case_id synthetic condition sequence elapsed_ms '
             'event generation_id'.split())
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}')
GEN_END = ('generate_ok', 'generate_failed', 'generate_obsolete')


def require(valid):
    if not valid:
        raise ValueError('Invalid mobile-v1 export')


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def parse(line):
    row = json.loads(line, object_pairs_hook=unique)
    require(isinstance(row, dict))
    event = row.get('event')
    fields = FIELDS.copy()
    if event == 'copy':
        fields.add('candidate_index')
        index = row.get('candidate_index')
        require(type(index) is int and 0 <= index < 3)
    elif event in ('outcome', 'trial_end'):
        fields.add('outcome')
        require(row.get('outcome') in ('success', 'failure', 'unknown', 'aborted'))
    require(row.keys() == fields)
    require(row['schema'] == 'mobile-v1' and row['platform'] == 'android')
    require(row['condition'] in ('A', 'B', 'C') and type(row['synthetic']) is bool)
    for key in ('sequence', 'elapsed_ms', 'generation_id'):
        require(type(row[key]) is int and 0 <= row[key] < 2**63)
    for key in ('session', 'trial', 'case_id', 'event'):
        require(isinstance(row[key], str))
    require(UUID.fullmatch(row['session']))
    if event in ('session_start', 'session_end'):
        require(row['trial'] == row['case_id'] == '' and not row['synthetic'])
    else:
        require(UUID.fullmatch(row['trial']))
        require(re.fullmatch(r'(SYN|CASE)-[0-9]{4}', row['case_id']))
        require(row['synthetic'] == row['case_id'].startswith('SYN-'))
    return row


def ratio(num, den):
    return dict(numerator=num, denominator=den, value=num / den if den else None)


def duration(total, n):
    return dict(numerator=total, denominator=n, mean=total / n if n else None, n=n)


def summarize(c):
    started = c['started']
    observed = c['success'] + c['failure']
    return dict(started=started, unknown=c['unknown'], aborted=c['aborted'],
                missing_success=started - observed, unclosed_trials=started - c['ended'],
                correct=c['correct'], manual_edit=c['manual_edit'], copy=c['copy'],
                success_rate_observed=ratio(c['success'], observed),
                success_rate_all_started_lower_bound=ratio(c['success'], started),
                completion_ms=duration(c['complete_ms'], c['complete']),
                duration_ms_all_ended=duration(c['ended_ms'], c['ended']),
                modifications_per_started=ratio(c['correct'] + c['manual_edit'], started))


def evaluate(lines):
    groups = {key: Counter() for key in 'ABC'}
    session = trial = synthetic = None
    seen = set()
    closed = False
    previous = last_generation = 0
    for sequence, line in enumerate(lines, 1):
        row = parse(line)
        event, now = row['event'], row['elapsed_ms']
        condition, gid = row['condition'], row['generation_id']
        require(not closed and row['sequence'] == sequence and now >= previous)
        prior_time, previous = previous, now
        # Session rows may carry a retained generation, even before the first trial.
        if sequence == 1:
            require(event == 'session_start' and now == 0)
            session = row['session']
            generation = gid
            continue
        require(row['session'] == session and event != 'session_start')
        if event == 'session_end':
            require(trial is None and gid == generation)
            closed = True
            continue

        identity = (row['trial'], row['case_id'], condition)
        c = groups[condition]
        if event == 'trial_start':
            require(trial is None and row['trial'] not in seen and gid == 0)
            require(synthetic is None or synthetic == row['synthetic'])
            synthetic = row['synthetic']
            seen.add(row['trial'])
            trial, start, generation = identity, now, 0
            pending = available = False
            outcome = None
            c['started'] += 1
            continue

        require(trial == identity)
        require(outcome is None or event == 'trial_end')
        if event == 'generate_start':
            require(condition != 'A' and not pending and gid > last_generation)
            generation = last_generation = gid
            pending, available = True, False
            continue
        require(gid == generation)
        if event in GEN_END:
            require(pending)
            pending, available = False, event == 'generate_ok'
        elif event == 'copy':
            require(available)
            c['copy'] += 1
        elif event == 'correct':
            require(condition == 'C' and not pending)
            available = False
            c['correct'] += 1
        elif event == 'manual_edit':
            c['manual_edit'] += 1
        elif event == 'outcome':
            require(not pending and row['outcome'] != 'aborted')
            outcome = row['outcome']
            c[outcome] += 1
        elif event == 'trial_end':
            require(not pending and row['outcome'] == (outcome or 'aborted'))
            # Research.end emits both rows with one timestamp. A gap inflates duration.
            require(outcome is None or now == prior_time)
            c['ended'] += 1
            c['ended_ms'] += now - start
            if outcome is None:
                c['aborted'] += 1
            else:
                c['complete'] += 1
                c['complete_ms'] += now - start
            trial = None
        else:
            raise ValueError('Invalid event')

    require(session is not None)
    return dict(schema='mobile-v1', synthetic=synthetic,
                qc=dict(unclosed_sessions=int(not closed), unclosed_trials=int(trial is not None)),
                conditions={key: summarize(c) for key, c in groups.items()})


def main():
    if sys.argv[1:] in (['--help'], ['-h']):
        print(__doc__)
        return 0
    try:
        require(len(sys.argv) == 3 and sys.argv[1] == '--input')
        with open(sys.argv[2], encoding='utf-8') as stream:
            report = evaluate(stream)
        print(json.dumps(report, allow_nan=False, indent=2))
    except (OSError, ValueError, RecursionError):
        print('Invalid arguments or mobile-v1 input.', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
