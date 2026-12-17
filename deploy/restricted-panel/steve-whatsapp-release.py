#!/usr/bin/python3
"""Administrator-only stage, apply, and rollback for this Hostinger release."""
import argparse
import errno
import fcntl
import grp
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from uuid import uuid4

PLATFORM = Path('/srv/doers/platform')
COMPOSE = PLATFORM / 'compose.yml'
SYSTEMD = Path('/etc/systemd/system')
OBSERVER = 'doers-whatsapp-status.service'
SETTINGS = 'doers-integration-settings-f962982e.service'
OBSERVER_DROPIN = SYSTEMD / (OBSERVER + '.d/70-doers-number.conf')
SETTINGS_DROPIN = SYSTEMD / (SETTINGS + '.d/70-doers-number.conf')
OBSERVER_BASE = PLATFORM / 'releases/channels-appearance-bb7239e83597/source'
ORIGIN = 'https://doers.srv1954243.hstgr.cloud'
ORG = 'f962982e-bb37-4799-9313-237e7f0a62fa'
AGENT = 'ba3b1d33-14d9-4b60-b155-5f915c1dc08c'
BINDING = PLATFORM / 'integration-settings' / ORG / 'bindings.json'
BINDING_DESTINATION = '/config/integration-settings.json'
PAIRING_UNIT = 'doers-whatsapp-native-pairing.service'
PAIRING_FILE = SYSTEMD / PAIRING_UNIT
PAIRING_PREDECESSOR_DROPIN = SYSTEMD / (PAIRING_UNIT + '.d/90-doers-node-library.conf')
PAIRING_CUTOVER = 'whatsapp_native_pairing_cutover.py'
CUTOVER_MANIFEST = Path('/etc/doers/whatsapp-native-pairing-cutover.json')
PAIRING_ARM = Path('/run/doers-whatsapp-pairing-arm.json')
PAIRING_SOCKET = '/run/doers-whatsapp-pairing/broker.sock'
PAIRING_DIRECTORY = Path(PAIRING_SOCKET).parent
PAIRING_NODE = Path('/srv/doers/steve-runtime/tools/node-26.12.1-linux-x64/bin/node')
PAIRING_NODE_SHA = '08f12d42fb304468e8ee86247fe686aae5b225836ea65e9d6566c11ae6ba2e8e'
PAIRING_WHEELS = {'qrcode-8.2-py3-none-any.whl', 'pypng-0.20220715.0-py3-none-any.whl'}
BASE_RELEASE = '0e4d3c0355fc90354cd6326d4286da0397ded86e'
CATALOG_TAG = 'doers-platform:steve-archived-agent-catalog-60d5af6'
CATALOG_PLATFORM_SHA = '5666e855756b787242aa506208728a4a783dcd31840f0ade6e7bb88ec9801493'
BASES = {
    'panel': ('doers-platform', 'doers-platform:gustavo-screen-0e4d3c0355fc',
              'sha256:8c6d6ec5680d18e67b2f2f874b3f54e8213dc373abd8327423549d89b5bee8df'),
    'settings': ('doers-integration-settings-f962982e', 'doers-platform:original-whatsapp-number-bb7239e83597',
                 'sha256:239bfb06b79729a92cc0d0accf8678e56d3a4e8610b2a402a6418f3376d022d6'),
}
CONFIG_HASHES = {
    COMPOSE: 'ec66a49d66707ad1dd37b947797f8671f2accd9b1f03b80b508b99ba447ac90e',
    SETTINGS_DROPIN: '1b0d9eec14461280708b1760f8077c45b30fcb1dbdd558c403c3db7f490f9009',
    OBSERVER_DROPIN: '29c6f6bdd9361573d7a1d777716dad543a2bee836278f1dc207407c7ac13b928',
}
OBSERVER_SUPPORT = {
    'backend/__init__.py': '3b0b241a0cc074f958c38fad2b641d948ef533fbdd962473acbde311302b874b',
    'backend/hermes.py': 'f02eff6d90a90e04056f0003cc221cfbf890656771040b3ed8227ffa332179ed',
    'backend/operations.py': '656b6f2630678211a4af74ee4f8f8bb673d3f03e06d0aa941f0aa42def55b932',
    'backend/whatsapp_account.py': '855e06628f2b96fed9919393abd61701025f43f0382389cdec5a87026b6454d2',
}
PROTECTED = (
    'steve-gateway.service', 'steve-whatsapp-voice.service', 'doers-office.service',
    'doers-control.service', 'doers-provider-joao.service', 'doers-provider-office.service',
    'doers-gustavo.service', 'doers-econtabi-control.service', 'doers-integration-settings-0ada9a8a.service',
    'doers-guided-integrations-f962982e.service',
)
SOCKETS = {
    OBSERVER: Path('/run/doers-whatsapp-status/broker.sock'),
    SETTINGS: Path('/run/doers-integration-settings') / ORG / 'broker.sock',
}
PATH_PATTERN = re.compile(r'(?:backend|dist)/[a-z][a-z0-9_\-]*\.(?:py|js|css)')
SHA_PATTERN = re.compile(r'[a-f0-9]{64}')
GIT_PATTERN = re.compile(r'[a-f0-9]{40}')
PUBLISH_LOCK = PLATFORM / 'releases/.steve-whatsapp-release.lock'
ONBOARDING_BASE = '8fb6d9bf2e5d29f765bc032c92d6d99b71f9d4cc'
ACTIVATION = 'doers-whatsapp-native-activation.service'
ACTIVATION_TIMER = 'doers-whatsapp-native-activation.timer'
ACTIVATION_STATE = Path('/var/lib/doers-whatsapp-native-activation')
TICKET_DIR = Path('/etc/doers/whatsapp-native-activation')
TICKET_FILE = TICKET_DIR / 'owner-ticket.key'
PANEL_TICKET = '/run/secrets/doers-whatsapp-owner-ticket'
TICKET_GROUP = 'doers-whatsapp-panel-ticket'
REPLAY_GROUP = 'doers-whatsapp-pairing-state'
REPLAY_DIR = Path('/var/lib/doers-whatsapp-native-pairing')
SETTINGS_SLICE = 'doerswhatsappsettings.slice'
SETTINGS_SLICE_FILE = SYSTEMD / SETTINGS_SLICE
SETTINGS_SLICE_BYTES = b'[Unit]\nDescription=Doers original Steve settings broker cgroup\n\n[Slice]\n'
SESSION = Path('/srv/doers/steve/platforms/whatsapp/session')
OBSERVER_FILE = SYSTEMD / OBSERVER
TMPFILES = Path('/etc/tmpfiles.d/doers-whatsapp-pairing.conf')
LIBATOMIC = 'libatomic.so.1.2.0'
LIBATOMIC_SHA = '9d8a34468e614a71a6427dbabb0ac24eb8cb1e324dc6aa3bf95eb6f59201f000'
EXECUTOR_SOURCE = 'backend/whatsapp_native_pairing_service.py'
ACTIVATION_FILES = (
    'whatsapp_native_pairing_activation.py', 'whatsapp_activation_workload.py',
    'whatsapp_activation_removal.py', PAIRING_CUTOVER,
)
HOST_SOURCES = {
    OBSERVER_FILE: 'whatsapp-status.service', PAIRING_FILE: PAIRING_UNIT,
    SYSTEMD / ACTIVATION: ACTIVATION, SYSTEMD / ACTIVATION_TIMER: ACTIVATION_TIMER,
    TMPFILES: 'doers-whatsapp-pairing.tmpfiles.conf',
}
ONBOARDING_CONFIG = (COMPOSE, SETTINGS_DROPIN, OBSERVER_DROPIN, CUTOVER_MANIFEST, *HOST_SOURCES,
                     PAIRING_PREDECESSOR_DROPIN, SETTINGS_SLICE_FILE)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def trusted(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    require(kind(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
            f'Objeto administrativo inválido {path}')
    return info


def check_path(path, root):
    require(root in path.parents, f'Caminho fora da release {path}')
    for directory in (path.parent, *path.parent.parents):
        trusted(directory, directory=True)
    trusted(path)


def atomic(path, data, mode=0o644):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.steve-whatsapp-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            os.fchmod(stream.fileno(), mode)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
            descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            temporary.unlink(missing_ok=True)


def run(*command, timeout=30, cwd=None, stdin_bytes=None):
    environment = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'HOME': '/nonexistent', 'LANG': 'C.UTF-8'}
    result = subprocess.run(command, input=stdin_bytes, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            check=False, timeout=timeout, cwd=cwd, env=environment)
    require(result.returncode == 0, f'Falha de comando {Path(command[0]).name} {command[1]}')
    return result.stdout.decode().strip()


def docker(*arguments, **kwargs):
    return run('/usr/bin/docker', '-H', 'unix:///var/run/docker.sock', *arguments, **kwargs)


def systemctl(*arguments, **kwargs):
    return run('/usr/bin/systemctl', *arguments, **kwargs)


def running_image(container):
    return docker('inspect', '--format', '{{.Image}}', container)


def image_id(image):
    return docker('image', 'inspect', '--format', '{{.Id}}', image)


def image_layers(image):
    return json.loads(docker('image', 'inspect', '--format', '{{json .RootFS.Layers}}', image))


def service_snapshot():
    return {name: systemctl('show', name, '-p', 'MainPID', '-p', 'NRestarts', '-p', 'ActiveState',
                            '-p', 'ExecMainStartTimestampMonotonic') for name in PROTECTED}


def replace_unique(data, before, after):
    require(data.count(before) == 1, 'O ponto de troca aprovado não é único')
    return data.replace(before, after, 1)


def binding_patch(raw):
    def object_pairs(pairs):
        item = dict(pairs)
        require(len(item) == len(pairs), 'Binding com chaves duplicadas')
        return item

    try:
        entries = json.loads(raw, object_pairs_hook=object_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError('JSON do binding inválido') from None
    require(isinstance(entries, list) and 1 <= len(entries) <= 128
            and all(isinstance(entry, dict) for entry in entries), 'Estrutura de binding inválida')
    target = [entry for entry in entries if (entry.get('organization_id'), entry.get('agent_id')) == (ORG, AGENT)]
    require(len(target) == 1 and target[0].get('whatsapp_status_socket') == str(SOCKETS[OBSERVER])
            and all('whatsapp_pairing_socket' not in entry and PAIRING_SOCKET not in entry.values()
                    for entry in entries), 'O binding existente não identifica um único Steve original')
    target[0]['whatsapp_pairing_socket'] = PAIRING_SOCKET
    updated = (json.dumps(entries, ensure_ascii=False, indent=2) + '\n').encode()
    require(len(updated) <= 65536, 'O binding atualizado excede o limite')
    return updated


def read_binding(descriptor):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(BINDING.name, flags, dir_fd=descriptor), 'rb') as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == 999 and info.st_gid == 987
                and stat.S_IMODE(info.st_mode) == 0o600 and info.st_size <= 65536, 'Metadados do binding divergentes')
        content = stream.read(65537)
    require(len(content) <= 65536, 'O binding excede o limite')
    return content


def binding_contents():
    for path in (BINDING.parent, *BINDING.parent.parents):
        trusted(path, directory=True)
    descriptor = os.open(BINDING.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        return read_binding(descriptor)
    finally:
        os.close(descriptor)


def replace_binding(before, after):
    for path in (BINDING.parent, *BINDING.parent.parents):
        trusted(path, directory=True)
    descriptor = os.open(BINDING.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    name = '.doers-whatsapp-binding-' + uuid4().hex
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(name, flags, 0o600, dir_fd=descriptor), 'wb') as stream:
            os.fchown(stream.fileno(), 999, 987)
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        require(read_binding(descriptor) == before, 'Binding mudou durante a operação')
        os.replace(name, BINDING.name, src_dir_fd=descriptor, dst_dir_fd=descriptor)
        os.fsync(descriptor)
    finally:
        try:
            os.unlink(name, dir_fd=descriptor)
        except FileNotFoundError:
            pass
        os.close(descriptor)


def wait_for(description, check, timeout=85):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except (RuntimeError, OSError):
            pass
        time.sleep(2)
    raise RuntimeError(f'Saúde pendente para {description}')


def application_sha(container, release_path):
    return docker('exec', container, 'sha256sum', '/app/' + release_path).split()[0]


def verify_application_file(container, name, expected):
    path = '/app/' + name
    if expected is None:
        require(docker('exec', container, 'sh', '-c',
                       'test ! -e "$1" && test ! -L "$1" && printf absent', 'probe', path) == 'absent',
                f'Arquivo já existe {container}/{name}')
    else:
        digest = docker('exec', container, 'sh', '-c',
                        'if test -f "$1" && test ! -L "$1"; then sha256sum -- "$1"; else printf absent; fi',
                        'probe', path).split()[0]
        require(digest == expected,
                f'Base ou imagem ativa divergiu {container}/{name}')


def service_socket_ready(unit, path):
    if systemctl('is-active', unit) != 'active' or not path.is_socket():
        return False
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(1)
        connection.connect(str(path))
    return True


def verify_public(files):
    for path, checksum in files.items():
        request = urllib.request.Request(ORIGIN + '/' + path.removeprefix('dist/'),
                                         headers={'Cache-Control': 'no-cache', 'X-Doers-Client': 'panel'})
        with urllib.request.urlopen(request, timeout=10) as response:
            require(response.status == 200 and sha(response.read(2 * 1024 * 1024)) == checksum,
                    f'Asset público divergente {path}')


class Release:
    def __init__(self, bundle, approved_sha, approved_binding_sha=None):
        self.bundle = bundle
        check_path(bundle / 'manifest.json', bundle)
        raw = (bundle / 'manifest.json').read_bytes()
        require(sha(raw) == approved_sha, 'Manifesto fora da autorização')
        data = json.loads(raw)
        require(data['base'] == BASE_RELEASE and GIT_PATTERN.fullmatch(data['commit']),
                'Commit base do manifesto divergente')
        require(set(data['surfaces']) == {'panel', 'settings', 'observer'}, 'Superfícies do manifesto divergentes')
        self.data = data
        self.approved_sha = approved_sha
        self.approved_binding_sha = approved_binding_sha
        self.commit = data['commit']
        self.release = PLATFORM / 'releases' / ('steve-whatsapp-' + self.commit[:12])
        self.state = self.release / 'state.json'
        self.bases = dict(BASES)
        self.config_hashes = dict(CONFIG_HASHES)
        if data.get('catalog_predecessor'):
            predecessor = data['catalog_predecessor']
            require(predecessor['tag'] == CATALOG_TAG and predecessor['digest'].startswith('sha256:')
                    and SHA_PATTERN.fullmatch(predecessor['digest'][7:])
                    and SHA_PATTERN.fullmatch(predecessor['compose_sha256']), 'Predecessor de catálogo inválido')
            self.bases['panel'] = (BASES['panel'][0], CATALOG_TAG, predecessor['digest'])
            self.config_hashes[COMPOSE] = predecessor['compose_sha256']
        self.tags = {surface: f'doers-platform:steve-whatsapp-{surface}-{self.commit[:12]}' for surface in self.bases}
        self.pairing_unit = None
        self.cutover = None
        self.cutover_manifest = None
        if data.get('pairing'):
            wheel_manifest = data['pairing']['wheels']
            require(set(wheel_manifest) == PAIRING_WHEELS, 'Dependências QR fora do conjunto aprovado')
            self.wheels = {}
            for name, checksum in wheel_manifest.items():
                wheel = bundle / 'wheels' / name
                check_path(wheel, bundle)
                content = wheel.read_bytes()
                require(SHA_PATTERN.fullmatch(checksum) and sha(content) == checksum, f'Wheel fora do SHA {name}')
                self.wheels[name] = content
            unit = bundle / PAIRING_UNIT
            check_path(unit, bundle)
            raw_unit = unit.read_bytes()
            require(sha(raw_unit) == data['pairing']['unit_sha256'], 'Unit de pareamento fora da autorização')
            self.pairing_unit = self.prepare_pairing_unit(raw_unit)
            utility = bundle / PAIRING_CUTOVER
            check_path(utility, bundle)
            self.cutover = utility.read_bytes()
            require(sha(self.cutover) == data['pairing']['cutover_sha256'], 'Utilitário de troca fora da autorização')
            self.cutover_manifest = (json.dumps(dict(
                schema=1, organization_id=ORG, agent_id=AGENT,
                session='/srv/doers/steve/platforms/whatsapp/session',
                gateway_state='/srv/doers/steve/gateway_state.json', port=3000,
                bridge_script_hash=data['hermes_pins']['scripts/whatsapp-bridge/bridge.js'][:16],
                version_file=str(self.release / PAIRING_CUTOVER),
                version_sha256=data['pairing']['cutover_sha256'],
            ), sort_keys=True) + '\n').encode()
        self.read_surfaces(data)

    def read_surfaces(self, data):
        self.files = {}
        for surface, entries in data['surfaces'].items():
            require(isinstance(entries, dict) and entries, f'Superfície vazia {surface}')
            for name, checksums in entries.items():
                module_package = data.get('schema') == 'onboarding-1' and surface == 'observer' and name == 'backend/__init__.py'
                require((module_package or PATH_PATTERN.fullmatch(name))
                        and not (surface != 'panel' and name.startswith('dist/')),
                        f'Arquivo fora do delta {surface}/{name}')
                base, target = checksums['before'], checksums['after']
                require((base is None or SHA_PATTERN.fullmatch(base)) and SHA_PATTERN.fullmatch(target),
                        'SHA-256 inválido no manifesto')
                path = self.bundle / surface / name
                check_path(path, self.bundle)
                content = path.read_bytes()
                require(sha(content) == target, f'Arquivo fora da autorização {surface}/{name}')
                self.files.setdefault(surface, {})[name] = content

    def records(self):
        trusted(self.release, directory=True)
        trusted(self.state)
        state = json.loads(self.state.read_bytes())
        require(state['commit'] == self.commit and state['manifest_sha256'] == self.approved_sha,
                'Registro da operação divergente')
        return state

    def save(self, state, **updates):
        state.update(updates)
        atomic(self.state, (json.dumps(state, sort_keys=True) + '\n').encode(), 0o600)

    def config_changes(self, backups):
        settings_pin = b' ' + self.tags['settings'].encode() + b' '
        settings = backups[SETTINGS_DROPIN]
        if self.pairing_unit is not None:
            directory = str(PAIRING_DIRECTORY).encode()
            settings_pin = (b' --mount=type=bind,src=' + directory + b',dst=' + directory
                            + b',readonly' + settings_pin)
            settings = replace_unique(settings, b'[Service]\n',
                                      b'[Service]\nExecStartPre=/usr/bin/install -d -m 0750 -o 999 -g 987 '
                                      + directory + b'\n')
        return {
            COMPOSE: replace_unique(backups[COMPOSE], f'    image: {self.bases["panel"][1]}\n'.encode(),
                                    f'    image: {self.tags["panel"]}\n'.encode()),
            SETTINGS_DROPIN: replace_unique(settings, (' ' + BASES['settings'][1] + ' ').encode(), settings_pin),
            OBSERVER_DROPIN: replace_unique(backups[OBSERVER_DROPIN], f'WorkingDirectory={OBSERVER_BASE}\n'.encode(),
                                             f'WorkingDirectory={self.release / "observer"}\n'.encode()),
        }

    def prepare_pairing_unit(self, raw):
        raw = replace_unique(raw, b'WorkingDirectory=/srv/doers/platform/app\n',
                             f'WorkingDirectory={self.release / "observer"}\n'.encode())
        bridge_sha = self.data['hermes_pins']['scripts/whatsapp-bridge/bridge.js']
        require(SHA_PATTERN.fullmatch(bridge_sha), 'Pin do bridge inválido')
        return replace_unique(raw, b'EnvironmentFile=/etc/doers/whatsapp-pairing.env\n',
                              f'Environment=DOERS_PAIRING_NODE_SHA256={PAIRING_NODE_SHA}\n'
                              f'Environment=DOERS_PAIRING_BRIDGE_SHA256={bridge_sha}\n'
                              f'Environment=PYTHONPATH={self.pairing_python_path()}\n'.encode())

    def pairing_python_path(self):
        return ':'.join(str(self.release / 'observer' / 'vendor' / name) for name in sorted(self.wheels))

    def verify_qr_renderer(self):
        # A temporary, more restrictive unit uses the real interpreter and UID/GID.
        # It imports the packaged renderer and handles only a fixed fixture string.
        run('/usr/bin/systemd-run', '--quiet', '--wait', '--collect', '--pipe',
            '--property=User=999', '--property=Group=987', '--property=PrivateTmp=yes',
            '--property=PrivateNetwork=yes', '--property=NoNewPrivileges=yes',
            '--property=ProtectSystem=strict', '--property=ProtectHome=yes',
            '--property=RestrictAddressFamilies=AF_UNIX',
            f'--property=WorkingDirectory={self.release / "observer"}',
            f'--setenv=PYTHONPATH={self.pairing_python_path()}',
            '/usr/bin/python3', '-B', '-c',
            'import base64; from backend.whatsapp_native_pairing_service import qr_png; '
            'result=qr_png("doers-release-fixture"); '
            'assert base64.b64decode(result.split(",",1)[1]).startswith(b"\\x89PNG\\r\\n\\x1a\\n")',
            timeout=30)

    def pairing_idle(self, *, before_install=False):
        require(not PAIRING_ARM.exists() and not PAIRING_ARM.is_symlink(), 'Há uma janela de pareamento armada')
        require(systemctl('show', 'steve-gateway.service', '-p', 'ActiveState', '--value') == 'active',
                'Gateway Steve fora de operação; confira se há uma manutenção em andamento')
        state = systemctl('show', PAIRING_UNIT, '-p', 'ActiveState', '--value')
        require(state == 'inactive', 'Executor de pareamento em execução ou em falha')
        if before_install:
            require(not PAIRING_FILE.exists() and not PAIRING_FILE.is_symlink(), 'Unit de pareamento já instalada')
            require(not CUTOVER_MANIFEST.exists() and not CUTOVER_MANIFEST.is_symlink(), 'Manifesto de troca já instalado')
            if CUTOVER_MANIFEST.parent.exists() or CUTOVER_MANIFEST.parent.is_symlink():
                trusted(CUTOVER_MANIFEST.parent, directory=True)

    def binding_base(self, state=None):
        mount = docker('inspect', '--format', '{{range .Mounts}}{{if eq .Destination "'
                       + BINDING_DESTINATION + '"}}{{println .Type .RW .Source}}{{end}}{{end}}', BASES['settings'][0])
        require(mount == f'bind false {BINDING}', 'O mount do binding de configurações mudou')
        require(self.approved_binding_sha is not None, 'Informe o checksum administrativo prévio do binding')
        raw = binding_contents()
        require(sha(raw) == self.approved_binding_sha, 'Hash do binding de configurações mudou')
        if state is not None:
            require(state['binding_before'] == self.approved_binding_sha, 'Binding fora da aprovação do estágio')
        return raw

    def base_configuration(self):
        backups = {}
        for path, checksum in self.config_hashes.items():
            trusted(path)
            data = path.read_bytes()
            require(sha(data) == checksum, f'Configuração mudou {path}')
            backups[path] = data
        self.config_changes(backups)
        return backups

    def verify_base(self):
        if self.data.get('catalog_predecessor'):
            layers = image_layers(self.bases['panel'][2])
            original = image_layers(BASES['panel'][2])
            require(len(layers) == len(original) + 1 and layers[:-1] == original,
                    'Linhas da imagem de catálogo não correspondem à base')
            require(application_sha(BASES['panel'][0], 'backend/platform.py') == CATALOG_PLATFORM_SHA,
                    'Filtro de catálogo ativo divergiu')
        for surface, (container, tag, expected) in self.bases.items():
            require(image_id(tag) == expected == running_image(container), f'Base de imagem mudou {surface}')
            for name, sums in self.data['surfaces'][surface].items():
                if sums['before']:
                    require(application_sha(container, name) == sums['before'], f'Base mudou {surface}/{name}')
                else:
                    require(docker('exec', container, 'sh', '-c',
                                   'test ! -e "$1" && test ! -L "$1" && printf absent', 'probe', '/app/' + name)
                            == 'absent', f'Arquivo já existe {surface}/{name}')
        require(systemctl('show', OBSERVER, '-p', 'WorkingDirectory', '--value') == str(OBSERVER_BASE),
                'WorkingDirectory do observador mudou')
        for name, sums in self.data['surfaces']['observer'].items():
            location = OBSERVER_BASE / name
            if sums['before']:
                check_path(location, OBSERVER_BASE)
                require(sha(location.read_bytes()) == sums['before'], f'Base do observador mudou {name}')
            else:
                require(not location.exists() and not location.is_symlink(), f'Arquivo já existe {name}')
        for name, checksum in self.data['hermes_pins'].items():
            require(re.fullmatch(r'(?:gateway|plugins|scripts)/[a-z][a-z0-9_/.-]+', name)
                    and '..' not in Path(name).parts and SHA_PATTERN.fullmatch(checksum), 'Pin do Hermes inválido')
            path = Path('/srv/doers/steve-runtime/source') / name
            require(sha(path.read_bytes()) == checksum, f'Fonte Hermes divergente {name}')

    def build_image(self, surface):
        _, base_tag, expected = self.bases[surface]
        output = self.tags[surface]
        context = self.release / surface
        copy = ''.join(f'COPY {name} /app/{name}\n' for name in self.files[surface])
        atomic(context / 'Dockerfile', f'FROM {base_tag}\n{copy}'.encode())
        docker('build', '--pull=false', '--network=none', '--tag', output, str(context), timeout=110)
        layers = image_layers(output)
        parent = image_layers(expected)
        require(layers[:len(parent)] == parent and len(layers) > len(parent), f'Imagem derivada de base diferente {surface}')
        module = 'app' if surface == 'panel' else 'integration_configuration_service'
        docker('run', '--rm', '--pull=never', '--network=none', '--read-only', '--cap-drop=ALL', '--user=999:987',
               '--security-opt=no-new-privileges:true', '--entrypoint=python', output, '-B', '-c',
               f'import backend.{module}', timeout=30)
        return image_id(output)

    def stage(self):
        backups = self.base_configuration()
        self.verify_base()
        if self.pairing_unit is not None:
            self.pairing_idle(before_install=True)
            approved_binding = self.binding_base()
            candidate_binding = binding_patch(approved_binding)
            require(sha(PAIRING_NODE.read_bytes()) == PAIRING_NODE_SHA, 'Node do executor divergiu')
        if self.release.exists():
            state = self.records()
            require(state['status'] == 'staged', 'Release já registrada; consulte o estado antes de continuar')
            self.verify_staged(state)
            return state
        self.release.mkdir(mode=0o755)
        state = {'commit': self.commit, 'manifest_sha256': self.approved_sha, 'status': 'staging'}
        self.save(state)
        for path, data in backups.items():
            atomic(self.release / (path.parent.name + '-' + path.name), data, 0o600)
        if self.pairing_unit is not None:
            atomic(self.release / 'binding.before.json', approved_binding, 0o600)
            atomic(self.release / PAIRING_UNIT, self.pairing_unit)
            atomic(self.release / PAIRING_CUTOVER, self.cutover)
            atomic(self.release / CUTOVER_MANIFEST.name, self.cutover_manifest, 0o600)
            vendor = self.release / 'observer' / 'vendor'
            vendor.mkdir(parents=True, mode=0o755)
            for name, content in self.wheels.items():
                atomic(vendor / name, content)
            self.save(state, binding_before=sha(approved_binding), binding_after=sha(candidate_binding))
        for surface, files in self.files.items():
            for name, content in files.items():
                dest = self.release / surface / name
                dest.parent.mkdir(exist_ok=True, parents=True, mode=0o755)
                atomic(dest, content)
        for name, checksum in self.observer_support().items():
            source = OBSERVER_BASE / name
            check_path(source, OBSERVER_BASE)
            content = source.read_bytes()
            require(sha(content) == checksum, f'Dependência do observador mudou {name}')
            atomic(self.release / 'observer' / name, content)
        images = {surface: self.build_image(surface) for surface in self.bases}
        run('/usr/bin/python3', '-B', '-m', 'backend.whatsapp_status_service', '--help',
            cwd=self.release / 'observer', timeout=10)
        if self.pairing_unit is not None:
            run('/usr/bin/python3', '-B', '-m', 'backend.whatsapp_native_pairing_service', '--help',
                cwd=self.release / 'observer', timeout=10)
            run('/usr/bin/systemd-analyze', 'verify', '--man=no', str(self.release / PAIRING_UNIT), timeout=30)
            run('/usr/bin/python3', '-B', '-c',
                'import runpy,sys; from pathlib import Path; '
                'runpy.run_path(sys.argv[1])["load_manifest"](Path(sys.argv[2]))',
                str(self.release / PAIRING_CUTOVER), str(self.release / CUTOVER_MANIFEST.name),
                cwd=self.release / 'observer', timeout=10)
            self.verify_qr_renderer()
        self.save(state, images=images, status='staged')
        return state

    def verify_staged(self, state):
        if self.pairing_unit is not None:
            unit = self.release / PAIRING_UNIT
            trusted(unit)
            require(unit.read_bytes() == self.pairing_unit, 'Unit preparada divergiu')
            utility = self.release / PAIRING_CUTOVER
            trusted(utility)
            require(utility.read_bytes() == self.cutover, 'Utilitário de troca preparado divergiu')
            manifest = self.release / CUTOVER_MANIFEST.name
            trusted(manifest)
            require(manifest.read_bytes() == self.cutover_manifest, 'Manifesto de troca preparado divergiu')
            for name, content in self.wheels.items():
                vendor = self.release / 'observer' / 'vendor' / name
                check_path(vendor, self.release)
                require(vendor.read_bytes() == content, f'Wheel preparada divergiu {name}')
            self.binding_backup(state)
        for surface, files in self.data['surfaces'].items():
            for name, checksum in files.items():
                path = self.release / surface / name
                check_path(path, self.release)
                require(sha(path.read_bytes()) == checksum['after'], f'Arquivo preparado divergiu {surface}/{name}')
        for name, checksum in self.observer_support().items():
            path = self.release / 'observer' / name
            check_path(path, self.release)
            require(sha(path.read_bytes()) == checksum, f'Dependência preparada divergiu {name}')
        for surface in self.bases:
            require(image_id(self.tags[surface]) == state['images'][surface], f'Imagem preparada divergiu {surface}')

    def binding_backup(self, state):
        backup = self.release / 'binding.before.json'
        trusted(backup)
        before = backup.read_bytes()
        require(sha(before) == state['binding_before'], 'Backup do binding fora da autorização')
        after = binding_patch(before)
        require(sha(after) == state['binding_after'], 'Patch de binding fora da autorização')
        return before, after

    def observer_support(self):
        return {name: checksum for name, checksum in OBSERVER_SUPPORT.items()
                if name not in self.files['observer']}

    def verify_transition(self, target, state):
        image = state['images'] if target else {surface: base[2] for surface, base in self.bases.items()}
        for unit, sock in SOCKETS.items():
            wait_for(unit, lambda: service_socket_ready(unit, sock))
        for surface, (container, _, _) in self.bases.items():
            wait_for(surface, lambda: running_image(container) == image[surface])
        wait_for('painel', lambda: docker('inspect', '--format', '{{.State.Health.Status}}', BASES['panel'][0]) == 'healthy')
        for surface, (container, _, _) in self.bases.items():
            for name, values in self.data['surfaces'][surface].items():
                expected = values['after' if target else 'before']
                if expected:
                    require(application_sha(container, name) == expected, f'Arquivo ativo divergiu {surface}/{name}')
        column = 'after' if target else 'before'
        verify_public({name: entry[column] for name, entry in self.data['surfaces']['panel'].items()
                       if name.startswith('dist/') and entry[column]})

    def activate(self, target, state):
        image = state['images'] if target else {surface: base[2] for surface, base in self.bases.items()}
        systemctl('daemon-reload')
        observer_directory = self.release / 'observer' if target else OBSERVER_BASE
        observer_pid = systemctl('show', OBSERVER, '-p', 'MainPID', '--value')
        if observer_pid == '0' or (Path('/proc') / observer_pid / 'cwd').resolve() != observer_directory:
            systemctl('restart', OBSERVER, timeout=50)
        wait_for(OBSERVER, lambda: service_socket_ready(OBSERVER, SOCKETS[OBSERVER]))
        containers = docker('ps', '--format', '{{.Names}}').splitlines()
        if BASES['settings'][0] not in containers or running_image(BASES['settings'][0]) != image['settings']:
            systemctl('restart', SETTINGS, timeout=50)
        wait_for(SETTINGS, lambda: service_socket_ready(SETTINGS, SOCKETS[SETTINGS]))
        if BASES['panel'][0] not in containers or running_image(BASES['panel'][0]) != image['panel']:
            docker('compose', '-p', 'platform', '-f', str(COMPOSE), 'up', '-d', '--no-deps', '--force-recreate',
                   '--no-build', '--pull', 'never', 'panel', timeout=75)

    def restore(self, state):
        backups = {}
        for path, checksum in self.config_hashes.items():
            backup = self.release / (path.parent.name + '-' + path.name)
            trusted(backup)
            backups[path] = backup.read_bytes()
            require(sha(backups[path]) == checksum, f'Backup não corresponde à origem {path}')
        staged = self.config_changes(backups)
        for path, data in backups.items():
            trusted(path)
            require(path.read_bytes() in (staged[path], data), f'Configuração fora da operação em curso {path}')
        for surface, (container, tag, base) in self.bases.items():
            require(image_id(tag) == base, f'Tag de reversão fora da base {surface}')
            # A failed recreation can leave the container absent or exited while preserving its image.
            if container in docker('ps', '-a', '--format', '{{.Names}}').splitlines():
                require(running_image(container) in (base, state['images'][surface]),
                        f'Imagem ativa fora da operação em curso {surface}')
        if self.pairing_unit is not None:
            self.pairing_idle()
            if PAIRING_FILE.exists() or PAIRING_FILE.is_symlink():
                trusted(PAIRING_FILE)
                require(PAIRING_FILE.read_bytes() == self.pairing_unit, 'Unit de pareamento fora da operação')
            if CUTOVER_MANIFEST.exists() or CUTOVER_MANIFEST.is_symlink():
                trusted(CUTOVER_MANIFEST.parent, directory=True)
                trusted(CUTOVER_MANIFEST)
                require(CUTOVER_MANIFEST.read_bytes() == self.cutover_manifest, 'Manifesto de troca fora da operação')
            before_binding, after_binding = self.binding_backup(state)
            current_binding = binding_contents()
            require(current_binding in (before_binding, after_binding), 'Binding fora da operação em curso')
        protected = service_snapshot()
        self.save(state, status='rolling_back')
        for path, data in backups.items():
            if path.read_bytes() != data:
                atomic(path, data, stat.S_IMODE(path.stat().st_mode))
        if self.pairing_unit is not None:
            if current_binding != before_binding:
                replace_binding(after_binding, before_binding)
            PAIRING_FILE.unlink(missing_ok=True)
            CUTOVER_MANIFEST.unlink(missing_ok=True)
            if state.get('cutover_directory_created'):
                try:
                    CUTOVER_MANIFEST.parent.rmdir()
                except OSError as error:
                    if error.errno not in (errno.ENOENT, errno.ENOTEMPTY):
                        raise
        self.activate(False, state)
        self.verify_transition(False, state)
        require(service_snapshot() == protected, 'Serviço protegido mudou durante a reversão')
        self.save(state, status='rolled_back')
        return state

    def apply(self):
        state = self.records()
        require(state['status'] == 'staged', 'Aplicação requer um release preparado; consulte o registro')
        require(self.data['ready_to_apply'] and self.pairing_unit is not None,
                'Pacote de preparação: falta incorporar e validar o executor aprovado')
        self.verify_staged(state)
        backups = self.base_configuration()
        self.verify_base()
        self.pairing_idle(before_install=True)
        binding = self.binding_base(state)
        expected_binding, candidate_binding = self.binding_backup(state)
        require(binding == expected_binding, 'Binding mudou desde a preparação')
        protected = service_snapshot()
        create_cutover_directory = not CUTOVER_MANIFEST.parent.exists()
        self.save(state, status='applying', cutover_directory_created=create_cutover_directory)
        try:
            if create_cutover_directory:
                CUTOVER_MANIFEST.parent.mkdir(mode=0o700)
            atomic(CUTOVER_MANIFEST, self.cutover_manifest, 0o600)
            atomic(PAIRING_FILE, self.pairing_unit)
            replace_binding(expected_binding, candidate_binding)
            for path, content in self.config_changes(backups).items():
                atomic(path, content, stat.S_IMODE(path.stat().st_mode))
            self.activate(True, state)
            self.verify_transition(True, state)
            require(service_snapshot() == protected, 'Serviço protegido mudou durante a publicação')
            self.save(state, status='applied')
        except Exception:
            self.restore(state)
            raise
        return state

    def rollback(self):
        state = self.records()
        require(state['status'] in ('applied', 'applying', 'rolling_back'), 'Não há publicação ativa para reverter')
        return self.restore(state)


class OnboardingRelease(Release):
    """Advance the installed pairing pilot without changing its binding or session."""

    def __init__(self, bundle, approved_sha, data):
        self.bundle, self.approved_sha, self.data = bundle, approved_sha, data
        self.commit = data['commit']
        require(data['base'] == ONBOARDING_BASE and GIT_PATTERN.fullmatch(self.commit),
                'Base ou commit do onboarding inválido')
        require(set(data['surfaces']) == {'panel', 'settings', 'observer'}, 'Superfícies do onboarding inválidas')
        self.release = PLATFORM / 'releases' / ('steve-whatsapp-onboarding-' + self.commit[:12])
        self.state = self.release / 'state.json'
        self.root_source = self.release / 'observer'
        self.read_surfaces(data)
        before = data['predecessor']
        require(set(before['images']) == set(BASES), 'Imagens predecessoras divergentes')
        self.bases = {}
        for surface, (container, _, _) in BASES.items():
            entry = before['images'][surface]
            tag, digest = entry['tag'], entry['digest']
            require(re.fullmatch(r'doers-platform:[a-z0-9][a-z0-9.-]{0,100}', tag) and
                    re.fullmatch(r'sha256:[a-f0-9]{64}', digest), f'Identidade da imagem inválida {surface}')
            self.bases[surface] = (container, tag, digest)
        self.tags = {surface: f'doers-platform:steve-whatsapp-onboarding-{surface}-{self.commit[:12]}'
                     for surface in self.bases}
        self.observer_base = Path(before['observer_directory'])
        require(self.observer_base.parts[:len(PLATFORM.parts) + 1] == (*PLATFORM.parts, 'releases')
                and '..' not in self.observer_base.parts and self.observer_base != self.root_source,
                'Árvore anterior do observador inválida')
        require(set(before['config']) == {str(path) for path in ONBOARDING_CONFIG},
                'Inventário administrativo incompleto')
        self.config_hashes = {path: before['config'][str(path)] for path in ONBOARDING_CONFIG}
        for path, digest in self.config_hashes.items():
            if path in (SYSTEMD / ACTIVATION, SYSTEMD / ACTIVATION_TIMER, SETTINGS_SLICE_FILE):
                require(digest is None, f'Já existe ativação em {path}')
            elif path != TMPFILES or digest is not None:
                require(isinstance(digest, str) and SHA_PATTERN.fullmatch(digest), f'Hash inválido {path}')
        self.approved_binding_sha = before['binding_sha256']
        require(SHA_PATTERN.fullmatch(self.approved_binding_sha), 'Hash do binding inválido')
        self.groups = before['groups']
        require(set(self.groups) == {TICKET_GROUP, REPLAY_GROUP} and len(set(self.groups.values())) == 2 and all(
            type(gid) is int and 100 <= gid < 999 and gid != 987 for gid in self.groups.values()),
            'Grupos dedicados inválidos')
        require(set(data['wheels']) == PAIRING_WHEELS and data['libatomic'] == LIBATOMIC_SHA,
                'Dependências nativas fora da autorização')
        self.wheels = {name: self.payload('vendor/' + name, digest) for name, digest in data['wheels'].items()}
        self.vendor = {**self.wheels, LIBATOMIC: self.payload('vendor/' + LIBATOMIC, LIBATOMIC_SHA)}
        paths = {*HOST_SOURCES.values(), *ACTIVATION_FILES}
        require(set(data['host']) == {'deploy/' + name for name in paths}, 'Artefatos de host fora do escopo')
        self.host = {name: self.payload('host/deploy/' + name, data['host']['deploy/' + name]) for name in paths}
        self.pairing_unit = self.prepare_pairing_unit(self.host[PAIRING_UNIT])
        self.pairing_unit = self.pairing_isolation(self.pairing_unit)
        self.cutover_manifest = self.make_cutover_manifest()

    def payload(self, name, digest):
        path = self.bundle / name
        check_path(path, self.bundle)
        content = path.read_bytes()
        require(SHA_PATTERN.fullmatch(digest) and sha(content) == digest, f'Artefato fora da autorização {name}')
        return content

    def make_cutover_manifest(self):
        return (json.dumps(dict(
            schema=1, organization_id=ORG, agent_id=AGENT, session=str(SESSION),
            gateway_state='/srv/doers/steve/gateway_state.json', port=3000,
            bridge_script_hash=self.data['hermes_pins']['scripts/whatsapp-bridge/bridge.js'][:16],
            version_file=str(self.root_source / 'deploy' / PAIRING_CUTOVER),
            version_sha256=sha(self.host[PAIRING_CUTOVER]),
        ), sort_keys=True) + '\n').encode()

    def admin_bytes(self, path):
        if not os.path.lexists(path):
            return None
        check_path(path, path.parent)
        return path.read_bytes()

    def pairing_isolation(self, unit):
        group_line = f'SupplementaryGroups={REPLAY_GROUP}\n'.encode()
        if b'SupplementaryGroups=' not in unit:
            unit = replace_unique(unit, b'\nGroup=987\n', b'\nGroup=987\n' + group_line)
        require(unit.count(b'SupplementaryGroups=') == 1 and group_line in unit,
                'Grupo do executor fora do contrato')
        if b'StateDirectory=doers-whatsapp-native-pairing\n' in unit:
            unit = replace_unique(unit, b'StateDirectory=doers-whatsapp-native-pairing\nStateDirectoryMode=0700\n', b'')
        if b'RuntimeDirectory=doers-whatsapp-pairing\n' in unit:
            unit = replace_unique(unit, b'RuntimeDirectory=doers-whatsapp-pairing\nRuntimeDirectoryMode=0750\n'
                                  b'RuntimeDirectoryPreserve=yes\n', b'')
        if not any(str(REPLAY_DIR).encode() in line for line in unit.splitlines()
                   if line.startswith(b'ReadWritePaths=')):
            unit = replace_unique(unit, b'ReadWritePaths=/srv/doers/steve/platforms/whatsapp /run/doers-whatsapp-pairing',
                                  b'ReadWritePaths=/srv/doers/steve/platforms/whatsapp /run/doers-whatsapp-pairing '
                                  + str(REPLAY_DIR).encode())
        return unit

    def panel_compose(self, raw):
        lines = raw.splitlines(keepends=True)
        start, = [index for index, line in enumerate(lines) if line == b'  panel:\n']
        end = next((index for index in range(start + 1, len(lines)) if lines[index].strip()
                    and not lines[index].startswith((b'    ', b'  #'))), len(lines))
        panel = b''.join(lines[start:end])
        require(b'    group_add:' not in panel and str(TICKET_FILE).encode() not in raw
                and PANEL_TICKET.encode() not in raw, 'Mount ou grupo do painel já definido')
        panel = replace_unique(panel, f'    image: {self.bases["panel"][1]}\n'.encode(),
                               f'    image: {self.tags["panel"]}\n'.encode())
        volumes = re.search(rb'^    volumes:\n( {4,})- ', panel, re.MULTILINE)
        require(volumes is not None, 'Lista de volumes do painel sem montagem inicial')
        ticket = volumes[1] + f'- {TICKET_FILE}:{PANEL_TICKET}:ro\n'.encode()
        panel = replace_unique(panel, b'    volumes:\n',
                               f'    group_add: ["{self.groups[TICKET_GROUP]}"]\n    volumes:\n'.encode() + ticket)
        return b''.join(lines[:start]) + panel + b''.join(lines[end:])

    def groups_ready(self, *, create=False):
        for name, gid in self.groups.items():
            by_name = [entry for entry in grp.getgrall() if entry.gr_name == name or entry.gr_gid == gid]
            require(not any(account.pw_gid == gid for account in pwd.getpwall()) and
                    (not by_name or (len(by_name) == 1 and by_name[0].gr_name == name
                                     and by_name[0].gr_gid == gid and not by_name[0].gr_mem)),
                    f'Colisão no grupo dedicado {name}')
            if create and not by_name:
                run('/usr/sbin/groupadd', '--system', '--gid', str(gid), name)
                group = grp.getgrnam(name)
                require(group.gr_gid == gid and not group.gr_mem, f'Grupo divergente {name}')

    def system_groups(self, unit):
        pid = systemctl('show', unit, '-p', 'MainPID', '--value')
        require(pid.isdecimal() and int(pid) > 1, f'Unit sem PID {unit}')
        fields = (Path('/proc') / pid / 'status').read_text().splitlines()
        group, = [line.partition(':')[2].split() for line in fields if line.startswith('Groups:')]
        primary, = [line.partition(':')[2].split() for line in fields if line.startswith('Gid:')]
        return set(group + primary)

    def private_directory(self, path, gid, mode, *, create):
        trusted(path.parent, directory=True)
        if not os.path.lexists(path):
            if not create:
                return False
            path.mkdir(mode=0o700)
            os.chown(path, 0, gid)
            path.chmod(mode)
        info = path.lstat()
        require(stat.S_ISDIR(info.st_mode) and (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) == (0, gid, mode),
                f'Diretório privado fora do contrato {path}')
        return True

    def host_prerequisites(self, *, create=False):
        self.groups_ready(create=create)
        ticket_gid, replay_gid = self.groups[TICKET_GROUP], self.groups[REPLAY_GROUP]
        if self.private_directory(TICKET_DIR, 0, 0o700, create=create):
            if create and not os.path.lexists(TICKET_FILE):
                with tempfile.NamedTemporaryFile(dir=TICKET_DIR, prefix='.ticket-') as stream:
                    os.fchown(stream.fileno(), 0, ticket_gid)
                    os.fchmod(stream.fileno(), 0o440)
                    stream.write(secrets.token_bytes(32))
                    stream.flush()
                    os.fsync(stream.fileno())
                    os.link(stream.name, TICKET_FILE, follow_symlinks=False)
                descriptor = os.open(TICKET_DIR, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
            if os.path.lexists(TICKET_FILE):
                info = TICKET_FILE.lstat()
                require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_gid == ticket_gid
                        and stat.S_IMODE(info.st_mode) == 0o440 and info.st_size == 32 and info.st_nlink == 1,
                        'Metadados da chave de atestado divergiram')
        self.private_directory(REPLAY_DIR, replay_gid, 0o2770, create=create)

    def runtime_metadata(self):
        info = PAIRING_DIRECTORY.lstat()
        require(stat.S_ISDIR(info.st_mode), 'O diretório do socket deixou de ser um diretório')
        return [info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)]

    def migrate_runtime(self, before, after):
        descriptor = os.open(PAIRING_DIRECTORY, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            old = os.fstat(descriptor)
            current = [old.st_uid, old.st_gid, stat.S_IMODE(old.st_mode)]
            require(current in (before, after), 'Metadados do diretório do socket divergiram')
            if current != after:
                os.fchown(descriptor, *after[:2])
                os.fchmod(descriptor, after[2])
            actual = PAIRING_DIRECTORY.lstat()
            require((old.st_dev, old.st_ino) == (actual.st_dev, actual.st_ino) and self.runtime_metadata() == after,
                    'O bind do socket mudou de inode ou permissão')
        finally:
            os.close(descriptor)

    def tmpfiles(self):
        old = b'd /run/doers-whatsapp-pairing 0750 999 987 -\n'
        runtime = f'd {PAIRING_DIRECTORY} 2775 root {REPLAY_GROUP} -\n'.encode()
        replay = f'd {REPLAY_DIR} 2770 root {REPLAY_GROUP} -\n'.encode()
        source = self.host[HOST_SOURCES[TMPFILES]]
        if old in source:
            source = replace_unique(source, old, runtime + replay)
        require([line for line in source.splitlines(keepends=True) if not line.startswith(b'#') and line.strip()]
                == [runtime, replay], 'tmpfiles não corresponde ao contrato de pareamento')
        return source

    def config_changes(self, backups):
        settings = backups[SETTINGS_DROPIN]
        directory = str(PAIRING_DIRECTORY).encode()
        require(settings.count(b'src=' + directory + b',dst=' + directory + b',readonly') == 1,
                'Mount readonly do executor ausente no predecessor')
        settings = replace_unique(settings, b'ExecStartPre=/usr/bin/install -d -m 0750 -o 999 -g 987 ' + directory + b'\n',
                                  f'ExecStartPre=/usr/bin/systemd-tmpfiles --create {TMPFILES}\n'.encode())
        observer = backups[OBSERVER_FILE]
        switch = f' --activation-status {ACTIVATION_STATE / "status.json"}'.encode()
        command, = [line for line in observer.splitlines() if line.startswith(b'ExecStart=') and
                    b'-m backend.whatsapp_status_service ' in line]
        require(switch in self.host[HOST_SOURCES[OBSERVER_FILE]] and b' --activation-status ' not in command
                and b'ExecStart=' not in backups[OBSERVER_DROPIN], 'ExecStart efetivo do observador divergiu')
        activation = replace_unique(self.host[ACTIVATION],
                                    b'WorkingDirectory=/usr/local/lib/doers-whatsapp-activation\n',
                                    f'WorkingDirectory={self.root_source}\n'.encode())
        return {
            COMPOSE: self.panel_compose(backups[COMPOSE]),
            SETTINGS_DROPIN: replace_unique(settings, f' {self.bases["settings"][1]} '.encode(),
                                            f' --cgroup-parent={SETTINGS_SLICE} {self.tags["settings"]} '.encode()),
            OBSERVER_DROPIN: replace_unique(backups[OBSERVER_DROPIN],
                                             f'WorkingDirectory={self.observer_base}\n'.encode(),
                                             f'WorkingDirectory={self.root_source}\n'.encode()),
            OBSERVER_FILE: replace_unique(observer, command + b'\n', command + switch + b'\n'),
            PAIRING_FILE: self.pairing_unit,
            PAIRING_PREDECESSOR_DROPIN: None,
            CUTOVER_MANIFEST: self.cutover_manifest,
            SYSTEMD / ACTIVATION: activation,
            SYSTEMD / ACTIVATION_TIMER: self.host[ACTIVATION_TIMER],
            TMPFILES: self.tmpfiles(),
            SETTINGS_SLICE_FILE: SETTINGS_SLICE_BYTES,
        }

    def base_configuration(self):
        backups = {path: self.admin_bytes(path) for path in self.config_hashes}
        for path, digest in self.config_hashes.items():
            raw = backups[path]
            require((sha(raw) if raw is not None else None) == digest, f'Configuração mudou {path}')
            trusted(path.parent, directory=True)
        self.config_changes(backups)
        return backups

    def verify_hermes(self):
        for name, checksum in self.data['hermes_pins'].items():
            require(re.fullmatch(r'(?:gateway|plugins|scripts)/[a-z][a-z0-9_/.-]+', name)
                    and '..' not in Path(name).parts and SHA_PATTERN.fullmatch(checksum), 'Pin do Hermes inválido')
            path = Path('/srv/doers/steve-runtime/source') / name
            require(sha(path.read_bytes()) == checksum, f'Fonte Hermes divergente {name}')

    def verify_base(self):
        for surface, (container, tag, expected) in self.bases.items():
            require(image_id(tag) == expected == running_image(container), f'Base de imagem mudou {surface}')
            for name, sums in self.data['surfaces'][surface].items():
                verify_application_file(container, name, sums['before'])
        require(systemctl('show', OBSERVER, '-p', 'WorkingDirectory', '--value') == str(self.observer_base),
                'WorkingDirectory do observador mudou')
        for name, sums in self.data['surfaces']['observer'].items():
            path = self.observer_base / name
            if sums['before'] is None:
                require(not os.path.lexists(path), f'Arquivo já existe observer/{name}')
            else:
                check_path(path, self.observer_base)
                require(sha(path.read_bytes()) == sums['before'], f'Base mudou observer/{name}')
        self.verify_hermes()

    def no_pending_work(self):
        markers = (PAIRING_ARM, ACTIVATION_STATE / 'transaction.json',
                   Path('/srv/doers/steve/.drain_request.json'),
                   Path('/run/doers-whatsapp-cutover-recovery.json'),
                   SESSION.parent / '.doers-whatsapp-cutover.json',
                   SESSION.parent / '.doers-whatsapp-cutover.json.new')
        require(not any(os.path.lexists(path) for path in markers) and
                not any(SESSION.parent.glob('.doers-whatsapp-pair-*')) and
                not any(SESSION.parent.glob('.doers-whatsapp-ready-*')),
                'Existe pareamento ou recuperação pendente')
        phase = ACTIVATION_STATE / 'status.json'
        if os.path.lexists(phase):
            row = json.loads(self.admin_bytes(phase))
            require(row.get('phase') in ('connected', 'failed'), 'Ativação pede reconciliação')
        require(systemctl('show', 'steve-gateway.service', '-p', 'ActiveState', '--value') == 'active',
                'Gateway original fora de operação')

    def host_unit(self, unit, active, *, dropins=''):
        path = SYSTEMD / unit
        fragment = str(path) if os.path.lexists(path) else ''
        for key, expected in (('FragmentPath', fragment), ('DropInPaths', dropins), ('ActiveState', active)):
            require(systemctl('show', unit, '-p', key, '--value') == expected,
                    f'Unit divergiu {unit}/{key}')

    def check(self):
        backups = self.base_configuration()
        docker('compose', '--project-directory', str(PLATFORM), '-p', 'platform', '-f', '-', 'config', '--quiet',
               stdin_bytes=self.panel_compose(backups[COMPOSE]))
        self.verify_base()
        self.binding_base()
        self.no_pending_work()
        self.host_prerequisites()
        require(not self.system_groups('steve-gateway.service').intersection(map(str, self.groups.values())),
                'Gateway tem um grupo dedicado do onboarding')
        require(docker('info', '--format', '{{.CgroupDriver}} {{.CgroupVersion}}') == 'systemd 2',
                'Docker exige o driver systemd em cgroup v2')
        require(Path('/proc/sys/kernel/yama/ptrace_scope').read_text().strip() in ('1', '2', '3'),
                'Yama precisa restringir ptrace entre processos da conta compartilhada')
        require(docker('exec', BASES['panel'][0], 'id', '-g') == '987',
                'GID primário do painel divergiu de 987')
        require(self.runtime_metadata() == [999, 987, 0o750], 'Metadados do diretório do socket divergiram')
        self.host_unit(OBSERVER, 'active', dropins=str(OBSERVER_DROPIN))
        self.host_unit(PAIRING_UNIT, 'inactive', dropins=str(PAIRING_PREDECESSOR_DROPIN))
        for unit in (ACTIVATION, ACTIVATION_TIMER, SETTINGS_SLICE):
            self.host_unit(unit, 'inactive')
        executor_root = Path(systemctl('show', PAIRING_UNIT, '-p', 'WorkingDirectory', '--value'))
        require(executor_root.parts[:len(PLATFORM.parts) + 1] == (*PLATFORM.parts, 'releases')
                and '..' not in executor_root.parts and executor_root != self.observer_base,
                'Árvore efetiva do executor anterior divergiu')
        executor = executor_root / EXECUTOR_SOURCE
        check_path(executor, executor_root)
        require(sha(executor.read_bytes()) == self.data['executor_before_sha256'],
                'Fonte efetiva do executor anterior divergiu')
        require(not os.path.lexists(SYSTEMD / 'timers.target.wants' / ACTIVATION_TIMER) and
                not os.path.lexists(SYSTEMD / 'multi-user.target.wants' / PAIRING_UNIT),
                'Dependência persistente preexistente fora da operação')
        parent, session = SESSION.parent.lstat(), SESSION.lstat()
        require(stat.S_ISDIR(parent.st_mode) and parent.st_uid == 999 and not parent.st_mode & 0o022
                and stat.S_ISDIR(session.st_mode) and session.st_uid == 999 and stat.S_IMODE(session.st_mode) == 0o700,
                'Metadados da sessão oficial precisam de conciliação antes da publicação')
        require(sha(PAIRING_NODE.read_bytes()) == PAIRING_NODE_SHA, 'Node do executor divergiu')
        return dict(status='checked', commit=self.commit,
                    files={surface: len(entries) for surface, entries in self.files.items()})

    def stage_payload(self):
        files = {self.root_source / 'deploy' / name: self.host[name] for name in ACTIVATION_FILES}
        files.update({self.root_source / 'vendor' / name: source for name, source in self.vendor.items()})
        for surface, entries in self.files.items():
            files.update({self.release / surface / name: source for name, source in entries.items()})
        return files

    def verify_staged(self, state):
        for path, expected in self.stage_payload().items():
            check_path(path, self.release)
            require(path.read_bytes() == expected, f'Artefato preparado divergiu {path}')
        for surface in self.bases:
            require(image_id(self.tags[surface]) == state['images'][surface], f'Imagem preparada divergiu {surface}')

    def verify_host_programs(self, effects):
        with tempfile.TemporaryDirectory(prefix='validate-', dir=self.release) as temporary:
            temporary = Path(temporary)
            for path, source in effects.items():
                if path.suffix in ('.service', '.timer', '.slice'):
                    atomic(temporary / path.name, source)
            run('/usr/bin/systemd-analyze', 'verify', '--man=no',
                *(str(path) for path in temporary.iterdir()), timeout=30)
        run('/usr/bin/python3', '-EsB', '-c', 'import deploy.whatsapp_native_pairing_activation',
            cwd=self.root_source, timeout=10)
        run('/usr/bin/python3', '-EsB', '-m', 'backend.whatsapp_status_service', '--help',
            cwd=self.root_source, timeout=10)
        self.verify_qr_renderer()
        preload = str(self.root_source / 'vendor' / LIBATOMIC)
        require(run('/usr/bin/systemd-run', '--quiet', '--wait', '--collect', '--pipe',
                    '--property=User=999', '--property=Group=987', '--property=PrivateNetwork=yes',
                    '--property=NoNewPrivileges=yes', '--property=ProtectSystem=strict',
                    '/usr/bin/env', '-i', 'PATH=/usr/bin:/bin', 'LANG=C.UTF-8', 'LD_PRELOAD=' + preload,
                    str(PAIRING_NODE), '--version', timeout=20) == 'v26.12.1', 'Node do executor divergiu no Linux')

    def stage(self):
        self.check()
        if self.release.exists():
            state = self.records()
            require(state['status'] in ('staged', 'rolled_back'), 'Release já registrada; consulte o estado')
            self.verify_staged(state)
            if state['status'] == 'rolled_back':
                self.staged_config()
                self.save(state, status='staged', arming=False)
            return state
        self.release.mkdir(mode=0o755)
        state = dict(commit=self.commit, manifest_sha256=self.approved_sha, status='staging')
        self.save(state)
        backups = self.base_configuration()
        modes = {}
        for path, content in backups.items():
            if content is not None:
                modes[str(path)] = stat.S_IMODE(path.stat().st_mode)
                atomic(self.backup(path), content, 0o600)
        for path, content in self.stage_payload().items():
            path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            atomic(path, content)
        images = {surface: self.build_image(surface) for surface in self.bases}
        self.verify_host_programs(self.config_changes(backups))
        self.save(state, status='staged', images=images, modes=modes)
        return state

    def backup(self, path):
        return self.release / ('before-' + path.parent.name + '-' + path.name)

    def staged_config(self):
        backups = {}
        for path, digest in self.config_hashes.items():
            raw = self.admin_bytes(self.backup(path))
            require((sha(raw) if raw is not None else None) == digest, f'Backup fora da autorização {path}')
            backups[path] = raw
        return backups, self.config_changes(backups)

    def write_configuration(self, values, modes):
        for path, content in values.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, content, modes.get(str(path), 0o644))

    def switch(self, target, state):
        systemctl('daemon-reload')
        settings_image = state['images']['settings'] if target else self.bases['settings'][2]
        panel_image = state['images']['panel'] if target else self.bases['panel'][2]
        observer_directory = self.root_source if target else self.observer_base
        require(systemctl('show', OBSERVER, '-p', 'WorkingDirectory', '--value') == str(observer_directory),
                'WorkingDirectory efetivo do observador divergiu')
        expected_dropins = '' if target else str(PAIRING_PREDECESSOR_DROPIN)
        require(systemctl('show', PAIRING_UNIT, '-p', 'DropInPaths', '--value') == expected_dropins,
                'Drop-ins efetivos do executor divergiram')
        actual_pairing_root = systemctl('show', PAIRING_UNIT, '-p', 'WorkingDirectory', '--value')
        require(actual_pairing_root == (str(self.root_source) if target else state['executor_before_directory']),
                'WorkingDirectory efetivo do executor divergiu')
        if target:
            self.host_unit(ACTIVATION, 'inactive')
            self.host_unit(ACTIVATION_TIMER, 'inactive')
            require(systemctl('show', ACTIVATION, '-p', 'WorkingDirectory', '--value') == str(self.root_source),
                    'WorkingDirectory efetivo da ativação divergiu')
        observer_pid = systemctl('show', OBSERVER, '-p', 'MainPID', '--value')
        if observer_pid == '0' or (Path('/proc') / observer_pid / 'cwd').resolve() != observer_directory:
            systemctl('restart', OBSERVER, timeout=50)
        wait_for(OBSERVER, lambda: service_socket_ready(OBSERVER, SOCKETS[OBSERVER]))
        if target:
            systemctl('start', PAIRING_UNIT, timeout=30)
            wait_for(PAIRING_UNIT, lambda: service_socket_ready(PAIRING_UNIT, Path(PAIRING_SOCKET)))
        running = docker('ps', '--format', '{{.Names}}').splitlines()
        if BASES['settings'][0] not in running or running_image(BASES['settings'][0]) != settings_image:
            systemctl('restart', SETTINGS, timeout=50)
        if BASES['panel'][0] not in running or running_image(BASES['panel'][0]) != panel_image:
            docker('compose', '-p', 'platform', '-f', str(COMPOSE), 'up', '-d', '--no-deps', '--force-recreate',
                   '--no-build', '--pull', 'never', 'panel', timeout=75)
        self.verify_transition(target, state)
        for surface, (container, _, _) in self.bases.items():
            for name, sums in self.data['surfaces'][surface].items():
                verify_application_file(container, name, sums['after' if target else 'before'])

    def verify_isolation(self):
        panel, settings = (self.bases[surface][0] for surface in ('panel', 'settings'))
        mount_query = ('{{range .Mounts}}{{if eq .Destination "' + PANEL_TICKET +
                       '"}}{{println .Type .RW .Source}}{{end}}{{end}}')
        require(docker('inspect', '--format', mount_query, panel) == f'bind false {TICKET_FILE}' and
                not docker('inspect', '--format', mount_query, settings), 'Mount da chave fora do painel')
        ticket_gid, replay_gid = (str(self.groups[group]) for group in (TICKET_GROUP, REPLAY_GROUP))
        panel_groups = docker('exec', panel, 'id', '-G').split()
        settings_groups = docker('exec', settings, 'id', '-G').split()
        require(ticket_gid in panel_groups and replay_gid not in panel_groups
                and not {ticket_gid, replay_gid}.intersection(settings_groups), 'Grupos dos containers divergiram')
        access = ('import os; '
                  f'fd=os.open({PANEL_TICKET!r},os.O_RDONLY|os.O_NOFOLLOW); '
                  'assert os.fstat(fd).st_size==32; os.close(fd); print("ticket-readable")')
        require(docker('exec', panel, 'python', '-EsB', '-c', access) == 'ticket-readable',
                'Painel ativo sem leitura da chave')
        pid, identity, parent = docker('inspect', '--format', '{{.State.Pid}} {{.Id}} {{.HostConfig.CgroupParent}}',
                                       settings).split()
        require(pid.isdecimal() and int(pid) > 1 and SHA_PATTERN.fullmatch(identity) and parent == SETTINGS_SLICE,
                'Configuração cgroup de settings divergiu')
        require((Path('/proc') / pid / 'cgroup').read_text().splitlines() ==
                [f'0::/{SETTINGS_SLICE}/docker-{identity}.scope'], 'Processo settings fora da slice dedicada')
        groups = self.system_groups(PAIRING_UNIT)
        require(replay_gid in groups and ticket_gid not in groups, 'Grupo ativo do executor divergiu')

    def verify_pairing_idle(self):
        # The timer is stopped first. The broker then refuses START and serializes
        # this redacted read after any START already admitted before the stop.
        probe = ('from uuid import uuid4; from backend.operations import OperationClient; '
                 'from backend.whatsapp_pairing_contract import STATUS; '
                 f'row,=OperationClient({PAIRING_SOCKET!r}).request(STATUS,{ORG!r},{AGENT!r},'
                 'profile_id="default",actor_id=str(uuid4()))["integrations"]; '
                 'assert row["state"] in ("disconnected","expired","error") and not row["can_connect"] '
                 'and not row["qr_data_url"]; print("idle")')
        result = docker('exec', BASES['settings'][0], 'python', '-EsB', '-c', probe, timeout=20)
        require(result == 'idle', 'Executor ainda tem uma operação')

    def stop_workers(self, state):
        timer = systemctl('show', ACTIVATION_TIMER, '-p', 'ActiveState', '--value')
        require(timer in ('active', 'inactive', 'failed'), 'Timer de ativação fora de estado conhecido')
        if timer == 'active':
            systemctl('stop', ACTIVATION_TIMER, timeout=15)
        try:
            activation = systemctl('show', ACTIVATION, '-p', 'ActiveState', '--value')
            pairing = systemctl('show', PAIRING_UNIT, '-p', 'ActiveState', '--value')
            require(activation in ('inactive', 'failed'), 'Worker de ativação ainda em execução')
            require(pairing in ('active', 'inactive', 'failed') or (
                pairing == 'activating' and not state.get('arming') and
                systemctl('show', PAIRING_UNIT, '-p', 'SubState', '--value') == 'auto-restart'),
                'Executor fora de estado conhecido')
            if pairing == 'active' and state.get('arming'):
                self.verify_pairing_idle()
            self.no_pending_work()
            for unit, unit_state in ((ACTIVATION, activation), (PAIRING_UNIT, pairing)):
                if unit_state == 'failed':
                    require(systemctl('show', unit, '-p', 'MainPID', '--value') == '0' and
                            systemctl('show', unit, '-p', 'ControlPID', '--value') == '0',
                            f'Unit em falha ainda tem processo {unit}')
        except Exception:
            if timer == 'active':
                systemctl('start', ACTIVATION_TIMER, timeout=15)
            raise
        if pairing in ('active', 'activating'):
            systemctl('stop', PAIRING_UNIT, timeout=20)
        for unit, unit_state in ((PAIRING_UNIT, pairing), (ACTIVATION, activation), (ACTIVATION_TIMER, timer)):
            if unit_state == 'failed':
                systemctl('reset-failed', unit, timeout=15)
        if os.path.lexists(SYSTEMD / 'timers.target.wants' / ACTIVATION_TIMER):
            systemctl('disable', ACTIVATION_TIMER)
        if os.path.lexists(SYSTEMD / 'multi-user.target.wants' / PAIRING_UNIT):
            systemctl('disable', PAIRING_UNIT)

    def retire_settings_slice(self):
        if systemctl('show', SETTINGS_SLICE, '-p', 'ActiveState', '--value') == 'inactive':
            return
        require(not SETTINGS_SLICE_FILE.exists() and
                systemctl('show', SETTINGS_SLICE, '-p', 'ControlGroup', '--value') == '/' + SETTINGS_SLICE,
                'Slice do onboarding não corresponde à reversão')
        events = (Path('/sys/fs/cgroup') / SETTINGS_SLICE / 'cgroup.events').read_text().splitlines()
        require('populated 0' in events, 'A slice de settings ainda abriga processos')
        systemctl('stop', SETTINGS_SLICE)

    def restore(self, state):
        before, target = self.staged_config()
        for path, data in before.items():
            require(self.admin_bytes(path) in (data, target[path]), f'Configuração fora da publicação {path}')
        for surface, (container, tag, base) in self.bases.items():
            require(image_id(tag) == base, f'Tag de reversão fora da base {surface}')
            if container in docker('ps', '-a', '--format', '{{.Names}}').splitlines():
                require(running_image(container) in (base, state['images'][surface]),
                        f'Imagem fora da publicação {surface}')
        self.no_pending_work()
        protected = service_snapshot()
        self.stop_workers(state)
        self.save(state, status='rolling_back')
        self.migrate_runtime([0, self.groups[REPLAY_GROUP], 0o2775], [999, 987, 0o750])
        self.write_configuration(before, state['modes'])
        self.switch(False, state)
        self.retire_settings_slice()
        require(service_snapshot() == protected, 'Serviço protegido mudou durante a reversão')
        self.save(state, status='rolled_back')
        return state

    def apply(self):
        state = self.records()
        require(state['status'] == 'staged', 'A aplicação requer stage concluído')
        self.verify_staged(state)
        self.check()
        before, target = self.staged_config()
        protected = service_snapshot()
        executor_before_directory = systemctl('show', PAIRING_UNIT, '-p', 'WorkingDirectory', '--value')
        self.save(state, status='applying', executor_before_directory=executor_before_directory)
        try:
            for path, data in before.items():
                require(self.admin_bytes(path) == data, f'Configuração mudou antes da troca {path}')
            self.host_prerequisites(create=True)
            self.migrate_runtime([999, 987, 0o750], [0, self.groups[REPLAY_GROUP], 0o2775])
            self.write_configuration(target, state['modes'])
            self.switch(True, state)
            self.binding_base()
            self.no_pending_work()
            self.verify_isolation()
            self.verify_pairing_idle()
            require(service_snapshot() == protected, 'Serviço protegido mudou durante a publicação')
            systemctl('enable', PAIRING_UNIT)
            self.save(state, arming=True)
            systemctl('enable', '--now', ACTIVATION_TIMER, timeout=30)
            require(systemctl('show', ACTIVATION_TIMER, '-p', 'ActiveState', '--value') == 'active',
                    'Timer de ativação não iniciou')
            self.save(state, status='applied')
        except Exception:
            self.restore(state)
            raise
        return state


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('action', choices=('check', 'stage', 'apply', 'rollback'))
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--binding-sha256')
    args = parser.parse_args()
    require(os.geteuid() == 0, 'Execute pela identidade administrativa da Hostinger')
    require(args.bundle.is_absolute() and SHA_PATTERN.fullmatch(args.manifest_sha256), 'Argumentos inválidos')
    require(args.binding_sha256 is None or SHA_PATTERN.fullmatch(args.binding_sha256), 'Checksum do binding inválido')
    trusted(PLATFORM, directory=True)
    trusted(PUBLISH_LOCK.parent, directory=True)
    path = args.bundle / 'manifest.json'
    check_path(path, args.bundle)
    raw = path.read_bytes()
    require(sha(raw) == args.manifest_sha256, 'Manifesto fora da autorização')
    data = json.loads(raw)
    onboarding = data.get('schema') == 'onboarding-1'
    require(not onboarding or sys.platform == 'linux', 'A publicação de onboarding requer Linux/systemd')
    if args.action == 'check':
        require(onboarding, 'Check é exclusivo da release de onboarding')
        print(json.dumps(OnboardingRelease(args.bundle, args.manifest_sha256, data).check(), sort_keys=True))
        return
    descriptor = os.open(PUBLISH_LOCK, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(descriptor, 'wb') as lock:
        trusted(PUBLISH_LOCK)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        release = (OnboardingRelease(args.bundle, args.manifest_sha256, data) if onboarding else
                   Release(args.bundle, args.manifest_sha256, args.binding_sha256))
        print(json.dumps(getattr(release, args.action)(), sort_keys=True))


if __name__ == '__main__':
    main()
