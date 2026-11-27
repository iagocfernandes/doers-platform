#!/usr/bin/python3
"""Administrator-only stage, apply, and rollback for this Hostinger release."""
import argparse
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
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


def run(*command, timeout=30, cwd=None):
    environment = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'HOME': '/nonexistent', 'LANG': 'C.UTF-8'}
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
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
        self.files = {}
        for surface, entries in data['surfaces'].items():
            require(isinstance(entries, dict) and entries, f'Superfície vazia {surface}')
            for name, checksums in entries.items():
                require(PATH_PATTERN.fullmatch(name) and not (surface != 'panel' and name.startswith('dist/')),
                        f'Arquivo fora do delta {surface}/{name}')
                base, target = checksums['before'], checksums['after']
                require((base is None or SHA_PATTERN.fullmatch(base)) and SHA_PATTERN.fullmatch(target),
                        'SHA-256 inválido no manifesto')
                path = bundle / surface / name
                check_path(path, bundle)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('action', choices=('stage', 'apply', 'rollback'))
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--binding-sha256')
    args = parser.parse_args()
    require(os.geteuid() == 0, 'Execute pela identidade administrativa da Hostinger')
    require(args.bundle.is_absolute() and SHA_PATTERN.fullmatch(args.manifest_sha256), 'Argumentos inválidos')
    require(args.binding_sha256 is None or SHA_PATTERN.fullmatch(args.binding_sha256), 'Checksum do binding inválido')
    trusted(PLATFORM, directory=True)
    trusted(PUBLISH_LOCK.parent, directory=True)
    descriptor = os.open(PUBLISH_LOCK, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(descriptor, 'wb') as lock:
        trusted(PUBLISH_LOCK)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        release = Release(args.bundle, args.manifest_sha256, args.binding_sha256)
        print(json.dumps(getattr(release, args.action)(), sort_keys=True))


if __name__ == '__main__':
    main()
