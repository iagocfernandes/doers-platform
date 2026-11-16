import http.client
import os
from pathlib import Path
for path in ('control/broker.sock','office/broker.sock','provider/provider.sock','integration/broker.sock'):
    assert (Path('/tenant/sockets')/path).is_socket(), path
conn=http.client.HTTPConnection('127.0.0.1',8642,timeout=3)
conn.request('GET','/p/default/v1/toolsets',headers={'Authorization':'Bearer '+os.environ['API_SERVER_KEY']})
response=conn.getresponse()
assert response.status==200, response.status
response.read()
