"""Compare end-to-end single and paired throughput on an idle local server."""
import json
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from time import perf_counter
from urllib.request import Request, urlopen

base = 'http://127.0.0.1:11450/v1/'


def get(url):
    with urlopen(url, timeout=160) as result:
        return json.load(result)


def generate(index):
    text = f'Task {index}: Copy exactly the following sequence without explanation: ' + ' '.join(map(str, range(1,151)))
    payload = dict(model=name, messages=[dict(role='user', content=text)],
                   temperature=0, max_tokens=96, reasoning_effort='none')
    response = get(Request(base+'chat/completions', json.dumps(payload).encode(),
                           {'Content-Type': 'application/json'}))
    if not response['choices'][0]['message']['content']:
        raise ValueError('empty response')
    return response['usage']['completion_tokens']


if __name__ == '__main__':
    model = get(base+'models')['data'][0]
    name = model['id']
    print('context', model['context_length'], flush=True)
    results = {1: [], 2: []}
    with ThreadPoolExecutor(2) as pool:
        for i, count in enumerate([2, 1, 2, 2, 1, 1, 2]):
            status = get('http://127.0.0.1:11451/status')
            temps = [row[1] for row in status['cards']]
            if (not status['ready'] or status['busy'] or len(temps) != 2 or max(temps) >= 75
                    or any(row[-1] != 140 for row in status['cards'])
                    or (not i and (status['active'] or status['queued']))):
                raise RuntimeError('check workload, temperatures and power')
            start = perf_counter()
            tokens = list(pool.map(generate, range(i*2, i*2+count)))
            elapsed = perf_counter()-start
            rate = sum(tokens)/elapsed
            print(i, tokens, round(elapsed, 3), round(rate, 2), temps, flush=True)
            if i:
                results[count].append(rate)
    print('median tokens/s', {k: round(median(v), 2) for k, v in results.items()})
