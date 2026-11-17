"""Disposable loopback UI fixture. Real API/broker/store, synthetic Auth and credentials.

Never imports a real Hermes profile or uses an external HTTP transport.
Run from repository root: python -m tests.serve-integrations-fixture is not needed;
use PYTHONPATH=. /path/to/python tests/serve-integrations-fixture.py.
"""
import json
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from backend.test_integration_configurations import ConfigurationAPI
from backend.test_integration_runtime_api import enable_synthetic_runtime

fixture=ConfigurationAPI()
fixture.setUp()
transport=enable_synthetic_runtime(fixture)
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,directory=str(Path(__file__).resolve().parents[1]),**kwargs)
    def log_message(self,*args): pass
    def do_GET(self):
        if self.path.startswith('/api/') or urlsplit(self.path).path=='/integrations/oauth/callback':
            return self.api()
        if urlsplit(self.path).path=='/tests/integrations-local.html':
            fixture.owner='viewer' not in parse_qs(urlsplit(self.path).query)
        if urlsplit(self.path).path=='/integration-oauth-callback.js':
            self.path='/dist/integration-oauth-callback.js'
        return super().do_GET()
    def do_POST(self):
        if self.path.startswith('/api/'):
            return self.api()
        self.send_error(404)
    def api(self):
        size=int(self.headers.get('Content-Length','0'))
        if size>16384:
            self.send_error(413);return
        body=self.rfile.read(size) if size else None
        allowed=('origin','x-doers-client','authorization','content-type','sec-fetch-site')
        headers={key:self.headers[key] for key in allowed if self.headers.get(key)}
        response=fixture.client.request(self.command,'http://127.0.0.1:'+str(self.server.server_port)+self.path,headers=headers,content=body)
        self.send_response(response.status_code)
        self.send_header('Content-Type',response.headers.get('content-type','application/json'))
        for key in ('referrer-policy','content-security-policy','x-content-type-options'):
            if response.headers.get(key): self.send_header(key,response.headers[key])
        self.send_header('Content-Length',str(len(response.content)))
        self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(response.content)
server=HTTPServer(('127.0.0.1',0),Handler)
print(server.server_port,flush=True)
try: server.serve_forever()
except KeyboardInterrupt: pass
finally:
    server.server_close();fixture.doCleanups()
