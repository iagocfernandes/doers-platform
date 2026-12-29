#!/usr/bin/env python3
"""Monta, confere e desmonta a sala de trabalho de um agente criado pelo painel (decisão 28).

    python3 -IB sala-do-agente.py criar <perfil>
    python3 -IB sala-do-agente.py conferir <perfil>
    python3 -IB sala-do-agente.py desmontar <perfil>
    python3 -IB sala-do-agente.py apagar <perfil>

Roda como root. A sala é um container sem rede, sem privilégios e com o sistema só para leitura. Ela
grava só em um disco próprio, de tamanho fixo, onde fica a pasta das entregas deste agente. O Hermes
entra por um socket, com o terminal remoto que ele já tem; nem ele nem a sala recebem acesso ao Docker.

Criar não muda o agente: quem liga a sala é `python -m backend.agent_room`. Desmontar guarda as
entregas; desligue o agente antes. Apagar leva também o disco e as entregas que estão nele.
"""
import argparse
import hashlib
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import time

SOURCE = Path(__file__).resolve().parents[1] / 'agent-room'
PROFILE = re.compile(r'agent-[a-f0-9]{16}')
UID = 10999  # O mesmo do Dockerfile; não existe no servidor, então fora da sala não é ninguém.
MARK = '.ativa'
# Ao fechar a conexão, o Hermes baixa a pasta dele na sala inteira antes de conferir o tamanho. O corte fica do lado
# do servidor, porque dentro da sala o agente poderia desfazê-lo. As entregas não passam por aqui.
DISK = 2048  # MB
SLACK = 4 << 30  # O que continua livre no servidor depois de reservar o disco de uma sala.
LIMIT = 256 * 1024 * 1024


def run(*command, **options):
    return subprocess.run([str(part) for part in command], check=True, text=True, **options)


def image():
    digest = hashlib.sha256(b''.join((SOURCE / name).read_bytes() for name in ('Dockerfile', 'requisitos.txt', 'sshd_config', 'entrar.sh', 'shell.sh')))
    return 'doers-sala:' + digest.hexdigest()[:12]


def container(profile, base, gid):
    """O comando inteiro que cria a sala: tudo o que ela pode está aqui."""
    room = base / profile
    shared = room / 'disco/entregas'

    def mount(source, target, *options):  # Ao contrário de --volume, não cria a origem se o disco não estiver montado.
        return '--mount', ','.join(('type=bind', f'source={source}', f'target={target}', *options))
    return ['docker', 'run', '--detach', '--name', 'doers-sala-' + profile, '--restart', 'unless-stopped', '--init',
            '--network', 'none', '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
            '--user', f'{UID}:{gid}', '--memory', '1g', '--memory-swap', '1g', '--cpus', '1', '--pids-limit', '256',
            '--ulimit', 'fsize=104857600', '--ulimit', 'core=0', '--log-opt', 'max-size=1m', '--log-opt', 'max-file=2',
            '--tmpfs', f'/home/sala:rw,nosuid,nodev,size=512m,mode=0700,uid={UID},gid={gid}',
            '--tmpfs', '/tmp:rw,nosuid,nodev,size=128m,mode=1777',
            *mount(room / 'disco/porta', '/run/sala'), *mount(room / 'regras', '/etc/sala', 'readonly'),
            *mount(shared, shared), image()]


def folder(path, uid, gid, mode):
    path.mkdir(exist_ok=True)
    os.chown(path, uid, gid, follow_symlinks=False)
    path.chmod(mode)


def write(path, text, uid, gid, mode):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        os.fchown(stream.fileno(), uid, gid)
        os.fchmod(stream.fileno(), mode)
        stream.write(text)


def ssh_config(profile, room):
    return (f'Host sala-{profile}\n'
            f'  ProxyCommand /usr/bin/python3 -I {room}/porta.py {room}/disco/porta/porta.sock {LIMIT}\n'
            f'  HostKeyAlias sala-{profile}\n'
            f'  UserKnownHostsFile {room}/chaves/conhecida\n'
            '  GlobalKnownHostsFile /dev/null\n'
            '  IdentitiesOnly yes\n'
            '  ForwardAgent no\n')


def mount_unit(room):
    """Monta o disco da sala também quando o servidor reinicia, antes do Docker."""
    return ('[Unit]\n'
            f'Description=Disco da sala {room.name}\n'
            'Before=docker.service\n'
            '\n[Mount]\n'
            f'What={room}/disco.img\n'
            f'Where={room}/disco\n'
            'Type=ext4\n'
            'Options=loop,nosuid,nodev,noexec\n'
            '\n[Install]\n'
            'WantedBy=multi-user.target\n')


def unit_name(room):
    return run('systemd-escape', '--path', '--suffix=mount', room / 'disco', capture_output=True).stdout.strip()


def image_file(new, size):
    with open(new, 'wb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.truncate(size)
    # Sem estas opções, o Linux termina de formatar depois de montar e devolve ao servidor parte do espaço reservado.
    run('mkfs.ext4', '-q', '-F', '-m', '0', '-E', 'nodiscard,lazy_itable_init=0,lazy_journal_init=0', new)
    with open(new, 'r+b') as stream:  # Reserva só o que falta; o que já foi gravado fica como está.
        os.posix_fallocate(stream.fileno(), 0, size)
        os.fsync(stream.fileno())
    if new.stat().st_blocks * 512 < size:
        raise SystemExit('O servidor não reservou o disco da sala.')


def disk(room, megabytes, units):
    """Tudo o que a sala grava fica em um disco de tamanho fixo, já reservado: cheio, ele só atrapalha a própria sala."""
    file, new = room / 'disco.img', room / 'disco.novo'
    size = (megabytes or DISK) * 1024 * 1024
    if file.exists():
        if megabytes and file.stat().st_size != size:
            raise SystemExit('Esta sala já tem um disco de outro tamanho; nada mudou nele.')
    else:
        new.unlink(missing_ok=True)
        if shutil.disk_usage(room).free < size + SLACK:
            raise SystemExit(f'O servidor precisa ter {(size + SLACK) >> 20} MB livres para criar esta sala.')
        try:
            image_file(new, size)
        except BaseException:
            new.unlink(missing_ok=True)  # O que já foi reservado volta para o servidor.
            raise
        new.rename(file)
    folder(room / 'disco', 0, 0, 0o755)
    write(units / unit_name(room), mount_unit(room), 0, 0, 0o644)
    run('systemctl', 'daemon-reload')
    run('systemctl', 'enable', '--quiet', '--now', unit_name(room))
    if not os.path.ismount(room / 'disco'):
        raise SystemExit('O disco da sala não montou.')


def keys(profile, room, owner):
    """Só o root escreve nestas pastas; o Hermes lê a chave pelo grupo dele."""
    folder(room / 'regras', 0, 0, 0o755)
    folder(room / 'chaves', 0, owner.pw_gid, 0o750)
    entry, host = room / 'chaves' / 'entrada', room / 'regras' / 'chave-da-sala'
    for key in (entry, host):
        for old in (key, key.with_name(key.name + '.pub')):
            old.unlink(missing_ok=True)
        run('ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'sala-' + profile, '-f', key)
    os.chown(entry, 0, owner.pw_gid)
    entry.chmod(0o640)
    os.chown(host, UID, owner.pw_gid)
    host.chmod(0o400)
    write(room / 'regras' / 'quem-entra', entry.with_name('entrada.pub').read_text(), 0, 0, 0o644)
    write(room / 'chaves' / 'conhecida', f'sala-{profile} ' + host.with_name('chave-da-sala.pub').read_text(), 0, 0, 0o644)


def exists(profile):
    return subprocess.run(['docker', 'inspect', 'doers-sala-' + profile], capture_output=True, check=False).returncode == 0


def create(profile, base, owner, ssh, units, megabytes):
    room = base / profile
    if exists(profile):
        raise SystemExit('Esta sala já existe.')
    if subprocess.run(['docker', 'image', 'inspect', image()], capture_output=True, check=False).returncode:
        run('docker', 'build', '--quiet', '--tag', image(), SOURCE)
    base.mkdir(parents=True, exist_ok=True)
    # Quem controla uma pasta acima poderia trocar as de baixo enquanto o root trabalha nelas.
    for parent in (base, *base.parents):
        info = parent.lstat()
        if info.st_uid or not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o022:
            raise SystemExit(f'{parent} precisa ser uma pasta que só o root altera; nada foi feito.')
    base.chmod(0o755)
    folder(room, 0, 0, 0o755)
    disk(room, megabytes, units)
    keys(profile, room, owner)
    write(room / 'porta.py', (SOURCE / 'porta.py').read_text(), 0, 0, 0o644)
    write(ssh / f'doers-sala-{profile}.conf', ssh_config(profile, room), 0, 0, 0o644)
    # O que a sala anterior deixou junto do socket não serve mais e poderia ocupar o lugar dele.
    run('rm', '-rf', '--one-file-system', room / 'disco/porta')
    folder(room / 'disco/porta', UID, owner.pw_gid, 0o750)
    # A sala entra pelo grupo: abre as pastas de cada execução, mas não cria nem troca nada neste nível.
    folder(room / 'disco/entregas', owner.pw_uid, owner.pw_gid, 0o750)
    run(*container(profile, base, owner.pw_gid), stdout=subprocess.DEVNULL)
    for _ in range(40):
        if (room / 'disco/porta/porta.sock').exists():
            break
        time.sleep(.25)
    check(profile, base, owner)
    # A marca diz ao painel que este agente já gera arquivos.
    write(room / 'disco/entregas' / MARK, '', owner.pw_uid, owner.pw_gid, 0o440)


def check(profile, base, owner):
    """Entra como o Hermes entra e confirma o que a sala não alcança."""
    if not os.path.ismount(base / profile / 'disco'):
        raise SystemExit('O disco da sala não está montado.')
    script = ('set -ex; test "$(id -u)" = %d; test "$(ls /sys/class/net)" = lo; ! touch /usr/x 2>/dev/null; '
              'test "$(umask)" = 0002; ls %s >/dev/null; test ! -e /var/run/docker.sock; soffice --version >/dev/null; echo sala-ok') % (UID, base / profile / 'disco/entregas')
    answer = subprocess.run(['runuser', '-u', owner.pw_name, '--', 'ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                 '-i', str(base / profile / 'chaves' / 'entrada'), f'sala@sala-{profile}', script],
                            capture_output=True, text=True, check=False)
    if answer.returncode or answer.stdout.strip() != 'sala-ok':
        raise SystemExit('A sala respondeu diferente do esperado. ' + ' | '.join(answer.stderr.splitlines()[-3:]))


def dismantle(profile, base, ssh):
    (base / profile / 'disco/entregas' / MARK).unlink(missing_ok=True)
    run('docker', 'rm', '--force', 'doers-sala-' + profile, stdout=subprocess.DEVNULL)
    (ssh / f'doers-sala-{profile}.conf').unlink(missing_ok=True)


def erase(profile, base, units):
    room = base / profile
    if exists(profile):
        raise SystemExit('Desmonte a sala antes de apagar.')
    if (units / unit_name(room)).exists():
        run('systemctl', 'disable', '--quiet', '--now', unit_name(room))
    if os.path.ismount(room / 'disco'):
        raise SystemExit('O disco da sala ainda está em uso; nada foi apagado.')
    (units / unit_name(room)).unlink(missing_ok=True)
    run('systemctl', 'daemon-reload')
    if room.exists():
        shutil.rmtree(room)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('acao', choices=('criar', 'conferir', 'desmontar', 'apagar'))
    parser.add_argument('perfil')
    parser.add_argument('--base', type=Path, default=Path('/srv/doers/salas'))
    parser.add_argument('--usuario', default='steve-staging')
    parser.add_argument('--disco', type=int, help=f'tamanho em MB, reservado ao criar ({DISK})')
    parser.add_argument('--ssh', type=Path, default=Path('/etc/ssh/ssh_config.d'))
    parser.add_argument('--unidades', type=Path, default=Path('/etc/systemd/system'))
    options = parser.parse_args()
    if not PROFILE.fullmatch(options.perfil):
        raise SystemExit('Só agentes criados pelo painel têm sala.')
    if not options.base.is_absolute() or options.disco is not None and options.disco < 64:
        raise SystemExit('Pasta ou tamanho de disco inválido.')
    owner = pwd.getpwnam(options.usuario)
    if options.acao == 'criar':
        create(options.perfil, options.base, owner, options.ssh, options.unidades, options.disco)
    elif options.acao == 'conferir':
        check(options.perfil, options.base, owner)
    elif options.acao == 'desmontar':
        dismantle(options.perfil, options.base, options.ssh)
    else:
        erase(options.perfil, options.base, options.unidades)
    print('OK', options.acao, options.perfil)


if __name__ == '__main__':
    main()
