#!/usr/bin/env python3
"""Build/check/stage/rollback the Chief WhatsApp gateway overlay offline.

Production destinations are recorded for an external operator. This program only
stages beneath an explicit disposable root and refuses production roots.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile


SCHEMA = 1
SOURCE_PINS = {
    'run_turn.py': '32de792e49dbe085fca9ce17cf75e522a7ef67dcc375bd465e274127f089e333',
    'run_turn_runner.py': 'ab1a4084010065779f40ce7100c2f9a1e0983fc2ec5f701027d551112d37340c',
    'model_tools.py': 'd1da6f6d7346ca7c9a4eb67337056492bdc219dc55fb1df7cb1f49cd189a94aa',
}
RELEASES = PurePosixPath('/usr/local/lib/doers-chief-whatsapp/releases')
HERMES_SOURCE = PurePosixPath('/srv/doers/steve-runtime/source')
GATEWAY_SOURCE = HERMES_SOURCE / 'gateway'
DROP_IN = PurePosixPath('/etc/systemd/system/steve-gateway.service.d/90-doers-chief-whatsapp.conf')
RELAY_UNIT = 'doers-chief-whatsapp-relay.service'
RELAY_UNIT_DESTINATION = PurePosixPath('/etc/systemd/system') / RELAY_UNIT
RELAY_SOCKET = '/run/doers-chief-whatsapp/relay.sock'
SETTINGS_SOCKET = '/run/doers-guided-integrations-f962982e/whatsapp-relay.sock'
SETTINGS_CONTAINER_SOCKET = '/run/guided/whatsapp-relay.sock'
BINDING = '/srv/doers/platform/chief-whatsapp-identity/binding.json'
NATIVE_PYTHONPATH = '/srv/doers/platform/app'
UNIT_RELEASE_TOKEN = '@DOERS_CHIEF_WHATSAPP_RELEASE@'
STAGE_MARKER = '.doers-chief-whatsapp-stage.json'
ROLLBACK_RECEIPT = '.doers-chief-whatsapp-rollback.json'
VERSION = re.compile(r'[a-f0-9]{16}')
ACTION = re.compile(r'[a-z][a-z0-9_]{0,42}')
FORBIDDEN_STAGE_ROOTS = tuple(Path(path) for path in ('/', '/etc', '/usr', '/srv', '/run'))


def need(value, reason):
    if not value:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def regular(path):
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and not path.is_symlink(), 'input_not_regular')
    return path.read_bytes()


def patch_run_turn(source):
    start = b'            agent_result = await self._run_agent(\n'
    end = (b'                scheduled_heartbeat=bool(getattr(event, "_heartbeat_session_id", None)),\n'
           b'            )\n')
    need(source.count(start) == 1 and source.count(end) == 1, 'run_turn_dispatch_contract_changed')
    left = source.index(start)
    right = source.index(end, left) + len(end)
    indented = b''.join(b'    ' + line for line in source[left:right].splitlines(keepends=True))
    wrapper = (b'            import doers_chief_whatsapp\n'
               b'            with doers_chief_whatsapp.admitted(event, _turn_source, _run_start_session_id):\n'
               + indented)
    patched = source[:left] + wrapper + source[right:]
    compile(patched, 'gateway/run_turn.py', 'exec')
    return patched


def patch_run_turn_runner(source):
    old = (b'        if api is not None and room is None:\n'
           b'            from backend.office_connected_tools import add_connected_toolsets\n'
           b'            ctx.enabled_toolsets = add_connected_toolsets(ctx.enabled_toolsets, ctx.session_id)\n'
           b'        if api is not None:\n')
    new = (b'        if api is not None and room is None:\n'
           b'            from backend.office_connected_tools import add_connected_toolsets\n'
           b'            ctx.enabled_toolsets = add_connected_toolsets(ctx.enabled_toolsets, ctx.session_id)\n'
           b"        elif room is None and platform_key == 'whatsapp':\n"
           b'            import doers_chief_whatsapp\n'
           b'            ctx.enabled_toolsets = doers_chief_whatsapp.add_toolsets(\n'
           b'                ctx.enabled_toolsets, ctx.session_id, ctx.inbound_message_id)\n'
           b'        if api is not None:\n')
    need(source.count(old) == 1, 'run_turn_runner_toolset_contract_changed')
    patched = source.replace(old, new)
    # _run_sync_scoped is already an executor-thread function; await is invalid here.
    compile(patched, 'gateway/run_turn_runner.py', 'exec')
    return patched


def patch_model_tools(source):
    selection = (b'    if disabled_toolsets:\n'
                 b'        _apply_toolset_selection(tools, disabled_toolsets, quiet_mode, disable=True)\n'
                 b'    return tools\n')
    filtered = (b'    if disabled_toolsets:\n'
                b'        _apply_toolset_selection(tools, disabled_toolsets, quiet_mode, disable=True)\n'
                b'    from doers_chief_whatsapp import filter_tool_names\n'
                b'    return filter_tool_names(tools, enabled_toolsets)\n')
    need(source.count(selection) == 1, 'model_tools_selection_contract_changed')
    source = source.replace(selection, filtered)
    cache = b'    profile_scope = check_fn_cache_scope()\n'
    guarded = (b'    from doers_chief_whatsapp import explicit_panel_toolsets\n'
               b'    if explicit_panel_toolsets(enabled_toolsets):\n'
               b'        return None\n'
               b'    profile_scope = check_fn_cache_scope()\n')
    need(source.count(cache) == 1, 'model_tools_cache_contract_changed')
    patched = source.replace(cache, guarded)
    compile(patched, 'model_tools.py', 'exec')
    return patched


def validate_module(raw):
    tree = ast.parse(raw, filename='doers_chief_whatsapp.py')
    functions = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    need({'admitted', 'add_toolsets', 'filter_tool_names', 'explicit_panel_toolsets'} <= functions,
         'chief_whatsapp_module_contract_missing')
    compile(tree, 'doers_chief_whatsapp.py', 'exec')


def catalog(raw):
    try:
        value = json.loads(raw, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    except (TypeError, ValueError, RecursionError) as error:
        raise ValueError('read_catalog_invalid') from error
    need(isinstance(value, dict) and 0 < len(value) <= 256, 'read_catalog_invalid')
    for name, definition in value.items():
        need(isinstance(name, str) and ACTION.fullmatch(name) and isinstance(definition, dict)
             and set(definition) == {'description', 'parameters'}
             and isinstance(definition['description'], str) and 0 < len(definition['description']) <= 2000
             and isinstance(definition['parameters'], dict), 'read_catalog_invalid')
    return (json.dumps(value, indent=2, sort_keys=True, separators=(',', ': '), allow_nan=False) + '\n').encode()


def validate_relay_unit(raw):
    text = raw.decode()
    required = (
        '[Service]', 'User=doers-chief-wa-relay', 'Group=steve-staging',
        'SupplementaryGroups=doers-chief-wa-relay', 'RuntimeDirectory=doers-chief-whatsapp',
        'RuntimeDirectoryMode=0750', 'UMask=0007', UNIT_RELEASE_TOKEN, SETTINGS_SOCKET, BINDING,
    )
    need(all(item in text for item in required) and 'ExecStart=' in text, 'relay_unit_contract_invalid')
    need(text.count(UNIT_RELEASE_TOKEN) >= 1, 'relay_unit_contract_invalid')


def gateway_drop_in(version):
    release = RELEASES / version
    return (
        '[Service]\n'
        f'Environment="PYTHONPATH={release}/python:{NATIVE_PYTHONPATH}"\n'
        f'Environment="DOERS_CHIEF_WHATSAPP_SOCKET={RELAY_SOCKET}"\n'
        f'BindReadOnlyPaths={release}/gateway/run_turn.py:{GATEWAY_SOURCE}/run_turn.py\n'
        f'BindReadOnlyPaths={release}/gateway/run_turn_runner.py:{GATEWAY_SOURCE}/run_turn_runner.py\n'
        f'BindReadOnlyPaths={release}/hermes/model_tools.py:{HERMES_SOURCE}/model_tools.py\n'
    ).encode()


def raw_payload(run_turn, run_turn_runner, model_tools, source_directory, catalog_path, catalog_source_sha):
    captures = {'run_turn.py': regular(run_turn), 'run_turn_runner.py': regular(run_turn_runner),
                'model_tools.py': regular(model_tools)}
    for name, raw in captures.items():
        need(sha(raw) == SOURCE_PINS[name], f'{name}_source_pin_mismatch')
    module = regular(source_directory / 'doers_chief_whatsapp.py')
    validate_module(module)
    relay = {}
    for path in sorted(source_directory.glob('relay_*.py')):
        raw = regular(path)
        compile(raw, path.name, 'exec')
        relay[f'relay/{path.name}'] = raw
    need(relay, 'relay_sources_missing')
    relay_contract = b'\n'.join(relay.values())
    need(SETTINGS_SOCKET.encode() in relay_contract and BINDING.encode() in relay_contract
         and b'GATEWAY_GID = 987' in relay_contract and b'SETTINGS_UID = 10002' in relay_contract
         and b'PRIVATE_SOCKET_MODE = 0o660' in relay_contract, 'relay_source_contract_invalid')
    need(isinstance(catalog_source_sha, str) and re.fullmatch(r'[a-f0-9]{40}', catalog_source_sha),
         'catalog_source_revision_invalid')
    unit = regular(source_directory / RELAY_UNIT)
    validate_relay_unit(unit)
    return {
        'gateway/run_turn.py': patch_run_turn(captures['run_turn.py']),
        'gateway/run_turn_runner.py': patch_run_turn_runner(captures['run_turn_runner.py']),
        'hermes/model_tools.py': patch_model_tools(captures['model_tools.py']),
        'python/doers_chief_whatsapp.py': module,
        'python/read_catalog.json': catalog(regular(catalog_path)),
        'python/read_catalog.source': (catalog_source_sha + '\n').encode(),
        **relay,
        f'systemd/{RELAY_UNIT}': unit,
    }


def version_for(payload):
    digest = hashlib.sha256()
    for name, raw in sorted(payload.items()):
        digest.update(name.encode() + b'\0' + sha(raw).encode() + b'\0')
    return digest.hexdigest()[:16]


def deployment(version, names):
    release = RELEASES / version
    result = {}
    for name in names:
        artifact_name = 'payload/' + name
        if name.startswith(('gateway/', 'hermes/', 'python/', 'relay/')):
            result[artifact_name] = str(release / name)
        elif name == f'systemd/{RELAY_UNIT}':
            result[artifact_name] = str(RELAY_UNIT_DESTINATION)
        elif name == 'systemd/90-doers-chief-whatsapp.conf':
            result[artifact_name] = str(DROP_IN)
        else:
            raise ValueError('unexpected_payload_path')
    return result


def write_file(root, relative, raw, mode=0o644):
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    target.chmod(mode)


def build(run_turn, run_turn_runner, model_tools, source_directory, catalog_path, catalog_source_sha, output):
    need(not output.exists() and not output.is_symlink(), 'artifact_already_exists')
    need(output.parent.is_dir(), 'artifact_parent_missing')
    payload = raw_payload(run_turn, run_turn_runner, model_tools, source_directory,
                          catalog_path, catalog_source_sha)
    version = version_for(payload)
    release = str(RELEASES / version)
    unit_name = f'systemd/{RELAY_UNIT}'
    payload[unit_name] = payload[unit_name].replace(UNIT_RELEASE_TOKEN.encode(), release.encode())
    payload['systemd/90-doers-chief-whatsapp.conf'] = gateway_drop_in(version)
    targets = deployment(version, payload)
    manifest = {
        'schema': SCHEMA,
        'version': version,
        'source_pins': dict(SOURCE_PINS),
        'files': {'payload/' + name: sha(raw) for name, raw in sorted(payload.items())},
        'deployment': targets,
        'gateway_unit': 'steve-gateway.service',
        'relay_unit': RELAY_UNIT,
        'relay_socket': RELAY_SOCKET,
        'settings_socket': SETTINGS_SOCKET,
        'settings_container_socket': SETTINGS_CONTAINER_SOCKET,
        'catalog_source_sha': catalog_source_sha,
        'binding': BINDING,
        'installation': {'owner': 'root', 'group': 'root', 'file_mode': '0644',
                         'activate_only_after_binding_confirmation': True},
        'gateway_lifecycle': {'reload_supported': False, 'stop_timeout_seconds': 1860},
        'rollback_remove': sorted(targets.values(), reverse=True),
    }
    temporary = Path(tempfile.mkdtemp(prefix=output.name + '.new-', dir=output.parent))
    try:
        for name, raw in payload.items():
            write_file(temporary, 'payload/' + name, raw)
        write_file(temporary, 'manifest.json', (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode())
        check(temporary)
        os.replace(temporary, output)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return manifest


def read_manifest(artifact):
    try:
        value = json.loads(regular(artifact / 'manifest.json'))
    except (TypeError, ValueError, RecursionError) as error:
        raise ValueError('manifest_invalid') from error
    keys = {'schema', 'version', 'source_pins', 'files', 'deployment', 'gateway_unit', 'relay_unit',
            'relay_socket', 'settings_socket', 'settings_container_socket', 'catalog_source_sha',
            'binding', 'installation',
            'gateway_lifecycle', 'rollback_remove'}
    need(isinstance(value, dict) and set(value) == keys and value['schema'] == SCHEMA
         and isinstance(value['version'], str) and VERSION.fullmatch(value['version'])
         and value['source_pins'] == SOURCE_PINS and value['gateway_unit'] == 'steve-gateway.service'
         and value['relay_unit'] == RELAY_UNIT and value['relay_socket'] == RELAY_SOCKET
         and value['settings_socket'] == SETTINGS_SOCKET
         and value['settings_container_socket'] == SETTINGS_CONTAINER_SOCKET and value['binding'] == BINDING
         and isinstance(value['catalog_source_sha'], str)
         and re.fullmatch(r'[a-f0-9]{40}', value['catalog_source_sha'])
         and value['installation'] == {'owner': 'root', 'group': 'root', 'file_mode': '0644',
                                      'activate_only_after_binding_confirmation': True}
         and value['gateway_lifecycle'] == {'reload_supported': False, 'stop_timeout_seconds': 1860}
         and isinstance(value['files'], dict) and isinstance(value['deployment'], dict)
         and set(value['files']) == set(value['deployment'])
         and value['rollback_remove'] == sorted(value['deployment'].values(), reverse=True), 'manifest_invalid')
    return value


def check(artifact):
    need(artifact.is_dir() and not artifact.is_symlink(), 'artifact_directory_invalid')
    manifest = read_manifest(artifact)
    seen = {'manifest.json'}
    for name, digest in manifest['files'].items():
        relative = PurePosixPath(name)
        need(not relative.is_absolute() and '..' not in relative.parts and re.fullmatch(r'[a-f0-9]{64}', digest),
             'manifest_invalid')
        raw = regular(artifact.joinpath(*relative.parts))
        need(sha(raw) == digest, 'artifact_digest_mismatch')
        seen.add(name)
    actual = {str(path.relative_to(artifact)) for path in artifact.rglob('*') if path.is_file()}
    need(actual == seen, 'unexpected_artifact_file')
    names = [name.removeprefix('payload/') for name in manifest['files']]
    need(manifest['deployment'] == deployment(manifest['version'], names), 'deployment_mapping_invalid')
    turn = regular(artifact / 'payload/gateway/run_turn.py')
    runner = regular(artifact / 'payload/gateway/run_turn_runner.py')
    model_tools = regular(artifact / 'payload/hermes/model_tools.py')
    need(turn.count(b'doers_chief_whatsapp.admitted(') == 1, 'run_turn_overlay_invalid')
    hook = (b'doers_chief_whatsapp.add_toolsets(\n'
            b'                ctx.enabled_toolsets, ctx.session_id, ctx.inbound_message_id)')
    need(runner.count(hook) == 1 and b'await asyncio.to_thread(doers_chief_whatsapp.add_toolsets' not in runner,
         'run_turn_runner_overlay_invalid')
    compile(turn, 'gateway/run_turn.py', 'exec')
    compile(runner, 'gateway/run_turn_runner.py', 'exec')
    need(model_tools.count(b'return filter_tool_names(tools, enabled_toolsets)') == 1
         and model_tools.count(b'if explicit_panel_toolsets(enabled_toolsets):') == 1,
         'model_tools_overlay_invalid')
    compile(model_tools, 'model_tools.py', 'exec')
    validate_module(regular(artifact / 'payload/python/doers_chief_whatsapp.py'))
    catalog(regular(artifact / 'payload/python/read_catalog.json'))
    need(regular(artifact / 'payload/python/read_catalog.source') ==
         (manifest['catalog_source_sha'] + '\n').encode(), 'catalog_source_revision_invalid')
    need(regular(artifact / 'payload/systemd/90-doers-chief-whatsapp.conf') == gateway_drop_in(manifest['version']),
         'gateway_drop_in_invalid')
    rendered_unit = regular(artifact / f'payload/systemd/{RELAY_UNIT}')
    need(UNIT_RELEASE_TOKEN.encode() not in rendered_unit and str(RELEASES / manifest['version']).encode() in rendered_unit,
         'relay_unit_not_versioned')
    return manifest


def validate_gateway_capture(path):
    raw = regular(path)
    text = raw.decode()
    need('User=steve-staging' in text and 'Group=steve-staging' in text
         and f'Environment=PYTHONPATH={NATIVE_PYTHONPATH}' in text
         and 'TimeoutStopSec=1860' in text and 'ExecReload=' not in text, 'gateway_unit_capture_changed')
    return sha(raw)


def sandbox(root):
    need(root.is_absolute(), 'stage_root_must_be_absolute')
    resolved = root.resolve(strict=False)
    need(all(candidate != Path('/') and all(forbidden != candidate and forbidden not in candidate.parents
                                            for forbidden in FORBIDDEN_STAGE_ROOTS[1:])
             for candidate in (root, resolved)),
         'production_stage_root_forbidden')
    return resolved


def staged_path(root, destination):
    path = PurePosixPath(destination)
    need(path.is_absolute() and '..' not in path.parts, 'deployment_mapping_invalid')
    return root.joinpath(*path.parts[1:])


def stage(artifact, root, gateway_unit_capture):
    manifest = check(artifact)
    gateway_sha = validate_gateway_capture(gateway_unit_capture)
    root = sandbox(root)
    need(not root.exists() and not root.is_symlink(), 'stage_root_already_exists')
    root.mkdir(mode=0o700, parents=True)
    try:
        marker = {'schema': SCHEMA, 'version': manifest['version'], 'gateway_unit_sha256': gateway_sha,
                  'manifest_sha256': sha(regular(artifact / 'manifest.json'))}
        write_file(root, STAGE_MARKER, (json.dumps(marker, sort_keys=True) + '\n').encode(), 0o600)
        for name, destination in manifest['deployment'].items():
            target = staged_path(root, destination)
            need(not target.exists() and not target.is_symlink(), 'stage_destination_exists')
            write_file(root, str(target.relative_to(root)), regular(artifact / name))
        validate_stage(artifact, root)
    except BaseException:
        shutil.rmtree(root)
        raise
    return marker


def validate_stage(artifact, root):
    manifest = check(artifact)
    root = sandbox(root)
    marker = json.loads(regular(root / STAGE_MARKER))
    need(isinstance(marker, dict) and set(marker) == {'schema', 'version', 'gateway_unit_sha256', 'manifest_sha256'}
         and marker['schema'] == SCHEMA and marker['version'] == manifest['version']
         and re.fullmatch(r'[a-f0-9]{64}', marker['gateway_unit_sha256'])
         and marker['manifest_sha256'] == sha(regular(artifact / 'manifest.json')), 'stage_marker_invalid')
    for name, destination in manifest['deployment'].items():
        need(sha(regular(staged_path(root, destination))) == manifest['files'][name], 'staged_file_changed')
    return manifest


def rollback(artifact, root):
    manifest = validate_stage(artifact, root)
    root = sandbox(root)
    expected = {staged_path(root, destination): manifest['files'][name]
                for name, destination in manifest['deployment'].items()}
    targets = [staged_path(root, destination) for destination in manifest['rollback_remove']]
    for target in targets:
        need(sha(regular(target)) == expected[target], 'staged_file_changed')
    for target in targets:
        target.unlink()
    directories = sorted({parent for target in targets for parent in target.parents if root in parent.parents},
                         key=lambda item: len(item.parts), reverse=True)
    for directory in directories:
        try:
            directory.rmdir()
        except OSError:
            pass
    (root / STAGE_MARKER).unlink()
    receipt = {'schema': SCHEMA, 'version': manifest['version'], 'removed': manifest['rollback_remove']}
    write_file(root, ROLLBACK_RECEIPT, (json.dumps(receipt, indent=2, sort_keys=True) + '\n').encode(), 0o600)
    return receipt


def cli_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    command = commands.add_parser('build')
    command.add_argument('--run-turn', type=Path, required=True)
    command.add_argument('--run-turn-runner', type=Path, required=True)
    command.add_argument('--model-tools', type=Path, required=True)
    command.add_argument('--source-directory', type=Path, default=Path(__file__).parent / 'chief_whatsapp')
    command.add_argument('--catalog', type=Path, required=True)
    command.add_argument('--catalog-source-sha', required=True)
    command.add_argument('--output', type=Path, required=True)
    command = commands.add_parser('check')
    command.add_argument('--artifact', type=Path, required=True)
    command = commands.add_parser('stage')
    command.add_argument('--artifact', type=Path, required=True)
    command.add_argument('--root', type=Path, required=True)
    command.add_argument('--gateway-unit-capture', type=Path, required=True)
    command = commands.add_parser('rollback')
    command.add_argument('--artifact', type=Path, required=True)
    command.add_argument('--root', type=Path, required=True)
    return parser


def main(argv=None):
    args = cli_parser().parse_args(argv)
    if args.command == 'build':
        result = build(args.run_turn, args.run_turn_runner, args.model_tools,
                       args.source_directory, args.catalog, args.catalog_source_sha, args.output)
    elif args.command == 'check':
        result = check(args.artifact)
    elif args.command == 'stage':
        result = stage(args.artifact, args.root, args.gateway_unit_capture)
    else:
        result = rollback(args.artifact, args.root)
    print(json.dumps({'command': args.command, 'version': result['version']}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
