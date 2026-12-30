#!/usr/bin/env python3
import json
import os
import time
from pathlib import Path
from urllib.request import Request, urlopen

BASE = 'http://127.0.0.1:11451'
HELP = 'Отправьте текст для локального чата. /new — очистить диалог, /status — состояние, /on — запуск, /off — запрос остановки, /cancel — отмена.'


def panel(path, body=None):
    req = Request(BASE+path, None if body is None else json.dumps(body).encode(),
                  {'Origin': BASE, 'X-Panel': '1', 'Content-Type': 'application/json'})
    with urlopen(req, timeout=165) as response:
        return json.load(response)


def allowed(msg, owner):
    return (msg.get('chat', {}).get('type') == 'private' and msg['chat'].get('id') == owner
            and msg.get('from', {}).get('id') == owner and not msg.get('forward_origin')
            and isinstance(msg.get('text'), str) and 0 <= time.time()-msg.get('date', 0) < 300)


class Session:
    def __init__(self):
        self.history = []
        self.confirm = 0

    def answer(self, text):
        previous, self.confirm = self.confirm, 0
        if text == '/status':
            s = panel('/status')
            label = 'Работает' if s.get('ready') else 'Не готов'
            lines = [f"{label}. Активно: {s.get('active','—')}, очередь: {s.get('queued','—')}", s.get('message','')]
            for i,t,f,w,m,u,g,x,l in s.get('cards', []):
                lines.append(f'GPU {i:.0f}: {t:.0f} °C, {f:.0f}%, {w:.0f}/{l:.0f} Вт, {m:.0f} МиБ, Gen{g:.0f} ×{x:.0f}')
            return '\n'.join(lines)
        if text == '/new':
            self.history.clear()
            return 'Контекст бота очищен.'
        if text == '/off':
            self.confirm = time.monotonic()+30
            return 'Для остановки отправьте /confirm в течение 30 секунд.'
        if text == '/on' or (text == '/confirm' and time.monotonic()<previous):
            panel('/start' if text == '/on' else '/stop', {})
            return 'Команда принята. Проверьте /status.'
        if text == '/cancel':
            return 'Отменено.'
        if text.startswith('/') or not text:
            return HELP
        turns = self.history[-10:]+[text]
        while len(turns)>1 and (sum(map(len,turns))>12000 or max(map(len,turns))>6000):
            del turns[:2]
        answer = panel('/chat', turns)['answer']
        self.history = turns+[answer]
        return answer


def main():
    config = json.loads((Path(os.environ['CREDENTIALS_DIRECTORY'])/'bot').read_text())
    owner = int(config['owner'])
    if owner <= 0:
        raise SystemExit(1)
    def api(method, **body):
        req = Request('https://api.telegram.org/bot'+config['token']+'/'+method,
                      json.dumps(body).encode(), {'Content-Type':'application/json'})
        with urlopen(req, timeout=45) as response:
            return json.load(response)['result']
    session = Session()
    offset = 0
    while True:
        try:
            for update in api('getUpdates', offset=offset, timeout=25, allowed_updates=['message']):
                offset = update['update_id']+1
                msg = update.get('message', {})
                if not allowed(msg, owner):
                    continue
                try:
                    result = session.answer(msg['text'].strip())
                except (OSError, ValueError, KeyError, TimeoutError):
                    result = 'Запрос не выполнен. Проверьте /status или начните /new.'
                for i in range(0,len(result),2000):
                    api('sendMessage', chat_id=owner, text=result[i:i+2000], link_preview_options={'is_disabled':True})
        except Exception:
            print('Connection or API error; retrying', flush=True)
            time.sleep(15)


if __name__ == '__main__':
    main()
