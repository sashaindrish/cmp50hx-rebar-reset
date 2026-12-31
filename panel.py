#!/usr/bin/env python3
"""Loopback-only control panel for a dedicated Strata account."""
import json
import os
import subprocess as sp
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen


def chat(turns):
    if not isinstance(turns, list) or not 1 <= len(turns) <= 11 or len(turns)%2 == 0:
        raise ValueError()
    clean = []
    for i, text in enumerate(turns):
        if not isinstance(text, str) or not text.strip() or len(text)>6000:
            raise ValueError()
        clean.append({'role': 'assistant' if i%2 else 'user', 'content': text})
    if sum(map(len, turns)) > 12000:
        raise ValueError()
    base = 'http://127.0.0.1:11450/v1/'
    with urlopen(base+'models', timeout=4) as res:
        model = json.load(res)['data'][0]['id']
    data = json.dumps(dict(model=model, messages=clean, max_tokens=1024, reasoning_effort='none')).encode()
    with urlopen(Request(base+'chat/completions', data, {'Content-Type':'application/json'}), timeout=150) as res:
        text = json.load(res)['choices'][0]['message']['content']
    if not text:
        raise ValueError()
    return text

HOST = '127.0.0.1:11451'
CLI = '/srv/strata/runtime/control/bin/strata'
START = 'launch --family glimmer --model GSQ-RCO-IQ3_S --gpu 0,1 --context 8192 --vision off --drafting off --access local --port 11450 --no-tui --yes --parallel 1'.split()
if os.environ.get('STRATA_PROFILE') == 'paired':
    START[START.index('--context')+1] = '32768'
    pos = START.index('--gpu')
    START[pos:pos+2] = ['--gpu-roles', '0=main,1=helper']
elif os.environ.get('STRATA_PROFILE') == 'development':
    START = 'launch --model-path /srv/strata/runtime/incoming --gpu 0,1 --context 32768 --vision off --drafting off --access local --port 11450 --no-tui --yes --parallel 2'.split()
lock = threading.Lock()
state = {}
message = ''


def read(*args):
    return sp.check_output(args, text=True, timeout=5, stderr=sp.DEVNULL)


def sample():
    while True:
        snap = {'at': int(time.time()), 'ready': False, 'cards': []}
        try:
            fields = 'index,temperature.gpu,fan.speed,power.draw,memory.used,utilization.gpu,pcie.link.gen.current,pcie.link.width.current,enforced.power.limit'
            values = read('nvidia-smi', '--query-gpu=' + fields, '--format=csv,noheader,nounits')
            snap['cards'] = [[float(v) for v in line.split(',')] for line in values.splitlines()]
            snap['traffic'] = [line.split() for line in read('nvidia-smi', 'dmon', '-s', 't', '-c', '1').splitlines() if line.strip() and not line.lstrip().startswith('#')]
        except (OSError, ValueError, sp.SubprocessError):
            snap['sensorError'] = True
        try:
            with urlopen('http://127.0.0.1:11450/health', timeout=2) as res:
                snap['ready'] = res.status == 200
            data = json.loads(read(CLI, 'monitor', '--once', '--json'))['snapshot']
            snap.update(active=data['work']['active'], queued=data['work']['queued'],
                        rate=data['rates']['answer_tok_s'], tokens=data['totals']['output_tokens'])
        except (OSError, ValueError, KeyError, TypeError, sp.SubprocessError):
            pass
        with lock_state:
            state.clear()
            state.update(snap)
        time.sleep(2)


lock_state = threading.Lock()


def action(cmd):
    global message
    try:
        args = START if cmd == 'start' else ['launch', '--stop']
        sp.run([CLI, *args], check=True, timeout=480, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        message = 'Команда выполнена'
    except (OSError, sp.SubprocessError):
        message = 'Ошибка команды. Проверьте состояние Strata.'
    finally:
        lock.release()


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, mime='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def snapshot(self):
        with lock_state:
            return dict(state, message=message, busy=lock.locked())

    def do_GET(self):
        if self.headers.get('Host') != HOST:
            return self.reply(403, b'{}')
        if self.path == '/':
            return self.reply(200, Path(__file__).with_suffix('.html').read_bytes(), 'text/html')
        if self.path == '/status':
            return self.reply(200, json.dumps(self.snapshot()).encode())
        self.reply(404, b'{}')

    def do_POST(self):
        global message
        if (self.headers.get('Host') != HOST or self.headers.get('Origin') != 'http://' + HOST
                or self.headers.get('X-Panel') != '1' or self.path not in ('/start', '/stop', '/chat')):
            return self.reply(403, b'{}')
        if self.path == '/chat':
            if not lock.acquire(False):
                return self.reply(409, b'{}')
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 1 <= length <= 80000:
                    return self.reply(413, b'{}')
                self.connection.settimeout(10)
                answer = chat(json.loads(self.rfile.read(length)))
                return self.reply(200, json.dumps({'answer':answer}).encode())
            except (ValueError, OSError, IndexError, KeyError, TypeError):
                return self.reply(502, b'{}')
            finally:
                lock.release()
        s = self.snapshot()
        stop = self.path == '/stop'
        if (time.time() - s.get('at', 0) > 10 or s.get('ready') != stop
                or (stop and (s.get('active') != 0 or s.get('queued') != 0))
                or (not stop and (len(s['cards']) != 2 or any(r[1] >= 75 or r[8] != 140 for r in s['cards'])))
                or not lock.acquire(False)):
            return self.reply(409, b'{}')
        message = 'Остановка…' if stop else 'Запуск…'
        threading.Thread(target=action, args=(self.path[1:],), daemon=True).start()
        self.reply(202, b'{}')


if __name__ == '__main__':
    threading.Thread(target=sample, daemon=True).start()
    def boot():
        for _ in range(20):
            time.sleep(3)
            with lock_state:
                s = dict(state)
            if s.get('ready') or message:
                return
            if len(s.get('cards', [])) == 2 and all(r[1] < 75 and r[8] == 140 and r[4] < 500 for r in s['cards']):
                if lock.acquire(False):
                    action('start')
                    return
    threading.Thread(target=boot, daemon=True).start()
    ThreadingHTTPServer(('127.0.0.1', 11451), Handler).serve_forever()
