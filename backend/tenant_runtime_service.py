"""Tenant service launcher allowing the panel and the same tenant's private peers."""
from functools import partial
import importlib
import json
import os
from pathlib import Path
import socket
import socketserver
import struct
import sys
from backend.hermes import SourceError
from backend.operations import BrokerError, MAX_MESSAGE


def serve(broker,socket_path,peer_uid,server_class=socketserver.UnixStreamServer):
    from backend.broker import ROUTINE_TEXT, turns
    server_class,turn=turns(broker,server_class)
    allowed={peer_uid,os.getuid()}
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(12)
            _,uid,_=struct.unpack('3i',self.request.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            if uid not in allowed:return
            try:
                raw=self.rfile.readline(393217)
                if len(raw)>393216 or not raw.endswith(b'\n'):raise BrokerError('invalid_change',400)
                body=json.loads(raw)
                if not isinstance(body,dict):raise BrokerError('invalid_change',400)
                if body.get('operation') in ('calendar_access', 'calendar_events',
                                             'integration_read_tools', 'integration_read_execute',
                                             'whatsapp_agent_read_tools', 'whatsapp_agent_read_execute', 'whatsapp_google_write_execute', 'whatsapp_oauth',
                                             'whatsapp_active_integrations',
                                             'whatsapp_oauth_notice_rows', 'whatsapp_oauth_notice_status',
                                             'whatsapp_clickup_prepare_task', 'whatsapp_clickup_confirm_task',
                                             'whatsapp_clickup_native_write',
                                             'whatsapp_clickup_agenda_pair',
                                             'whatsapp_clickup_crm_workbook') and uid != os.getuid():
                    raise BrokerError('not_found', 404)
                if len(raw)>16384 and body.get('operation') not in ('office_work_create','office_work_update','office_channel_post','connected_action',*ROUTINE_TEXT):raise BrokerError('invalid_change',400)
                with turn(body.get('operation')):
                    result={'data':broker.request(**body)}
            except SourceError as exc:
                result={'error':{'code':exc.code,'status':getattr(exc,'status',503)}}
            except Exception:
                result={'error':{'code':'broker_unavailable','status':503}}
            encoded=json.dumps(result,separators=(',',':'),ensure_ascii=False).encode()
            if len(encoded)>MAX_MESSAGE-1:encoded=b'{"error":{"code":"response_too_large","status":503}}'
            self.wfile.write(encoded+b'\n')
    path=Path(socket_path)
    if path.exists():
        if not path.is_socket():raise ValueError('Socket path occupied')
        path.unlink()
    with server_class(str(path),Handler) as server:
        path.chmod(0o660)
        server.serve_forever()


class ProviderServer(socketserver.ThreadingUnixStreamServer):
    """Threaded like the host's provider service: a slow model list must not hold access checks."""
    daemon_threads=True


def main():
    name=sys.argv.pop(1)
    if name not in ('broker','office_actions','office_provider_service','tenant_integration_broker'):
        raise ValueError('Invalid tenant service')
    # Resolve imports first, then replace only this tenant process's bounded transport.
    module=importlib.import_module('backend.'+name)
    import backend.broker
    backend.broker.serve=serve
    module.serve=partial(serve,server_class=ProviderServer) if name=='office_provider_service' else serve
    module.main()

if __name__=='__main__':main()
