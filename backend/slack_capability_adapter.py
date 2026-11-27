"""Fail-closed bridge from the shared integration contract to Slack ingress."""
import re
from uuid import UUID

from backend import integration_capabilities as access


SLACK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z')


def _uuid(value):
    try:
        result = str(UUID(value))
        if result != value:
            raise ValueError()
        return result
    except (ValueError, TypeError, AttributeError):
        raise ValueError('Invalid Slack executor identity') from None


class SlackCapabilityAdapter:
    """Authorize only an enabled executor bound to the same hosted Slack account.

    ``account_ref`` is the opaque reference returned by the capability contract.
    It must be recorded only after the native executor identity and Slack team were
    verified out of band. A connected Composio account is not enough on its own.
    """

    def __init__(self, resolve_client, authorize_actor, executors=()):
        if (not callable(resolve_client) or not callable(authorize_actor)
                or not isinstance(executors, list) or len(executors) > 64):
            raise ValueError('Invalid Slack capability adapter')
        self.resolve_client, self.authorize_actor = resolve_client, authorize_actor
        self.executors = {}
        for item in executors:
            if not isinstance(item, dict) or set(item) != {
                    'organization_id', 'agent_id', 'actor_id', 'profile_id',
                    'team_id', 'account_ref', 'enabled'}:
                raise ValueError('Invalid Slack capability executor')
            organization = _uuid(item['organization_id'])
            agent = _uuid(item['agent_id'])
            actor = _uuid(item['actor_id'])
            profile, team, account_ref, enabled = (
                item['profile_id'], item['team_id'], item['account_ref'], item['enabled'])
            if (not isinstance(profile, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile)
                    or not isinstance(team, str) or not SLACK_ID.fullmatch(team)
                    or not isinstance(account_ref, str) or not access.ACCOUNT_REF.fullmatch(account_ref)
                    or type(enabled) is not bool):
                raise ValueError('Invalid Slack capability executor')
            key = (organization, agent, actor, profile, team)
            if key in self.executors:
                raise ValueError('Slack capability executor is bound more than once')
            self.executors[key] = {'account_ref': account_ref, 'enabled': enabled}

    def authorize_slack_team_channel(self, *, organization_id, agent_id, actor_id,
                                     profile_id, team_id, channel_id, slack_user_id,
                                     operation):
        """Return a boolean so ingress can revoke safely on every recheck."""
        if (operation != 'receive_and_reply' or not isinstance(channel_id, str)
                or not SLACK_ID.fullmatch(channel_id) or not isinstance(slack_user_id, str)
                or not SLACK_ID.fullmatch(slack_user_id)):
            return False
        executor = self.executors.get(
            (organization_id, agent_id, actor_id, profile_id, team_id))
        if not executor or executor['enabled'] is not True:
            return False
        try:
            actor_allowed = self.authorize_actor(
                organization_id=organization_id, agent_id=agent_id,
                actor_id=actor_id, profile_id=profile_id, team_id=team_id,
                channel_id=channel_id, slack_user_id=slack_user_id,
                account_ref=executor['account_ref'])
            if actor_allowed is not True:
                return False
            client = self.resolve_client(organization_id, agent_id)
            if client is None:
                return False
            value = client.request(
                access.CAPABILITY_OPERATION, organization_id, agent_id,
                profile_id=profile_id, actor_id=actor_id,
                context=access.SLACK_CONTEXT, integration_id='slack')
            capability = access.checked_capability(
                value, (organization_id, agent_id, profile_id),
                'slack', access.SLACK_CONTEXT)
        except Exception:
            return False
        return (capability['account']['state'] == 'connected'
                and capability['account']['ref'] == executor['account_ref']
                and any(action['id'] == access.SLACK_RECEIVE_AND_REPLY
                        for action in capability['actions']))
