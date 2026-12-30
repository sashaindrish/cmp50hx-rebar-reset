#!/usr/bin/env python3
"""Local Ollama streaming benchmark. Run on an idle test instance."""
import argparse
import json
import statistics
import subprocess
import time
import urllib.request


def api(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    return urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{args.port}/api/' + path,
                                  data, {'Content-Type': 'application/json'}), timeout=180)


def gpu():
    raw = subprocess.check_output(['nvidia-smi', '--query-gpu=temperature.gpu,memory.used,power.draw,enforced.power.limit',
                                   '--format=csv,noheader,nounits'], text=True)
    rows = [[float(v) for v in line.split(',')] for line in raw.splitlines()]
    if len(rows) != 2 or any(r[3] != args.watts for r in rows):
        raise RuntimeError('unexpected GPU count or enforced power limit')
    if max(r[0] for r in rows) >= 80:
        raise RuntimeError('temperature threshold reached')
    return rows


def run(model, ctx, batch, count):
    opts = dict(num_ctx=ctx, num_predict=128, temperature=0, seed=42)
    if batch:
        opts['num_batch'] = batch
    results = []
    try:
        for i in range(count + 1):
            gpu()
            prompt = f'Trial {i}. ' + 'The sensor reports normal pressure and stable temperature. ' * 100
            prompt += 'Write a detailed numbered checklist of 30 steps for monitoring these sensors.'
            print('window', i, round(time.time(), 3), 'start', flush=True)
            start = time.monotonic()
            first = None
            with api('generate', dict(model=model, options=opts, prompt=prompt, stream=True,
                                      keep_alive='2m')) as response:
                for line in response:
                    event = json.loads(line)
                    if 'error' in event:
                        raise RuntimeError(event['error'])
                    if event.get('response') and first is None:
                        first = time.monotonic() - start
            print('window', i, round(time.time(), 3), 'end', flush=True)
            if first is None or not event.get('done') or event['eval_count'] < 100:
                raise RuntimeError('short or incomplete response')
            row = [event['prompt_eval_count'] * 1e9 / event['prompt_eval_duration'],
                   event['eval_count'] * 1e9 / event['eval_duration'], first]
            print(ctx, batch, i, event['prompt_eval_count'], event['eval_count'],
                  [round(x, 3) for x in row], gpu(), flush=True)
            if not i:
                with api('ps') as response:
                    active = json.load(response)['models']
                if len(active) != 1 or active[0]['name'] != model:
                    raise RuntimeError('unexpected model placement')
                print('placement', {k: active[0].get(k) for k in ('size', 'size_vram', 'context_length')}, flush=True)
            else:
                results.append(row)
        print('median', ctx, batch, [round(statistics.median(x), 3) for x in zip(*results)], flush=True)
    finally:
        with api('generate', dict(model=model, keep_alive=0, stream=False)) as response:
            json.load(response)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model')
    parser.add_argument('context', type=int)
    parser.add_argument('--batch', type=int, default=0)
    parser.add_argument('--watts', type=int, choices=[110, 120, 130, 140, 170, 200], default=140)
    parser.add_argument('--count', type=int, default=3)
    parser.add_argument('--port', type=int, choices=[11434, 11439], default=11434)
    args = parser.parse_args()
    with api('ps') as response:
        if json.load(response)['models']:
            raise SystemExit('requires idle Ollama with no models loaded')
    with api('tags') as response:
        if args.model not in {x['name'] for x in json.load(response)['models']}:
            raise SystemExit('model must already be installed')
    run(args.model, args.context, args.batch, args.count)
