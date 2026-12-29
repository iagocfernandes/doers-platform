#!/usr/bin/env python3
"""Monta, confere e desmonta a sala de trabalho de um agente criado pelo painel (decisão 28).

    python3 -IB sala-do-agente.py criar <perfil>
    python3 -IB sala-do-agente.py conferir <perfil>
    python3 -IB sala-do-agente.py desmontar <perfil>

Roda como root. A sala é um container sem rede, sem privilégios e com o sistema só para leitura. Ela
enxerga uma pasta do painel, a das entregas deste agente. O Hermes entra por um socket, com o terminal
remoto que ele já tem; nem ele nem a sala recebem acesso ao Docker.

Criar não muda o agente: quem liga a sala é `python -m backend.agent_room`. Desmontar guarda as
entregas; desligue o agente antes.
"""
import argparse
import hashlib
import os
from pathlib import Path
import pwd
import re
import subprocess
import time

SOURCE = Path(__file__).resolve().parents[1] / 'agent-room'
PROFILE = re.compile(r'agent-[a-f0-9]{16}')
UID = 10999  # O mesmo do Dockerfile; não existe no servidor, então fora da sala não é ninguém.
MARK = '.ativa'
# Ao fechar a conexão, o Hermes baixa a pasta dele na sala inteira antes de conferir o tamanho. O corte fica do lado
# do servidor, porque dentro da sala o agente poderia desfazê-lo. As entregas não passam por aqui.
LIMIT = 256 * 1024 * 1024


def run(*command, **options):
    return subprocess.run([str(part) for part in command], check=True, text=True, **options)


def image():
    digest = hashlib.sha256(b''.join((SOURCE / name).read_bytes() for name in ('Dockerfile', 'requisitos.txt', 'sshd_config', 'entrar.sh', 'shell.sh')))
    return 'doers-sala:' + digest.hexdigest()[:12]


def container(profile, base, media, gid):
    """O comando inteiro que cria a sala: tudo o que ela pode está aqui."""
    room, shared = base / profile, media / 'salas' / profile
    return ['docker', 'run', '--detach', '--name', 'doers-sala-' + profile, '--restart', 'unless-stopped', '--init',
            '--network', 'none', '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
            '--user', f'{UID}:{gid}', '--memory', '1g', '--memory-swap', '1g', '--cpus', '1', '--pids-limit', '256',
            '--ulimit', 'fsize=104857600', '--ulimit', 'core=0', '--log-opt', 'max-size=1m', '--log-opt', 'max-file=2',
            '--tmpfs', f'/home/sala:rw,nosuid,nodev,size=512m,mode=0700,uid={UID},gid={gid}',
            '--tmpfs', '/tmp:rw,nosuid,nodev,size=128m,mode=1777',
            '--volume', f'{room}/porta:/run/sala', '--volume', f'{room}/regras:/etc/sala:ro',
            '--volume', f'{shared}:{shared}', image()]


def folder(path, uid, gid, mode):
    path.mkdir(exist_ok=True)
    if path.is_symlink():
        raise SystemExit(f'{path} é um link; nada foi feito.')
    os.chown(path, uid, gid)
    path.chmod(mode)


def write(path, text, uid, gid, mode):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        os.fchown(stream.fileno(), uid, gid)
        os.fchmod(stream.fileno(), mode)
        stream.write(text)


def ssh_config(profile, room):
    return (f'Host sala-{profile}\n'
            f'  ProxyCommand /usr/bin/python3 -I {room}/porta.py {room}/porta/porta.sock {LIMIT}\n'
            f'  HostKeyAlias sala-{profile}\n'
            f'  UserKnownHostsFile {room}/chaves/conhecida\n'
            '  GlobalKnownHostsFile /dev/null\n'
            '  IdentitiesOnly yes\n'
            '  ForwardAgent no\n')


def create(profile, base, media, owner, ssh):
    room = base / profile
    if subprocess.run(['docker', 'inspect', 'doers-sala-' + profile], capture_output=True, check=False).returncode == 0:
        raise SystemExit('Esta sala já existe.')
    if subprocess.run(['docker', 'image', 'inspect', image()], capture_output=True, check=False).returncode:
        run('docker', 'build', '--quiet', '--tag', image(), SOURCE)
    base.mkdir(parents=True, exist_ok=True)
    base.chmod(0o755)
    folder(room, 0, 0, 0o755)
    folder(room / 'porta', UID, owner.pw_gid, 0o750)
    folder(room / 'regras', 0, 0, 0o755)
    folder(room / 'chaves', owner.pw_uid, owner.pw_gid, 0o700)
    entry, host = room / 'chaves' / 'entrada', room / 'regras' / 'chave-da-sala'
    for key in (entry, host):
        for old in (key, key.with_name(key.name + '.pub')):
            old.unlink(missing_ok=True)
        run('ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'sala-' + profile, '-f', key)
    os.chown(entry, owner.pw_uid, owner.pw_gid)
    os.chown(host, UID, owner.pw_gid)
    host.chmod(0o400)
    write(room / 'regras' / 'quem-entra', entry.with_name('entrada.pub').read_text(), 0, 0, 0o644)
    write(room / 'chaves' / 'conhecida', f'sala-{profile} ' + host.with_name('chave-da-sala.pub').read_text(),
          owner.pw_uid, owner.pw_gid, 0o600)
    write(room / 'porta.py', (SOURCE / 'porta.py').read_text(), 0, 0, 0o644)
    write(ssh / f'doers-sala-{profile}.conf', ssh_config(profile, room), 0, 0, 0o644)
    folder(media / 'salas', owner.pw_uid, owner.pw_gid, 0o700)
    # A sala entra pelo grupo: abre as pastas de cada execução, mas não cria nem troca nada neste nível.
    folder(media / 'salas' / profile, owner.pw_uid, owner.pw_gid, 0o750)
    run(*container(profile, base, media, owner.pw_gid), stdout=subprocess.DEVNULL)
    for _ in range(40):
        if (room / 'porta' / 'porta.sock').exists():
            break
        time.sleep(.25)
    check(profile, base, media, owner)
    # A marca diz ao painel que este agente já gera arquivos.
    write(media / 'salas' / profile / MARK, '', owner.pw_uid, owner.pw_gid, 0o440)


def check(profile, base, media, owner):
    """Entra como o Hermes entra e confirma o que a sala não alcança."""
    script = ('set -ex; test "$(id -u)" = %d; test "$(ls /sys/class/net)" = lo; ! touch /usr/x 2>/dev/null; '
              'test "$(umask)" = 0002; ls %s >/dev/null; test ! -e /var/run/docker.sock; soffice --version >/dev/null; echo sala-ok') % (UID, media / 'salas' / profile)
    answer = subprocess.run(['runuser', '-u', owner.pw_name, '--', 'ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                 '-i', str(base / profile / 'chaves' / 'entrada'), f'sala@sala-{profile}', script],
                            capture_output=True, text=True, check=False)
    if answer.returncode or answer.stdout.strip() != 'sala-ok':
        raise SystemExit('A sala respondeu diferente do esperado. ' + ' | '.join(answer.stderr.splitlines()[-3:]))


def dismantle(profile, media, ssh):
    (media / 'salas' / profile / MARK).unlink(missing_ok=True)
    run('docker', 'rm', '--force', 'doers-sala-' + profile, stdout=subprocess.DEVNULL)
    (ssh / f'doers-sala-{profile}.conf').unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('acao', choices=('criar', 'conferir', 'desmontar'))
    parser.add_argument('perfil')
    parser.add_argument('--base', type=Path, default=Path('/srv/doers/salas'))
    parser.add_argument('--midias', type=Path, default=Path('/srv/doers/platform/office/media'))
    parser.add_argument('--usuario', default='steve-staging')
    parser.add_argument('--ssh', type=Path, default=Path('/etc/ssh/ssh_config.d'))
    options = parser.parse_args()
    if not PROFILE.fullmatch(options.perfil):
        raise SystemExit('Só agentes criados pelo painel têm sala.')
    owner = pwd.getpwnam(options.usuario)
    if options.acao == 'criar':
        create(options.perfil, options.base, options.midias, owner, options.ssh)
    elif options.acao == 'conferir':
        check(options.perfil, options.base, options.midias, owner)
    else:
        dismantle(options.perfil, options.midias, options.ssh)
    print('OK', options.acao, options.perfil)


if __name__ == '__main__':
    main()
