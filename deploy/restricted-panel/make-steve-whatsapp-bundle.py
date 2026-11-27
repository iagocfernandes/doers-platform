#!/usr/bin/env python3
"""Build the approved WhatsApp delta using only local Git and captured application code."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

REPO = Path(__file__).resolve().parents[2]
BASE = '0e4d3c0355fc90354cd6326d4286da0397ded86e'
SETTINGS = 'backend/integration_configuration_service.py'
SETTINGS_LIVE_SHA = 'a61681111eb537877e8d9af3ad7bf09a1a5522f8230ece846a51648d7428a351'
PANEL_TENANT = 'backend/tenant_integrations.py'
PANEL_TENANT_LIVE_SHA = 'a41e3fc3510f8adc5ed29ac29ee067fc960735297b00e81fbb1c703dbd9ad92a'
CATALOG_PREDECESSOR = {
    'tag': 'doers-platform:steve-archived-agent-catalog-60d5af6',
    'digest': 'sha256:d5067184cd21fc29ee23b0361b4847d31075324ce5c137becd7f12ebfbf850f5',
    'compose_sha256': '14dfb1e595ce48984f1a0374b317dbd324f120f6f6bda6902f0b6ade59d6a810',
}
CATALOG_PLATFORM_SHA = '5666e855756b787242aa506208728a4a783dcd31840f0ade6e7bb88ec9801493'
PAIRING_UNIT = 'doers-whatsapp-native-pairing.service'
PAIRING_CONTRACT = 'backend/whatsapp_pairing_contract.py'
NATIVE_POLICY = 'backend/whatsapp_native_policy.py'
NATIVE_POLICY_LIVE_SHA = 'ce387ffdc203fea8e7c1c0c0e4d948a5de15566f243c021f9c1d5b6e45236e19'
WHEELS = {
    'qrcode-8.2-py3-none-any.whl': '16e64e0716c14960108e85d853062c9e8bba5ca8252c0b4d0231b9df4060ff4f',
    'pypng-0.20220715.0-py3-none-any.whl': '4a43e969b8f5aaafb2a415536c1a8ec7e341cd6a3f957fd5b5f32a4cfeed902c',
}
NATIVE_RULES = (NATIVE_POLICY, 'backend/whatsapp_native_groups.py', 'backend/whatsapp_native_config.py',
                'backend/whatsapp_native_contacts.py')
SURFACES = {
    'panel': ('backend/app.py', 'backend/whatsapp_access_routes.py', PANEL_TENANT,
              'dist/whatsapp-access.css', 'dist/whatsapp-access.js', 'dist/tenant-integrations.js',
              PAIRING_CONTRACT, *NATIVE_RULES),
    'settings': (SETTINGS, PAIRING_CONTRACT, *NATIVE_RULES),
    'observer': ('backend/whatsapp_status_service.py',
                 'backend/whatsapp_account.py', 'backend/whatsapp_native_pairing_service.py',
                 PAIRING_CONTRACT, *NATIVE_RULES),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*command, check=True):
    return subprocess.run(('git', *command), cwd=REPO, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=check)


def blob(revision, path):
    result = git('show', f'{revision}:{path}', check=False)
    return result.stdout if result.returncode == 0 else None


def merge_live(live, common, feature):
    with tempfile.TemporaryDirectory(prefix='steve-whatsapp-merge-') as temporary:
        directory = Path(temporary)
        files = []
        for name, data in (('live', live), ('common', common), ('feature', feature)):
            file = directory / name
            file.write_bytes(data)
            files.append(str(file))
        result = git('merge-file', '-p', *files, check=False)
    if result.returncode != 0:
        raise ValueError('Delta do WhatsApp colide com a versão viva. Revise a diferença antes de empacotar.')
    return result.stdout


def settings_projection(live, common, feature):
    """Preserve the installed settings worker's default-profile broker index."""
    old = b'self._broker(identity, profile_id)'
    new = b'self.brokers[identity]'
    if sha(live) != SETTINGS_LIVE_SHA or common.count(old) != 1 or feature.count(old) != 1:
        raise ValueError('O contrato do worker de configurações mudou')
    policy_guard = (b"if (profile_id != 'default' or idempotency_key is not None or kwargs or\n"
                    b'                    identity not in self.whatsapp_status_clients):')
    if common.count(policy_guard) != 1:
        raise ValueError('O contrato do observador na base mudou')
    common = common.replace(
        policy_guard, b'if idempotency_key is not None or kwargs or identity not in self.whatsapp_status_clients:')
    profile_validation = (b"        try:\n"
                          b"            ProfileInventory(identity, entry.get('profiles', ['default']))\n"
                          b"        except ValueError:\n"
                          b"            raise ValueError('Invalid configuration profiles') from None\n")
    align = {
        old: new,
        (b"'whatsapp_status_socket',\n"
         b"                              'supabase_mcp', 'profiles', 'profile_control_socket'"): (
             b"'whatsapp_status_socket', 'supabase_mcp'"),
        profile_validation: b'',
        b"for field in ('legacy_socket', 'whatsapp_status_socket', 'profile_control_socket'":
            b"for field in ('legacy_socket', 'whatsapp_status_socket'",
        (b'whatsapp_status_client_factory=WhatsAppObservationClient,\n'
         b"                 profile_source_factory=OperationClient, agent_bindings_file=''"):
            b'whatsapp_status_client_factory=WhatsAppObservationClient',
        b'self.brokers, self.legacy_clients, self.whatsapp_status_clients, self.inventories = {}, {}, {}, {}':
            b'self.brokers, self.legacy_clients, self.whatsapp_status_clients = {}, {}, {}',
    }
    for current, installed in align.items():
        if current not in common or current not in feature:
            raise ValueError('A projeção do worker instalado precisa ser revisada')
        common = common.replace(current, installed)
        feature = feature.replace(current, installed)
    candidate = merge_live(live, common, feature)
    registry = (b"        status_sockets = {(entry['organization_id'], entry['agent_id']): entry['whatsapp_status_socket']\n"
                b"                          for entry in bindings if 'whatsapp_status_socket' in entry}\n")
    client = (b"                if 'whatsapp_pairing_socket' in entry:\n"
              b"                    self.whatsapp_pairing_clients[identity] = whatsapp_pairing_client_factory(entry['whatsapp_pairing_socket'])\n")
    if b'whatsapp_pairing_client_factory' in candidate:
        if candidate.count(registry) != 1 or candidate.count(client) != 1:
            raise ValueError('Índice de sockets do worker instalado divergiu')
        candidate = candidate.replace(registry, registry + (
            b"        pairing_sockets = {(entry['organization_id'], entry['agent_id']): entry['whatsapp_pairing_socket']\n"
            b"                           for entry in bindings if 'whatsapp_pairing_socket' in entry}\n"))
        candidate = candidate.replace(client, (
            b"                if identity in pairing_sockets:\n"
            b"                    self.whatsapp_pairing_clients[identity] = whatsapp_pairing_client_factory(pairing_sockets[identity])\n"))
    return candidate


def dictionary(source, name):
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == name
                                                for target in node.targets):
            return {ast.literal_eval(key): ast.literal_eval(value)
                    for key, value in zip(node.value.keys, node.value.values) if key is not None}
    raise ValueError(f'Constante obrigatória ausente {name}')


def write_source(directory, name, content):
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    path.chmod(0o644)


def package(revision, live_settings, live_panel_tenant, output, wheel_dir):
    commit = git('rev-parse', '--verify', f'{revision}^{{commit}}').stdout.decode().strip()
    git('merge-base', '--is-ancestor', BASE, commit)
    if sha(blob(commit, 'backend/platform.py')) != CATALOG_PLATFORM_SHA:
        raise ValueError('A release precisa preservar o filtro de arquivados já publicado')
    unit = blob(commit, 'deploy/' + PAIRING_UNIT)
    cutoff = blob(commit, 'deploy/whatsapp_native_pairing_cutover.py')
    ready = bool(unit and cutoff)
    data = {'base': BASE, 'commit': commit, 'ready_to_apply': ready, 'surfaces': {},
            'catalog_predecessor': CATALOG_PREDECESSOR,
            'hermes_pins': {**dictionary(blob(commit, 'backend/whatsapp_native_policy.py'), 'PINS'),
                            **dictionary(blob(commit, 'backend/whatsapp_native_groups.py'), 'GROUP_GATE_PINS'),
                            **dictionary(blob(commit, 'backend/whatsapp_native_contacts.py'), 'CONTACT_GATE_PINS')}}
    payload = {}
    if ready:
        if wheel_dir is None:
            raise ValueError('Indique o diretório das wheels oficiais verificadas')
        data['pairing'] = {'unit_sha256': sha(unit), 'cutover_sha256': sha(cutoff), 'wheels': WHEELS}
        payload[PAIRING_UNIT] = unit
        payload['whatsapp_native_pairing_cutover.py'] = cutoff
        for name, checksum in WHEELS.items():
            wheel = (wheel_dir / name).read_bytes()
            if sha(wheel) != checksum:
                raise ValueError(f'Wheel fora da autorização {name}')
            payload['wheels/' + name] = wheel
    for surface, paths in SURFACES.items():
        data['surfaces'][surface] = {}
        for name in paths:
            before, after = blob(BASE, name), blob(commit, name)
            if name == SETTINGS and surface == 'settings':
                after, before = settings_projection(live_settings, before, after), live_settings
            if name == PANEL_TENANT and surface == 'panel':
                if sha(live_panel_tenant) != PANEL_TENANT_LIVE_SHA:
                    raise ValueError('O módulo vivo de integrações mudou')
                after, before = merge_live(live_panel_tenant, before, after), live_panel_tenant
            if name == NATIVE_POLICY and (before is None or sha(before) != NATIVE_POLICY_LIVE_SHA):
                raise ValueError(f'A base confirmada da política em {surface} divergiu')
            if not after and not before and name in (PAIRING_CONTRACT, 'backend/whatsapp_native_pairing_service.py'):
                continue
            if not after:
                raise ValueError(f'Arquivo esperado ausente {surface}/{name}')
            if before == after:
                continue
            if name.endswith('.py'):
                compile(after, name, 'exec')
            payload[f'{surface}/{name}'] = after
            data['surfaces'][surface][name] = {'before': sha(before) if before is not None else None,
                                               'after': sha(after)}
    if not all(data['surfaces'].values()):
        raise ValueError('Release sem delta em uma das superfícies')
    payload['manifest.json'] = (json.dumps(data, indent=2, sort_keys=True) + '\n').encode()
    payload['steve-whatsapp-release.py'] = (Path(__file__).parent / 'steve-whatsapp-release.py').read_bytes()
    output.mkdir(mode=0o755)
    for name, content in payload.items():
        write_source(output, name, content)
    return {name: sha(payload[name]) for name in ('manifest.json', 'steve-whatsapp-release.py')}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--revision', default='HEAD')
    parser.add_argument('--live-settings', type=Path, required=True)
    parser.add_argument('--live-panel-tenant', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--wheel-dir', type=Path)
    args = parser.parse_args()
    print(json.dumps(package(args.revision, args.live_settings.read_bytes(), args.live_panel_tenant.read_bytes(),
                             args.output, args.wheel_dir), sort_keys=True))


if __name__ == '__main__':
    main()
