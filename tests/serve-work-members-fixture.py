"""Loopback-only disposable work registry for the real-editor browser acceptance."""
import json
import tempfile
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from backend.office_actions import OfficeActions
from backend.operations import BrokerError

ORG, AGENT, ACTOR = ['00000000-0000-4000-8000-' + suffix for suffix in ('000000000001', '000000000002', '000000000003')]
DIEGO = '00000000-0000-4000-8000-000000000004'
VIEWER = '00000000-0000-4000-8000-000000000005'
MEMBERS = [{'id': ACTOR, 'name': 'Iago', 'role': 'owner'}, {'id': DIEGO, 'name': 'Diego', 'role': 'operator'}, {'id': VIEWER, 'name': 'Visitante', 'role': 'viewer'}]
class NoRuntime:
    def request(self, *args, **kwargs):
        raise AssertionError('Browser fixture cannot call an agent')
with tempfile.TemporaryDirectory(prefix='doers-task-pages-') as temp:
    office = OfficeActions({'bindings': [{'organization_id': ORG, 'agent_id': AGENT, 'profiles': ['default', 'writer']}]}, str(Path(temp)/'office.sqlite'), native=NoRuntime())
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(Path(__file__).resolve().parents[1]), **kwargs)
        def log_message(self, *args): pass
        def work(self):
            path=urlsplit(self.path).path
            if not path.startswith('/fixture-work'): return False
            suffix=path[len('/fixture-work'):].strip('/').split('/') if path!='/fixture-work' else []
            if suffix == ['members'] and self.command == 'GET':
                raw=json.dumps({'members': MEMBERS}).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return True
            body=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0')))) if self.command!='GET' else None
            args={}
            if self.command=='GET':
                operation='get' if suffix else 'list'
                if suffix:args['work_id']=suffix[0]
            else:
                operation='execute' if len(suffix)>1 else 'update' if suffix else 'create'
                args['body']=body
                if suffix:args['work_id']=suffix[0]
            if suffix and suffix[0] in ('projects', 'properties', 'views'):
                operation=suffix[0] + ('_update' if len(suffix)>1 else '_create')
                args={'body':body}
                if len(suffix)>1: args['entity_id']=suffix[1]
            if operation in ('create', 'update') and 'assignee_user_id' in body:
                args['assignee_user_ids']=[member['id'] for member in MEMBERS]
            try:
                result=office.request('office_work_'+operation,ORG,AGENT,actor_id=self.headers.get('X-Fixture-Actor', ACTOR),**args);status=200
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
