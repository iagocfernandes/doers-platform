"""Current access of the person behind background work.

Panel requests carry a session and are checked there. Work that starts later (scheduled,
queued, or a tool used during an answer) has no session, so Office asks here. Office has no
internet access by design: it asks the provider service, which already talks to Supabase.
"""
import re
import time

from backend.operations import BrokerError, OperationClient

OPERATION = 'member_access'
CREDENTIAL = re.compile(r'[A-Za-z0-9_-]{43}\Z')
CREDENTIAL_ENV = 'DOERS_MEMBER_ACCESS_CREDENTIAL'
OPERATORS = ('owner', 'operator')
ROLES = (*OPERATORS, 'viewer', 'none')
REVOKED = 'member_access_revoked'
UNAVAILABLE = 'member_access_unavailable'
RETRY_SECONDS = 10


class MemberAccessClient(OperationClient):
    # The connected-tool client waits 3 seconds in all.
    operation_timeouts = {OPERATION: 2.5}


class OfficeMemberAccess:
    """Answers are never cached: a removal must count for the very next step."""
    def __init__(self, client, clock=time.monotonic):
        self.client, self.clock, self.retry_at = client, clock, {}

    def role(self, organization, agent, actor):
        # Only failures are remembered, so an outage does not hold every queued run in turn.
        # One agent without access configured must not stop the others.
        binding = (organization, agent)
        if self.clock() < self.retry_at.get(binding, 0):
            raise BrokerError(UNAVAILABLE)
        try:
            data = self.client.request(OPERATION, organization, agent, actor_id=actor)
            expected = {'organization_id': organization, 'agent_id': agent, 'actor_id': actor}
            if any(data.get(key) != value for key, value in expected.items()) or data.get('role') not in ROLES:
                raise ValueError('Unexpected access answer')
            return data['role']
        except (BrokerError, ValueError, AttributeError, TypeError):
            self.retry_at[binding] = self.clock() + RETRY_SECONDS
            raise BrokerError(UNAVAILABLE) from None
