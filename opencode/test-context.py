import json
import secrets
import time
from urllib.request import Request, urlopen

base = 'http://127.0.0.1:11450/v1/'
with urlopen(base+'models', timeout=5) as response:
    info = json.load(response)['data'][0]
if info['context_length'] < 32768:
    raise SystemExit('Need 32K')
marker = secrets.token_hex(4)
text = 'Reference code: ' + marker + '\n' + ' blue green red white' * 6200
text += '\nReturn only the reference code from the first line.'
body = dict(model=info['id'], messages=[dict(role='user', content=text)],
            max_tokens=128, temperature=0, reasoning_effort='none')
start = time.monotonic()
with urlopen(Request(base+'chat/completions', json.dumps(body).encode(),
                     {'Content-Type': 'application/json'}), timeout=300) as response:
    result = json.load(response)
n = result['usage']['prompt_tokens']
found = marker in (result['choices'][0]['message']['content'] or '')
print('input', n, 'marker', found, 'seconds', round(time.monotonic()-start, 2))
if n <= 16384 or not found:
    raise SystemExit(1)
