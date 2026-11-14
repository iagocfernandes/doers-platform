"""Static, synthetic Office fixture ONLY. No backend, config, auth or Hermes imports."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, unquote
import mimetypes
import os

ROOT = Path(__file__).resolve().parents[1]
PORT = int(os.environ.get('OFFICE_FIXTURE_PORT', '4199'))


class FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Host') not in {f'127.0.0.1:{PORT}', f'localhost:{PORT}'}:
            self.send_error(403)
            return
        path = unquote(urlsplit(self.path).path)
        if path in ('/', '/office-time-fixture.html'):
            target = ROOT / 'tests/office-time-fixture.html'
        elif path.startswith('/dist/'):
            target = (ROOT / path.lstrip('/')).resolve()
            if not target.is_relative_to(ROOT / 'dist') or target.suffix not in {'.js', '.css', '.png', '.ttf', '.woff2'}:
                self.send_error(404)
                return
        else:
            self.send_error(404)
            return
        if not target.is_file():
            self.send_error(404)
            return
        content = target.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(target.name)[0] or 'application/octet-stream')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'none'; object-src 'none'; base-uri 'none'")
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)


if __name__ == '__main__':
    print(f'Synthetic Office fixture: http://127.0.0.1:{PORT}/ (loopback only)', flush=True)
    ThreadingHTTPServer(('127.0.0.1', PORT), FixtureHandler).serve_forever()
