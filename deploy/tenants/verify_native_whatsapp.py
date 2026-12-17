#!/usr/bin/env python3
"""Preflight the tenant's managed or native Hermes WhatsApp policy and image."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
if __package__:
    from .tenant_profile import add_tenant_argument, load_profile
else:
    from tenant_profile import add_tenant_argument, load_profile

PYTHON = '/opt/tenant-venv/bin/python3'
FLAGS = ('DOERS_WHATSAPP_ACCESS_MANAGED', 'DOERS_WHATSAPP_NATIVE_PRIVATE')
IMAGE_BRIDGE = '/opt/hermes/scripts/whatsapp-bridge/bridge.js'
CONFIG_FILES = ('config/runtime.env', 'home/.env', 'home/config.yaml')
POLICY_ENV_KEYS = frozenset((*FLAGS, 'WHATSAPP_DM_POLICY', 'WHATSAPP_GROUP_POLICY',
    'WHATSAPP_ALLOW_ALL_USERS', 'GATEWAY_ALLOW_ALL_USERS', 'WHATSAPP_ALLOWED_USERS', 'WHATSAPP_ALLOW_FROM',
    'WHATSAPP_GROUP_ALLOWED_USERS', 'WHATSAPP_GROUP_ALLOW_FROM', 'WHATSAPP_REQUIRE_MENTION',
    'WHATSAPP_FREE_RESPONSE_CHATS',
    'WHATSAPP_MODE', 'WHATSAPP_FORWARD_OWNER_MESSAGES', 'WHATSAPP_ENABLED'))
ENV_ASSIGNMENT = re.compile(r'^\s*(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*(.*)$')
TRUE_VALUES = ('1', 'true', 'yes', 'on')
FALSE_VALUES = ('0', 'false', 'no', 'off')
PHONE = re.compile(r'\+?[1-9][0-9]{7,14}')
GROUP = re.compile(r'[0-9]+(?:-[0-9]+)?@g\.us')
COMPOSIO_KEY_ENV = 'DOERS_COMPOSIO_API_KEY'
COMPOSIO_KEY_HEADER = 'x-api-key'
COMPOSIO_KEY_PLACEHOLDER = '${' + COMPOSIO_KEY_ENV + '}'
COMPOSIO_URL_MAX_BYTES = 2048
COMPOSIO_SESSION_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}')
COMPOSIO_HOST = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+composio\.dev')
ENV_HEADER = re.compile(r'(?:(?:Bearer|Basic)[ \t]+)?\$\{[A-Za-z_][A-Za-z0-9_]*\}', re.IGNORECASE)
CREDENTIAL_HEADER = re.compile(r'auth|token|secret|cookie|(?:^|[-_])key(?:$|[-_])', re.IGNORECASE)

# The operator supplies this probe rather than trusting the candidate's own tests.
PROBE = '''
from pathlib import Path
from threading import RLock
from unittest.mock import Mock

from backend.whatsapp_access_broker import AccessController, GUSTAVO_ORG

controller = AccessController.__new__(AccessController)
controller.store = Mock(scope=(GUSTAVO_ORG, "fixture", "default"), lock=RLock())
controller.runtime_ready = Mock(return_value=True)
controller.private_agent_access = Mock(return_value=True)
controller.calendar_actors = {"fixture-person": "fixture-owner"}
controller.cron_people = frozenset()
controller.store.db.execute.return_value.fetchone.return_value = ("fixture-person",)
controller.store.decide.return_value = {"role": "admin", "epoch": 1, "person_id": "fixture-person"}
controller.store.ticket.return_value = "fixture-ticket"
controller.shared_tool_request = Mock(return_value={"tools": ["clickup_list_workspaces"]})
chat = "123456789@s.whatsapp.net"
identity = {"chat_id": chat, "sender_id": chat}
for message in ("Cria uma tarefa pra amanhã", "Cria uma tarefa nessa lista", "Cancele as rotinas", ""):
    result = controller.native_private_request("whatsapp_native_ingress", dict(identity, text=message))
    assert result.get("allowed") is True, "ordinary private request is not routed natively"
inventory = controller.native_private_request(
    "whatsapp_native_read_tools", dict(identity, preferred_toolkit="clickup")
)
assert {"clickup_prepare_task", "clickup_prepare_task_update"} <= set(inventory["tools"]), "ClickUp writes are missing"
assert inventory.get("cron_allowed") is True, "native cron is not authorized for the owner"
cron_inventory = controller.native_private_request("whatsapp_native_cron_read_tools", identity)
assert cron_inventory == {"tools": ["clickup_list_workspaces"]}, "connected reads are missing from cron"
assert controller.native_private_request(
    "whatsapp_native_cron_manage", dict(identity, action="create")
) == {"allowed": True}, "native cron mutations are not owner-authorized"
ticket = controller.native_private_request("whatsapp_native_cron_ticket", dict(identity, kind="message"))
assert ticket == {"ticket": "fixture-ticket"}, "scheduled owner delivery is not authorized"

root = Path("/opt/hermes")
bridge = (root / "scripts/whatsapp-bridge/bridge.js").read_text()
private_route = bridge.split("let doersPrivateRoute = null;", 1)[1].split("if (!doersPrivateRoute)", 1)[0]
assert "whatsapp_native_ingress" in private_route and "voiceNote" not in private_route, "audio is excluded"
assert "event.doersNativePrivate = true" in bridge, "authorized route marker is missing"
runner = (root / "gateway/run_turn_runner.py").read_text()
assert "toolsets(ctx.source, ctx.message, native_tools)" in runner, "native Hermes tools are replaced or absent"
assert "DOERS_WHATSAPP_CODEX_REASONING_EFFORT" not in runner, "Doers still overrides native reasoning"
assert "CONNECTOR_PROMPT" not in runner and "Agora em São Paulo" not in runner, "Doers still injects behavior"
scheduler = (root / "cron/scheduler_delivery.py").read_text()
assert "with cron_delivery_route(job, t.platform_name, t.chat_id):" in scheduler, "cron delivery route is not fenced"
cron_runtime = (root / "cron/scheduler.py").read_text()
assert "enter_cron_job(self._doers_cron_job)" in cron_runtime, "cron owner scope is missing"
assert "cron_toolsets(job, _resolve_cron_enabled_toolsets(job, _cfg))" in cron_runtime, "cron connected reads are missing"
cron_tools = (root / "tools/cronjob_tools.py").read_text()
assert "args = cron_arguments(args)" in cron_tools, "native cron mutation guard is missing"
print("native_whatsapp_contract_verified")
'''

NATIVE_PROBE = r'''
import os
from pathlib import Path
import subprocess
import tempfile

bridge = Path("/opt/hermes/scripts/whatsapp-bridge/bridge.js")
node = "/opt/tools/node/bin/node"
assert bridge.is_file() and bridge.resolve() == bridge
source = bridge.read_text()
if "doersAuthorize" in source:
    assert "const doersManaged = () => process.env.DOERS_WHATSAPP_ACCESS_MANAGED === '1';" in source
    assert "async function doersAuthorize(chatId, kind) {\n  if (!doersManaged()) return;" in source
subprocess.run([node, "--check", str(bridge)], check=True)
subprocess.run([node, "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import {matchesAllowedSender, matchesInboundWhatsAppGroup, parseAllowedUsers}
  from 'file:///opt/hermes/scripts/whatsapp-bridge/allowlist.js';
const sessionDir = '/tmp/doers-whatsapp-nonexistent-fixture';
const sender = '15550100001@s.whatsapp.net';
const allowedUsers = parseAllowedUsers('15550100001');
assert.equal(matchesAllowedSender(sender, '', allowedUsers, sessionDir), true);
assert.equal(matchesAllowedSender('15550100002@s.whatsapp.net', '', allowedUsers, sessionDir), false);
const chatId = '123456@g.us';
const group = {chatId, groupPolicy: 'allowlist', groupAllowedUsers: parseAllowedUsers(chatId), sessionDir};
assert.equal(matchesInboundWhatsAppGroup(group), true);
assert.equal(matchesInboundWhatsAppGroup({...group, chatId: '999999@g.us'}), false);
assert.equal(matchesInboundWhatsAppGroup({...group, groupPolicy: 'disabled'}), false);
"""], check=True)

with tempfile.TemporaryDirectory(prefix="native-whatsapp-preflight-") as directory:
    home = Path(directory)
    os.environ.update(HOME=directory, HERMES_HOME=directory, HERMES_WRITE_SAFE_ROOT=directory,
                      WHATSAPP_ALLOW_ALL_USERS="true", WHATSAPP_MODE="bot")
    from gateway.config import PlatformConfig
    from plugins.platforms.whatsapp.adapter import WhatsAppAdapter

    session = home / "whatsapp/session"
    session.mkdir(parents=True)
    (session / "creds.json").write_text("{}")
    adapter = WhatsAppAdapter(PlatformConfig(enabled=True, extra={
        "session_path": str(session), "bridge_script": str(bridge), "bridge_port": 3000,
        "dm_policy": "allowlist", "allow_from": ["15550100001"], "group_policy": "allowlist",
        "group_allow_from": ["123456@g.us"], "require_mention": True,
    }))
    assert Path(adapter._bridge_script) == bridge
    assert adapter._preflight() and adapter._bridge_process is None
    env = adapter._bridge_env()
    assert env["WHATSAPP_ALLOWED_USERS"] == "15550100001"
    assert env["WHATSAPP_GROUP_ALLOWED_USERS"] == "123456@g.us"
    assert env["WHATSAPP_DM_POLICY"] == env["WHATSAPP_GROUP_POLICY"] == "allowlist"
    allowed = "15550100001@s.whatsapp.net"
    outsider = "15550100002@s.whatsapp.net"
    dm = {"chatId": allowed, "senderId": allowed, "body": "fixture", "isGroup": False}
    assert adapter._should_process_message(dm)
    assert not adapter._should_process_message(dict(dm, chatId=outsider, senderId=outsider))
    group = dict(dm, chatId="123456@g.us", senderId=outsider, isGroup=True, botIds=["fixture-bot@lid"])
    assert not adapter._should_process_message(group)
    assert adapter._should_process_message(dict(group, mentionedIds=["fixture-bot@lid"]))
    assert not adapter._should_process_message(dict(group, chatId="999999@g.us", mentionedIds=["fixture-bot@lid"]))
print("native_whatsapp_contract_verified")
'''


def _read_selected_env(raw, keys, *, presence_only=False):
    values = {}
    lines = iter(raw.split('\n'))
    for line in lines:
        header = ENV_ASSIGNMENT.fullmatch(line.removesuffix('\r'))
        if not header:
            continue
        key, assignment = header.groups()
        if not assignment.startswith('='):
            if key in keys:
                raise ValueError(f'invalid {key} assignment')
            continue
        value = assignment[1:]
        stripped = value.lstrip(' \t')
        if stripped.startswith(('"', "'")):
            # Consume quoted values even for unrelated keys, so text inside a
            # multiline credential cannot be mistaken for a policy assignment.
            value = stripped
            quote = value[0]
            quoted = re.compile(rf"{quote}((?:[^\\{quote}]|\\.)*){quote}(.*)", re.DOTALL)
            while not (parsed := quoted.fullmatch(value)):
                line = next(lines, None)
                if line is None:
                    raise ValueError('unterminated quoted environment value')
                value += '\n' + line.removesuffix('\r')
            value, tail = parsed.groups()
            if tail.strip(' \t') and not tail.lstrip(' \t').startswith('#'):
                raise ValueError('invalid quoted environment value')
        else:
            value = re.split(r'[ \t]+#', value, maxsplit=1)[0].strip(' \t')
        if key in keys:
            if key in values:
                raise ValueError(f'duplicate {key} assignment')
            if any(char in value for char in ('\n', '\r', '\x00', '\\', '$', '#', '"', "'")):
                raise ValueError(f'ambiguous {key} value')
            values[key] = bool(value) if presence_only else value
    return values


def read_policy_env(raw: str) -> dict:
    return _read_selected_env(raw, POLICY_ENV_KEYS)


def read_composio_key(raw):
    value = _read_selected_env(raw, (COMPOSIO_KEY_ENV,)).get(COMPOSIO_KEY_ENV)
    if value and not re.fullmatch(r'[A-Za-z0-9_-]{16,256}', value):
        raise ValueError('invalid Composio API key assignment')
    return value or None


def composio_url_host(url):
    if (isinstance(url, str) and len(url) <= COMPOSIO_URL_MAX_BYTES and url.isascii()
            and re.fullmatch(r'[^\x00-\x20\x7f\\#{}]+', url)):
        try:
            parsed = urlsplit(url)
            host = parsed.hostname
            if (parsed.scheme == 'https' and host and COMPOSIO_HOST.fullmatch(host)
                    and len(host) <= 253 and '@' not in parsed.netloc
                    and (parsed.port is not None or ':' not in parsed.netloc)):
                return host
        except ValueError:
            pass
    raise ValueError('invalid Composio MCP URL')


def parse_yaml(raw: str) -> dict:
    try:
        import yaml
    except ImportError:
        raise ValueError('PyYAML is required to verify native WhatsApp') from None

    class UniqueKeysLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            self.flatten_mapping(node)
            seen = set()
            for key_node, _ in node.value:
                key = self.construct_object(key_node, deep=deep)
                if key in seen:
                    raise ValueError('duplicate YAML key')
                seen.add(key)
            return super().construct_mapping(node, deep=deep)

    try:
        config = yaml.load(raw, Loader=UniqueKeysLoader)
    except (yaml.YAMLError, ValueError, TypeError, RecursionError):
        raise ValueError('invalid YAML or duplicate YAML key') from None
    if not isinstance(config, dict):
        raise ValueError('expected a YAML mapping')
    return config


def _yaml_mapping(parent, name):
    value = parent.get(name, {})
    if not isinstance(value, dict):
        raise ValueError('invalid WhatsApp YAML mapping')
    return value


def _identity_list(value, pattern):
    if isinstance(value, str):
        value = [part.strip() for part in value.split(',')] if value else []
    if not isinstance(value, list) or any(not isinstance(item, str) or not pattern.fullmatch(item) for item in value):
        raise ValueError('invalid WhatsApp allowlist')
    identities = frozenset(item.removeprefix('+') for item in value)
    if len(identities) != len(value):
        raise ValueError('duplicate identity in WhatsApp allowlist')
    return identities


def _env_bool(env, key):
    value = env.get(key)
    if value is None:
        return None
    if value.lower() not in (*TRUE_VALUES, *FALSE_VALUES):
        raise ValueError(f'invalid {key} value')
    return value.lower() in TRUE_VALUES


def mcp_servers(config):
    servers = config.get('mcp_servers')
    if servers is None:
        return {}
    if not isinstance(servers, dict):
        raise ValueError('invalid MCP server mapping')
    return servers


def stdio_servers(config):
    return {
        name: server for name, server in mcp_servers(config).items()
        if isinstance(server, dict) and ('command' in server or server.get('transport') == 'stdio'
                                        or server.get('type') == 'stdio')
    }


def validate_native_mcp(config, runtime_raw, original_config=None):
    servers = mcp_servers(config)
    stdio = stdio_servers(config)
    if original_config is not None:
        original_stdio = stdio_servers(original_config)
        if any(original_stdio.get(name) != server for name, server in stdio.items()):
            raise ValueError('new or changed stdio MCP server')

    for server in servers.values():
        if not isinstance(server, dict):
            raise ValueError('invalid MCP server configuration')
        headers = server.get('headers', {})
        if not isinstance(headers, dict):
            raise ValueError('invalid MCP headers')
        for name, value in headers.items():
            if not isinstance(name, str) or not isinstance(value, str):
                raise ValueError('invalid MCP header')
            if CREDENTIAL_HEADER.search(name) and not ENV_HEADER.fullmatch(value):
                raise ValueError('literal MCP credential header')

    if 'composio' not in servers:
        return
    composio = servers['composio']
    if (composio.get('enabled', True) is not True or 'composio' in stdio
            or composio.get('headers') != {COMPOSIO_KEY_HEADER: COMPOSIO_KEY_PLACEHOLDER}):
        raise ValueError('invalid Composio MCP server or headers')
    composio_url_host(composio.get('url'))
    tools = _yaml_mapping(composio, 'tools').get('include')
    if not isinstance(tools, list) or not tools or any(not isinstance(tool, str) or not tool.strip() for tool in tools):
        raise ValueError('missing Composio MCP tool filter')
    toolsets = _yaml_mapping(config, 'platform_toolsets').get('whatsapp')
    if (not isinstance(toolsets, list) or 'mcp-composio' not in toolsets or 'no_mcp' in toolsets
            or 'mcp-composio' in servers):
        raise ValueError('WhatsApp does not include the Composio MCP toolset')
    if not _read_selected_env(runtime_raw, (COMPOSIO_KEY_ENV,), presence_only=True).get(COMPOSIO_KEY_ENV):
        raise ValueError('DOERS_COMPOSIO_API_KEY is missing from runtime.env')


def validate_native(runtime_env, home_env, config):
    if any(runtime_env.get(key) != home_env.get(key) for key in POLICY_ENV_KEYS):
        raise ValueError('WhatsApp policy differs between runtime.env and home/.env')
    if runtime_env.get(FLAGS[0]) != '0' or runtime_env.get(FLAGS[1], '0') != '0':
        raise ValueError('native WhatsApp requires the Doers overlay and private route disabled')

    platform = _yaml_mapping(_yaml_mapping(config, 'platforms'), 'whatsapp')
    extra = _yaml_mapping(platform, 'extra')
    root = _yaml_mapping(config, 'whatsapp')
    gateway_platforms = _yaml_mapping(_yaml_mapping(config, 'gateway'), 'platforms')
    if gateway_platforms.get('whatsapp'):
        raise ValueError('unexpected gateway WhatsApp override')
    group_policy = extra.get('group_policy')
    if extra.get('dm_policy') != 'allowlist' or group_policy not in ('allowlist', 'disabled'):
        raise ValueError('native WhatsApp requires closed DM and group policies')
    if extra.get('bridge_script') != IMAGE_BRIDGE:
        raise ValueError('native WhatsApp requires the image bridge')
    dm_list = _identity_list(extra.get('allow_from'), PHONE)
    group_list = _identity_list(extra.get('group_allow_from', []), GROUP)
    if not dm_list:
        raise ValueError('native WhatsApp requires a nonempty DM allowlist')

    mode = runtime_env.get('WHATSAPP_MODE')
    mention = _env_bool(runtime_env, 'WHATSAPP_REQUIRE_MENTION')
    allow_all = _env_bool(runtime_env, 'WHATSAPP_ALLOW_ALL_USERS')
    global_allow_all = _env_bool(runtime_env, 'GATEWAY_ALLOW_ALL_USERS')
    if global_allow_all and not allow_all:
        raise ValueError('global gateway allow-all conflicts with WhatsApp allow-all')
    if mode not in (None, 'bot', 'self-chat'):
        raise ValueError('invalid WHATSAPP_MODE value')
    _env_bool(runtime_env, 'WHATSAPP_FORWARD_OWNER_MESSAGES')
    _env_bool(runtime_env, 'WHATSAPP_ENABLED')

    for key, expected in (('WHATSAPP_DM_POLICY', 'allowlist'), ('WHATSAPP_GROUP_POLICY', group_policy)):
        if runtime_env.get(key, expected) != expected:
            raise ValueError('WhatsApp policies differ between environment and YAML')
    for key, expected, pattern in (
        ('WHATSAPP_ALLOWED_USERS', dm_list, PHONE), ('WHATSAPP_ALLOW_FROM', dm_list, PHONE),
        ('WHATSAPP_GROUP_ALLOWED_USERS', group_list, GROUP), ('WHATSAPP_GROUP_ALLOW_FROM', group_list, GROUP),
    ):
        if key in runtime_env and _identity_list(runtime_env[key], pattern) != expected:
            raise ValueError('WhatsApp allowlists differ between environment and YAML')

    for block in (platform, extra, root):
        for key, expected in (('dm_policy', 'allowlist'), ('group_policy', group_policy),
                              ('bridge_script', IMAGE_BRIDGE)):
            if block.get(key, expected) != expected:
                raise ValueError('inconsistent WhatsApp YAML policy')
        if 'mode' in block and (block['mode'] not in ('bot', 'self-chat') or mode not in (None, block['mode'])):
            raise ValueError('inconsistent WhatsApp mode')
        if 'require_mention' in block and block['require_mention'] is not True:
            raise ValueError('native WhatsApp groups require mention')
        if allow_all is not None and block.get('allow_all_users', allow_all) is not allow_all:
            raise ValueError('WhatsApp allow-all differs between environment and YAML')
        if (block.get('free_response_chats') not in (None, '', []) or block.get('channel_overrides')):
            raise ValueError('native WhatsApp groups cannot bypass mention')
        for key, expected, pattern in (
            ('allow_from', dm_list, PHONE), ('allowFrom', dm_list, PHONE), ('allowed_users', dm_list, PHONE),
            ('group_allow_from', group_list, GROUP), ('groupAllowFrom', group_list, GROUP),
            ('group_allowed_users', group_list, GROUP),
        ):
            if key in block and _identity_list(block[key], pattern) != expected:
                raise ValueError('inconsistent WhatsApp YAML allowlists')
    if mention is False or runtime_env.get('WHATSAPP_FREE_RESPONSE_CHATS', ''):
        raise ValueError('native WhatsApp groups require mention')


def verify(image, profile, *, config_root=None):
    root = profile.root if config_root is None else Path(config_root)
    runtime_path, home_path, config_path = (root / filename for filename in CONFIG_FILES)
    runtime_raw = runtime_path.read_text(encoding='utf-8')
    # The legacy route only inspected its two flags in the runtime env.
    flags = _read_selected_env(runtime_raw, FLAGS)
    managed = flags.get(FLAGS[0]) == '1'
    if managed:
        if flags.get(FLAGS[1]) != '1':
            raise ValueError(f'{FLAGS[1]} must be enabled')
    else:
        config = parse_yaml(config_path.read_text(encoding='utf-8'))
        validate_native(read_policy_env(runtime_raw), read_policy_env(home_path.read_text(encoding='utf-8')), config)
        original = None
        if root != profile.root and stdio_servers(config):
            original = parse_yaml((profile.root / 'home/config.yaml').read_text(encoding='utf-8'))
        validate_native_mcp(config, runtime_raw, original)

    if image is None:
        compose_env = (profile.root / 'config/compose.env').read_text(encoding='utf-8')
        image = _read_selected_env(compose_env, ('TENANT_IMAGE',)).get('TENANT_IMAGE', '')
    if not re.fullmatch(rf'(?:{re.escape(profile.container)}:[A-Za-z0-9_.-]+|sha256:[a-f0-9]{{64}})', image):
        raise ValueError('unexpected tenant runtime image reference')
    # Both probes run the locally inspected image ID with no tenant files,
    # environment, or network. Candidate output stays private on all paths.
    image_id = subprocess.check_output(
        ['docker', 'image', 'inspect', '--format', '{{.Id}}', image],
        text=True, stderr=subprocess.PIPE, timeout=12,
    ).strip()
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', image_id):
        raise ValueError('unexpected image ID')
    probe = PROBE if managed else NATIVE_PROBE
    environment = ['--env', f'{FLAGS[1]}={int(managed)}']
    if not managed:
        environment.extend(('--env', f'{FLAGS[0]}=0'))
    subprocess.run([
        'docker', 'run', '--rm', '--pull', 'never', '--no-healthcheck', '--network', 'none', '--read-only',
        '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
        '--memory', '256m', '--cpus', '0.5', '--pids-limit', '64',
        '--user', f'{profile.uid}:{profile.gid}', '--workdir', '/opt/platform',
        '--tmpfs', '/tmp:size=32m,mode=1777', *environment,
        '--entrypoint', PYTHON, image_id, '-B', '-S', '-c', probe,
    ], check=True, capture_output=True, timeout=40)


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        super().error('invalid preflight arguments')


def main(argv=None):
    parser = _ArgumentParser(prog='verify_native_whatsapp.py', description=__doc__)
    add_tenant_argument(parser)
    parser.add_argument('--image', help='Candidate image; default is the configured tenant runtime')
    parser.add_argument('--config-root', type=Path, help='Read the three policy files from this directory')
    args = parser.parse_args(argv)
    try:
        profile = load_profile(args.tenant)
    except (OSError, ValueError):
        parser.exit(1, 'Unknown or invalid tenant profile.\n')
    try:
        verify(args.image, profile, config_root=args.config_root)
    except subprocess.CalledProcessError:
        parser.exit(1, 'Tenant native WhatsApp image did not pass preflight.\n')
    except subprocess.TimeoutExpired:
        parser.exit(1, 'Tenant native WhatsApp image preflight timed out.\n')
    except (OSError, UnicodeError):
        parser.exit(1, 'Unable to read WhatsApp preflight files or run Docker.\n')
    except ValueError as exc:
        parser.exit(1, f'Tenant native WhatsApp preflight failed: {exc}\n')
    print('native_whatsapp_contract_verified')


if __name__ == '__main__':
    main()
