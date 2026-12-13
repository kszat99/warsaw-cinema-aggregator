"""Loopback-only prototype reading the public API through existing SSH access."""

import argparse
import gzip
import json
import re
import subprocess
from datetime import date, datetime
from functools import lru_cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from .refresh_snapshot import PROGRAMME
else:
    from refresh_snapshot import PROGRAMME

PUBLIC_API = re.compile(r'^/api/v1/(?:movies|dates|cinemas|discovery|films/[0-9]+/ratings)$')


@lru_cache(maxsize=1)
def saved_week(path, modified):
    return json.loads(path.read_bytes())


def saved_programme(path, selected):
    week = saved_week(path, path.stat().st_mtime_ns)
    if selected == 'all':
        return week
    zone = ZoneInfo("Europe/Warsaw")
    movies = []
    for movie in week['movies']:
        rows = [row for row in movie['screenings']
                if datetime.fromisoformat(row['starts_at']).astimezone(zone).date().isoformat() == selected]
        if rows:
            movies.append(dict(movie, screenings=rows, screening_count=len(rows)))
    return dict(week, movies=movies)


class PreviewHandler(SimpleHTTPRequestHandler):
    host = 'ubuntu@51.68.136.108'
    identity = Path.home() / '.ssh/cinema_codex_deploy_ed25519'

    def programme(self, parts):
        try:
            selected = parse_qs(parts.query)['date'][0]
            if selected != 'all' and date.fromisoformat(selected).isoformat() != selected:
                raise ValueError
        except (KeyError, ValueError):
            return self.send_error(400)
        saved = parts.path == '/snapshot.json'
        try:
            if saved:
                result = saved_programme(Path(self.directory) / 'snapshot.json', selected)
                body = gzip.compress(json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode(), 3)
            else:
                script = f'DAYS=7\nSELECTED={selected!r}\n' + PROGRAMME + """
import gzip
sys.stdout.buffer.write(gzip.compress(json.dumps(result,ensure_ascii=False,separators=(',',':')).encode(),3))
"""
                body = subprocess.run([
                    'ssh', '-i', str(self.identity), '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
                    '-o', 'ConnectTimeout=8', self.host, '/opt/cinema-pilot/.venv/bin/python -',
                ], input=script.encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    timeout=45, check=True).stdout
        except (subprocess.SubprocessError, OSError, ValueError, TypeError, KeyError, AttributeError):
            return self.send_error(503)
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store' if saved else 'private, max-age=60')
        self.send_header('Vary', 'Accept-Encoding')
        if 'gzip' in self.headers.get('Accept-Encoding', ''):
            self.send_header('Content-Encoding', 'gzip')
        else:
            body = gzip.decompress(body)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parts = urlsplit(self.path)
        if parts.scheme or parts.netloc:
            return self.send_error(404)
        if parts.path == '/preview/programme' or (parts.path == '/snapshot.json' and parts.query):
            return self.programme(parts)
        if not parts.path.startswith('/api/'):
            return super().do_GET()
        if not PUBLIC_API.fullmatch(parts.path):
            self.send_error(404)
            return
        path = parts.path + ('?' + parts.query if parts.query else '')
        remote = '''import json
from urllib.request import urlopen
from urllib.error import HTTPError
path=PATH_LITERAL
try:
    with urlopen('http://127.0.0.1:8000'+path,timeout=30) as response:
        body=response.read(16*1024*1024+1)
        if len(body)>16*1024*1024:raise ValueError('Oversized public API response')
        status=response.status
except HTTPError as error:
    status,body=error.code,error.read(4096)
print(json.dumps(dict(status=status,body=body.decode('utf-8'))))
'''.replace('PATH_LITERAL', repr(path))
        try:
            result = subprocess.run([
                'ssh','-i',str(self.identity),'-o','BatchMode=yes','-o','IdentitiesOnly=yes',
                '-o','ConnectTimeout=8',self.host,'/opt/cinema-pilot/.venv/bin/python -',
            ],input=remote,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                text=True,encoding='utf-8',timeout=45,check=True)
            payload=json.loads(result.stdout)
            status,body=payload['status'],payload['body'].encode('utf-8')
        except (subprocess.SubprocessError,OSError,ValueError,KeyError):
            status,body=503,json.dumps({'detail':'Live API connection unavailable'}).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8767)
    parser.add_argument('--host', default=PreviewHandler.host)
    parser.add_argument('-i','--identity', type=Path, default=PreviewHandler.identity)
    args = parser.parse_args()
    PreviewHandler.host, PreviewHandler.identity = args.host, args.identity
    handler = partial(PreviewHandler, directory=str(Path(__file__).resolve().parent))
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler)
    print(f'Preview: http://127.0.0.1:{args.port}/', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
