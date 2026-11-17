"""Identity-free tenant WhatsApp defaults; never imports credentials or account data."""
from copy import deepcopy

DEFAULTS = dict(mode='bot', dm_policy='pairing', group_policy='disabled',
    require_mention=True, observe_unmentioned_groups=False, forward_owner_messages=False)
ENV_KEYS = dict(mode='WHATSAPP_MODE', dm_policy='WHATSAPP_DM_POLICY',
    group_policy='WHATSAPP_GROUP_POLICY', require_mention='WHATSAPP_REQUIRE_MENTION',
    forward_owner_messages='WHATSAPP_FORWARD_OWNER_MESSAGES',
    allow_from='WHATSAPP_ALLOWED_USERS', group_allow_from='WHATSAPP_GROUP_ALLOWED_USERS')


def whatsapp_defaults(config):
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
        if str(result.get(env_key, '')).strip():
            continue
        value = extra.get(key, channel.get(key, legacy.get(key, DEFAULTS.get(key))))
        if value is None:
            continue
        if isinstance(value, bool):
            value = str(value).lower()
        elif isinstance(value, list):
            value = ','.join(str(item) for item in value)
        result[env_key] = str(value)
    if result.get('WHATSAPP_MODE') not in ('bot', 'self-chat'):
        raise ValueError('invalid_whatsapp_mode')
    return result
