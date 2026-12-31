import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

ADDRESS = os.environ['MONITOR_IP']
PAGE = Path(__file__).with_suffix('.html').read_bytes()


class Monitor(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Host') not in (ADDRESS, ADDRESS+':80'):
            return self.send_error(403)
        if self.path == '/':
            body, mime = PAGE, 'text/html'
        elif self.path == '/status':
            try:
                with urlopen('http://127.0.0.1:11451/status', timeout=3) as r:
                    data = json.load(r)
                keys = ('at', 'ready', 'cards', 'traffic', 'active', 'queued', 'rate', 'tokens', 'sensorError')
                body = json.dumps({k:data[k] for k in keys if k in data}).encode()
                mime = 'application/json'
            except (OSError, ValueError):
                return self.send_error(503)
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mime+'; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.send_error(405)

    def log_request(self, code='-', size='-'):
        pass


ThreadingHTTPServer((ADDRESS, 80), Monitor).serve_forever()
