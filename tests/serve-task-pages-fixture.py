"""Loopback-only disposable work registry for the real-editor browser acceptance."""
import json
import tempfile
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from backend.office_actions import OfficeActions
from backend.operations import BrokerError

ORG, AGENT, ACTOR = ['00000000-0000-4000-8000-' + suffix for suffix in ('000000000001', '000000000002', '000000000003')]
class NoRuntime:
    def request(self, *args, **kwargs):
        raise AssertionError('Browser fixture cannot call an agent')
with tempfile.TemporaryDirectory(prefix='doers-task-pages-') as temp:
    office = OfficeActions({'bindings': [{'organization_id': ORG, 'agent_id': AGENT, 'profiles': ['default']}]}, str(Path(temp)/'office.sqlite'), native=NoRuntime())
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(Path(__file__).resolve().parents[1]), **kwargs)
        def log_message(self, *args): pass
        def work(self):
            path=urlsplit(self.path).path
            if not path.startswith('/fixture-work'): return False
            suffix=path[len('/fixture-work'):].strip('/').split('/') if path!='/fixture-work' else []
            body=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0')))) if self.command!='GET' else None
            args={}
            if self.command=='GET':
                operation='get' if suffix else 'list'
                if suffix:args['work_id']=suffix[0]
            else:
                operation='execute' if len(suffix)>1 else 'update' if suffix else 'create'
                args['body']=body
                if suffix:args['work_id']=suffix[0]
            try:
                result=office.request('office_work_'+operation,ORG,AGENT,actor_id=ACTOR,**args);status=200
            except BrokerError as error:
                result={'detail':{'code':error.code,'message':str(error)}};status=error.status
            raw=json.dumps(result).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return True
        def do_GET(self):
            if not self.work():super().do_GET()
        def do_POST(self):self.work()
        def do_PATCH(self):self.work()
    server=HTTPServer(('127.0.0.1',0),Handler)
    print(server.server_address[1],flush=True)
    try:server.serve_forever()
    finally:server.server_close();office.db.close()
