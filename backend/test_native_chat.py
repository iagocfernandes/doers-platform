import unittest

from backend.communication_transport import chat_error
from backend.tool_providers.base import ProviderContext, ProviderPermissionDenied, ProviderUnavailable
from backend.tool_providers.native_chat import NativeChatProvider


ORG = '00000000-0000-0000-0000-000000000001'
BINDING = '00000000-0000-0000-0000-000000000002'
CTX = ProviderContext(organization_id=ORG, actor_id=BINDING, agent_id=BINDING, profile_id='analyst', role='operator')


class FakeCommunicationClient:
    def __init__(self, result=None, error=None):
        self.result = result if result is not None else {'items': [], 'cursor': None}
        self.error = error
        self.calls = []

    def request(self, organization_id, actor, operation, *, revalidate=None, **args):
        self.calls.append((organization_id, actor, operation, revalidate, args))
        if self.error:
            raise self.error
        return self.result


class NativeChatProviderTests(unittest.TestCase):
    def test_agent_read_operations_keep_explicit_profile_and_map_pages(self):
        client = FakeCommunicationClient({
            'items': [{'id': 'c1'}], 'cursor': 'c2', 'revision': {'collection': 4},
        })
        provider = NativeChatProvider(client)

        page = provider.list_channels(CTX, cursor='c1', limit=10)

        self.assertEqual(page.items, [{'id': 'c1'}])
        self.assertEqual(page.next_cursor, 'c2')
        self.assertEqual(page.revision, {'collection': 4})
        organization, actor, operation, _, args = client.calls[-1]
        self.assertEqual(organization, ORG)
        self.assertEqual(actor, {
            'kind': 'hermes', 'binding_id': BINDING, 'profile_id': 'analyst', 'role': 'operator',
        })
        self.assertEqual(operation, 'chat_list_channels')
        self.assertEqual(args, {'cursor': 'c1', 'limit': 10})

    def test_messages_members_context_and_events_use_read_ports(self):
        client = FakeCommunicationClient({'items': [{'id': 'm1'}], 'cursor': 'next'})
        provider = NativeChatProvider(client)

        self.assertEqual(provider.read_messages(CTX, 'conversation-1', thread_id='root-1').items[0]['id'], 'm1')
        self.assertEqual(provider.members_list(CTX, 'conversation-1').next_cursor, 'next')
        self.assertEqual(provider.context(CTX)['items'][0]['id'], 'm1')
        self.assertEqual(provider.events(CTX, cursor='event-1')['items'][0]['id'], 'm1')

        self.assertEqual([call[2] for call in client.calls], [
            'chat_read_messages', 'chat_list_members', 'chat_context', 'chat_events',
        ])
        self.assertEqual(client.calls[0][4]['target'], {'conversation_id': 'conversation-1', 'thread_id': 'root-1'})
        self.assertEqual(client.calls[1][4]['target'], {'conversation_id': 'conversation-1'})
        self.assertEqual(client.calls[3][4], {'cursor': 'event-1'})

    def test_gate_transport_and_closed_action_are_typed_and_no_request_runs(self):
        client = FakeCommunicationClient(error=chat_error('module_disabled'))
        with self.assertRaises(ProviderUnavailable) as caught:
            NativeChatProvider(client).list_channels(CTX)
        self.assertEqual(caught.exception.code, 'module_disabled')

        client = FakeCommunicationClient(error=OSError('socket missing'))
        provider = NativeChatProvider(client)
        with self.assertRaises(ProviderUnavailable) as caught:
            provider.list_channels(CTX)
        self.assertEqual(caught.exception.code, 'transport_unavailable')

        client = FakeCommunicationClient(error=ProviderUnavailable('closed'))
        provider = NativeChatProvider(client)
        with self.assertRaises(ProviderUnavailable):
            provider.list_channels(CTX)

        client = FakeCommunicationClient(error=chat_error('resync_required'))
        with self.assertRaises(ProviderUnavailable) as caught:
            NativeChatProvider(client).list_channels(CTX)
        self.assertEqual(caught.exception.code, 'resync_required')

        with self.assertRaises(ProviderPermissionDenied):
            NativeChatProvider(FakeCommunicationClient(error=chat_error('not_found'))).list_channels(CTX)

        with self.assertRaises(ProviderUnavailable) as caught:
            provider.post_message(CTX, 'c1', 'não publicar', idempotency_key='key')
        self.assertEqual(caught.exception.code, 'revision_required')

    def test_missing_profile_cannot_fall_back_to_root(self):
        client = FakeCommunicationClient()
        provider = NativeChatProvider(client)
        with self.assertRaises(ProviderPermissionDenied):
            provider.list_channels({'organization_id': ORG, 'actor': {'kind': 'hermes', 'binding_id': BINDING}})
        self.assertEqual(client.calls, [])


if __name__ == '__main__':
    unittest.main()
