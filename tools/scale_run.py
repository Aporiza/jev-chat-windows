"""Opt-in, bounded OpenAI batch runner for the synthetic study only."""

import argparse
import concurrent.futures
import datetime
import http.client
import json
import os
import ssl
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from research import scale

ROOT = Path('research-data/scale-v1')


def dump(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False)


def write(path, data):
    tmp = path.with_suffix('.part')
    tmp.write_bytes(data.encode('utf-8'))
    tmp.replace(path)


def lines(path):
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            yield json.loads(line)


def estimate(in_tokens, out_tokens):
    # Local planning rates per million tokens. No discounts. Not an invoice.
    return (12 * in_tokens + 45 * out_tokens) / 1e6


class Runner:
    def __init__(self, args):
        self.args = args
        self.lock = threading.Lock()
        self.stop = threading.Event()
        ROOT.mkdir(parents=True, exist_ok=True)
        self.log = ROOT / 'calls.jsonl'
        self.spent = sum(r['estimate'] for r in lines(self.log))
        self.pending = 0
        self.done = 0
        self.total = 0

    def call(self, job):
        stage, specs, instructions, content, max_tokens, parse = job
        ids = [s['id'] for s in specs]
        request = dict(
            model=self.args.model,
            instructions=instructions,
            input=content,
            max_output_tokens=max_tokens,
            store=False,
        )
        body = dump(request).encode()
        reserve = estimate(len(body) + 256, max_tokens)
        for attempt in range(3):
            with self.lock:
                if self.stop.is_set():
                    return
                if self.spent + self.pending + reserve > self.args.limit:
                    print('Budget guard, rerun to resume', round(self.spent, 4), flush=True)
                    self.stop.set()
                    return
                self.pending += reserve
            record = dict(
                call=uuid.uuid4().hex,
                stage=stage,
                ids=ids,
                attempt=attempt + 1,
                utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                requested=self.args.model,
                request_sha=scale.digest(body.decode()),
                estimate=reserve,
                accepted=0,
                status='unknown',
            )
            values = []
            host = 'api.openai.com'
            proxy = self.args.proxy
            conn = http.client.HTTPSConnection(
                '127.0.0.1' if proxy else host,
                proxy or 443,
                context=ssl.create_default_context(),
                timeout=165,
            )
            if proxy:
                conn.set_tunnel(host, 443)
            try:
                conn.request(
                    'POST',
                    '/v1/responses',
                    body,
                    headers={
                        'Content-Type': 'application/json',
                        'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY'],
                    },
                )
                response = conn.getresponse()
                data = json.loads(response.read())
                if response.status != 200:
                    error = data.get('error') or {}
                    retriable = (
                        response.status in (429, 500, 502, 503, 504)
                        and error.get('code') != 'insufficient_quota'
                    )
                    record.update(
                        status='retry' if retriable else 'stop',
                        http=response.status,
                        estimate=0,
                        quota=error.get('code') == 'insufficient_quota',
                    )
                else:
                    usage = data['usage']
                    record.update(
                        model=data['model'],
                        response_id=data['id'],
                        usage=usage,
                        estimate=estimate(usage['input_tokens'], usage['output_tokens']),
                    )
                    answer = ''.join(
                        c['text']
                        for m in data['output']
                        if m.get('type') == 'message'
                        for c in m['content']
                        if c.get('type') == 'output_text'
                    )
                    record.update(status=data['status'], output_sha=scale.digest(answer))
                    if not (
                        data['model'] == self.args.model
                        or data['model'].startswith(self.args.model + '-')
                    ):
                        record['status'] = 'stop'
                    else:
                        lookup = {s['id']: s for s in specs}
                        for line in answer.splitlines():
                            try:
                                row = parse(line, lookup)
                                lookup.pop(row['id'])
                            except (ValueError, KeyError, IndexError):
                                continue
                            values.append(dict(row, call=record['call']))
                        record['accepted'] = len(values)
                        if not values:
                            record['status'] = 'empty'
            except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as exc:
                record.update(
                    status='retry' if isinstance(exc, OSError) else 'unknown',
                    reason=type(exc).__name__,
                )
            finally:
                conn.close()
            with self.lock:
                self.pending -= reserve
                self.spent += record['estimate']
                with self.log.open('a', encoding='utf-8') as out:
                    print(dump(record), file=out)
                if values:
                    with (ROOT / (stage + '.jsonl')).open('a', encoding='utf-8') as out:
                        for row in values:
                            print(dump(row), file=out)
                if record['status'] in ('stop', 'unknown', 'empty') or (
                    attempt == 2 and not values
                ):
                    print(
                        'Paused',
                        {
                            k: v
                            for k, v in record.items()
                            if k not in ('ids', 'request_sha', 'output_sha')
                        },
                        flush=True,
                    )
                    self.stop.set()
                self.done += 1
                if self.done <= 3 or self.done % 20 == 0 or self.done == self.total:
                    print(
                        stage,
                        self.done,
                        '/',
                        self.total,
                        'accepted',
                        len(values),
                        'estimate',
                        round(self.spent, 4),
                        flush=True,
                    )
            if values or self.stop.is_set():
                return
            time.sleep(4 * 2**attempt)

    def run(self, jobs):
        if self.args.pilot:
            jobs = jobs[: self.args.pilot]
        self.total = len(jobs)
        print('jobs', self.total, 'previous estimate', round(self.spent, 4), flush=True)
        with concurrent.futures.ThreadPoolExecutor(self.args.workers) as pool:
            list(pool.map(self.call, jobs))
        if self.stop.is_set():
            raise SystemExit(2)


def batches(rows, size):
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


def bank():
    rows = {}
    unique = set()
    for c in lines(ROOT / 'scenes.jsonl'):
        key = scale.digest(c['message'])
        if c['id'] not in rows and key not in unique:
            rows[c['id']] = c
            unique.add(key)
    return dict(sorted(rows.items()))


def prepare_job(stage, batch):
    if stage == 'scenes':
        return (
            stage,
            batch,
            scale.SCENES,
            scale.scene_input(batch),
            500 + 155 * len(batch),
            scale.parse_scene,
        )
    arm = stage[0]
    prompt = scale.DRAFTS + (scale.CONTEXT if arm != 'A' else '')
    content = '\n'.join(scale.request_row(c, arm) for c in batch)
    visible = (
        [dict(c, message=c['message'].split('；')[-1]) for c in batch] if arm == 'A' else batch
    )
    return (stage, visible, prompt, content, 350 + 110 * len(batch), scale.parse_draft)


def scene_jobs():
    existing = bank()
    jobs = []
    for category in scale.QUOTAS:
        rows = [
            c for k, c in scale.layout().items() if k not in existing and c['category'] == category
        ]
        for batch in batches(rows, 25):
            jobs.append(prepare_job('scenes', batch))
    return jobs


def study_jobs():
    cases = bank()
    if len(cases) != sum(scale.QUOTAS.values()):
        raise ValueError('complete the scenario bank before sampling')
    jobs = []
    decisions = [c for c in cases.values() if scale.decision(c) == 'decision']
    for trial in range(1, scale.REPEATS + 1):
        for arm in 'ABD':
            stage = arm + str(trial)
            done = {r['id'] for r in lines(ROOT / (stage + '.jsonl'))}
            source = decisions if arm == 'D' else cases.values()
            rows = [c for c in source if c['id'] not in done]
            rows.sort(key=lambda c: scale.digest(stage + c['id']))
            for batch in batches(rows, 40):
                jobs.append(prepare_job(stage, batch))
    return jobs


@contextmanager
def exclusive_run():
    """Prevent simultaneous paid invocations from racing on IDs or the budget."""
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / '.writer.lock').open('a+b') as stream:
        try:
            if os.name == 'nt':
                import msvcrt

                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('another study writer is active') from exc
        yield


def status():
    calls = list(lines(ROOT / 'calls.jsonl'))
    sizes = {
        a + str(i): sum(1 for _ in lines(ROOT / (a + str(i) + '.jsonl')))
        for a in 'ABD'
        for i in range(1, scale.REPEATS + 1)
    }
    print(
        dump(
            dict(
                scenes=len(bank()),
                generated=sizes,
                attempts=len(calls),
                usage_reported=sum('usage' in r for r in calls),
                tokens=sum(r.get('usage', {}).get('total_tokens', 0) for r in calls),
                estimate=round(sum(r['estimate'] for r in calls), 5),
            )
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['scenes', 'study', 'report', 'status'])
    parser.add_argument('--model', default='gpt-6.3-astra')
    parser.add_argument(
        '--limit', type=float, default=0, help='Cumulative estimated USD. Zero means offline.'
    )
    parser.add_argument('--proxy', type=int, default=0, help='Local CONNECT port')
    parser.add_argument('--workers', type=int, default=4, choices=range(1, 13))
    parser.add_argument('--pilot', type=int, default=0, help='Max batches this invocation')
    args = parser.parse_args()
    if args.stage == 'status':
        return status()
    if args.stage == 'report':
        from research.scale_report import build

        return build(ROOT, bank())
    if not (0 < args.limit <= 1000 and os.environ.get('OPENAI_API_KEY')):
        parser.error('set OPENAI_API_KEY and --limit to opt in')
    if args.pilot < 0 or not 0 <= args.proxy <= 65535:
        parser.error('invalid pilot count or local proxy port')
    with exclusive_run():
        sample(args, parser)


def sample(args, parser):
    if any(r['requested'] != args.model for r in lines(ROOT / 'calls.jsonl')):
        parser.error('study model changed')
    jobs = scene_jobs if args.stage == 'scenes' else study_jobs
    for _ in range(6):
        pending = jobs()
        if not pending:
            break
        Runner(args).run(pending)
        if args.pilot:
            break
    remaining = len(jobs())
    print('scenes', len(bank()), 'remaining batches', remaining, flush=True)
    if remaining and not args.pilot:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
