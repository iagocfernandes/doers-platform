"""Dedicated Unix ingress for the authenticated WhatsApp relay."""
from pathlib import Path
import os
import re
from contextlib import nullcontext
from threading import Lock, Thread

from backend.connected_actions import OPERATION as CONNECTED_ACTION
from backend.operations import BrokerError

WHATSAPP_PRIVATE = 'whatsapp_private'
TOOLS = 'integration_action_tools'
READ = 'integration_action_read'


def validate_whatsapp_read(operation, context, key, fields):
    if context != WHATSAPP_PRIVATE or operation not in (TOOLS, READ, CONNECTED_ACTION):
        raise BrokerError('integration_context_unsupported', 403)
    # The shape of `turn` is checked where it is used.
    expected = {TOOLS: set(), READ: {'tool_name', 'arguments'}, CONNECTED_ACTION: {'action', 'arguments', 'turn'}}[operation]
    if key is not None or set(fields) != expected or (operation == READ and (
            not isinstance(fields['tool_name'], str) or not isinstance(fields['arguments'], dict))):
        raise BrokerError('invalid_change', 400)


class WhatsAppReadIngress:
    def __init__(self, guided, owner_membership):
        if not callable(owner_membership):
            raise ValueError('Dedicated WhatsApp relay requires an owner membership authority')
        self.guided, self.owner_membership = guided, owner_membership

    def request(self, operation, organization_id, agent_id, actor_id, profile_id, context,
                idempotency_key=None, **fields):
        validate_whatsapp_read(operation, context, idempotency_key, fields)
        if self.owner_membership(organization_id, agent_id, actor_id) is not True:
            raise BrokerError('integration_access_denied', 403)
        return self.guided.whatsapp_request(operation, organization_id, agent_id, actor_id=actor_id,
                                            profile_id=profile_id, context=context, **fields)


def relay_settings(environ, general_path, general_uid):
    path = environ.get('DOERS_WHATSAPP_RELAY_SOCKET', '')
    uid = environ.get('DOERS_WHATSAPP_RELAY_UID', '')
    if not path and not uid:
        return None
    path = Path(path)
    if (not path.is_absolute() or path.parent != general_path.parent or path == general_path
            or len(os.fsencode(path)) > 107 or path.is_symlink() or '..' in path.parts
            or not re.fullmatch(r'[1-9][0-9]{0,9}', uid)
            or int(uid) > 2**31 - 1 or int(uid) in {general_uid, os.getuid()}):
        raise ValueError('Invalid dedicated WhatsApp relay socket or UID')
    return path, int(uid)


def serve_guided(guided, general_path, general_uid, relay, owner_membership=None):
    from backend.broker import broker_listener, serve, stop_when_asked

    if relay is None:
        return serve(guided, str(general_path), general_uid, container=True)
    relay_path, relay_uid = relay
    # One shared authority and SQLite store. Serialize the two dispatch paths
    # just as the existing single listener serialized panel calls.
    lock = Lock()

    class Serialized:
        free_operations = frozenset((CONNECTED_ACTION,))

        def __init__(self, endpoint):
            self.endpoint = endpoint

        def request(self, **request):
            with nullcontext() if request.get('operation') in self.free_operations else lock:
                return self.endpoint.request(**request)

    with (broker_listener(Serialized(guided), general_path, general_uid) as general,
          broker_listener(Serialized(WhatsAppReadIngress(guided, owner_membership)), relay_path, relay_uid,
                          whatsapp_relay=True) as private):
        worker = Thread(target=private.serve_forever, name='whatsapp-relay-broker', daemon=True)
        worker.start()
        stop_when_asked(general)
        try:
            general.serve_forever()
        finally:
            general.leave()
            private.shutdown()
            worker.join()
            private.leave()
