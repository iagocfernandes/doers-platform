"""Execute in the tenant as its normal non-root user; read-only, no pairing/inference."""
import argparse
import http.client
import json
import os
from pathlib import Path
import socket
import urllib.request

if __package__:
    from .tenant_profile import DEFAULT_TENANT, load_profile
else:
    from tenant_profile import DEFAULT_TENANT, load_profile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--tenant', choices=(DEFAULT_TENANT, 'doers'), default=DEFAULT_TENANT)
profile = load_profile(parser.parse_args().tenant)
migrated = profile.slug == 'doers'
assert os.geteuid()==profile.uid
for path in ('/srv/doers/steve','/srv/doers/platform/config/platform.env','/var/run/docker.sock','/root/.ssh'):
    assert not Path(path).exists(), path
assert Path('/proc/sys/net/ipv6/conf/all/disable_ipv6').read_text().strip()=='1'
for host,port in ((str(profile.subnet.network_address + 1),22),('172.16.1.1',4188),('169.254.169.254',80),('179.199.142.221',22)):
    with socket.socket() as client:
        client.settimeout(2)
        assert client.connect_ex((host,port))!=0, host
print('private/host/metadata IPv4 blocked; IPv6 disabled; DNS records',len(socket.getaddrinfo('example.com',443)))
with urllib.request.urlopen('https://example.com',timeout=10) as response:
    assert response.status==200
print('public HTTPS egress: verified')
processes=[]
for proc in Path('/proc').iterdir():
    if proc.name.isdigit():
        try:cmd=(proc/'cmdline').read_bytes()
        except OSError:continue
        assert b'/srv/doers/steve' not in cmd
        if not migrated:
            assert b'whatsapp-bridge/bridge.js' not in cmd
        processes.append(proc.name)
print('isolated process namespace:',len(processes),'processes')
conn=http.client.HTTPConnection('127.0.0.1',8642,timeout=3)
conn.request('GET','/p/default/v1/toolsets',headers={'Authorization':'Bearer invalid'})
response=conn.getresponse();assert response.status in (401,403);response.read();conn.close()
print('Hermes private API rejects foreign key')
if migrated:
    session = Path('/tenant/home/whatsapp/session')
    assert session.resolve() == session and (session / 'creds.json').is_file()
    assert not Path('/tenant/home/platforms/whatsapp/session').exists()
    print('Doers session isolated; verify the live connection through the broker')
    raise SystemExit(0)

from backend.provider_native import NativeProviderAdapter
adapter=NativeProviderAdapter(hermes_source='/opt/hermes',python_executable='/opt/tenant-venv/bin/python3')
result=adapter.status(dict(hermes_home='/tenant/home',hermes_root='/tenant/home',profile_id='default',home_mode='office_profile'))
assert result['status'] in ('not_configured','disconnected','inherited_pending')
print('provider own-home status:',result['status'],'scope:',result.get('credential_scope'))
assert not Path('/tenant/home/auth.json').exists()
assert not Path('/tenant/home/whatsapp/session').exists()
assert Path('/tenant/home/skills/i-have-adhd/SKILL.md').is_file()
assert 'independentemente do canal' in Path('/tenant/home/AGENTS.md').read_text()
print('fresh credentials/channels absent; permanent all-channel instructions installed')
