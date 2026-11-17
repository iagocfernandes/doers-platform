"""Identity-free tenant WhatsApp defaults; never imports credentials or account data."""
from copy import deepcopy

DEFAULTS = dict(mode='bot', dm_policy='open', group_policy='open',
    require_mention=True, observe_unmentioned_groups=True, forward_owner_messages=True)
ENV_KEYS = dict(mode='WHATSAPP_MODE', dm_policy='WHATSAPP_DM_POLICY',
    group_policy='WHATSAPP_GROUP_POLICY', require_mention='WHATSAPP_REQUIRE_MENTION',
    allow_all_users='WHATSAPP_ALLOW_ALL_USERS',
    forward_owner_messages='WHATSAPP_FORWARD_OWNER_MESSAGES',
    allow_from='WHATSAPP_ALLOWED_USERS', group_allow_from='WHATSAPP_GROUP_ALLOWED_USERS')


def whatsapp_defaults(config, environment=None):
    """Return a fresh config; explicit private choices and lists remain untouched."""
    result = deepcopy(config)
    channel = result.setdefault('platforms', {}).setdefault('whatsapp', {})
    legacy = result.setdefault('whatsapp', {})
    extra = channel.get('extra', {})
    for key, value in DEFAULTS.items():
        if key == 'mode':
            continue  # Native mode is env-only; do not invent a divergent YAML declaration.
        if key not in channel and key not in extra:
            channel[key] = deepcopy(legacy.get(key, value))
        # Native behavior settings also read the top-level whatsapp declaration.
        if key != 'mode':
            legacy.setdefault(key, deepcopy(extra.get(key, channel.get(key, value))))
    # An open bridge still requires an explicit wildcard. Preserve even an explicit
    # empty private list; never replace an organization's existing authorization.
    environment = environment or {}
    aliases = ('allow_from', 'allowFrom', 'allowed_users')
    configured_list = any(key in section for section in (channel, extra, legacy) for key in aliases)
    configured_env = any(key in environment for key in ('WHATSAPP_ALLOWED_USERS', 'WHATSAPP_ALLOW_FROM'))
    dm_policy = environment.get('WHATSAPP_DM_POLICY') or extra.get('dm_policy', channel.get('dm_policy'))
    if dm_policy == 'open' and not configured_list and not configured_env:
        channel['allow_from'] = ['*']
        legacy['allow_from'] = ['*']
    mode = extra.get('mode', channel.get('mode', legacy.get('mode', 'bot')))
    if mode not in ('bot', 'self-chat'):
        raise ValueError('invalid_whatsapp_mode')
    return result


def whatsapp_environment(config, environment):
    """Match native explicit-env precedence, using only this tenant's config."""
    result = dict(environment)
    channel = config.get('platforms', {}).get('whatsapp', {})
    extra = channel.get('extra', {})
    legacy = config.get('whatsapp', {})
    for key, env_key in ENV_KEYS.items():
        # Native lists use config-key presence (even []) before env; policies use env first.
        aliases = {'allow_from': ('allow_from', 'allowFrom'),
                   'group_allow_from': ('group_allow_from', 'groupAllowFrom')}.get(key, (key,))
        declared = next(((section, alias) for section in (extra, channel, legacy)
                         for alias in aliases if alias in section), None)
        config_list = key in ('allow_from', 'group_allow_from') and declared is not None
        if str(result.get(env_key, '')).strip() and not config_list:
            continue
        value = declared[0][declared[1]] if declared else DEFAULTS.get(key)
        if value is None:
            continue
        if isinstance(value, bool):
            value = str(value).lower()
        elif isinstance(value, list):
            value = ','.join(str(item) for item in value)
        result[env_key] = str(value)
    # Native Python intake needs its own explicit opt-in in addition to the bridge wildcard.
    if result.get('WHATSAPP_DM_POLICY') == 'open' and 'WHATSAPP_ALLOW_ALL_USERS' not in result:
        result['WHATSAPP_ALLOW_ALL_USERS'] = 'true'
    if result.get('WHATSAPP_MODE') not in ('bot', 'self-chat'):
        raise ValueError('invalid_whatsapp_mode')
    return result
