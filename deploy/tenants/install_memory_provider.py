"""Instala o provedor de memória Holographic na imagem (roda como root no build).

1. numpy de memory-requirements.txt, só wheel binário com hash conferido, em /opt/dependencies;
2. cópia de vendor/holographic para a pasta de provedores embutidos do Hermes;
3. memory_smoke.py sem rede, como o usuário do runtime usaria.
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TARGET = Path('/opt/hermes/plugins/memory/holographic')
DEPENDENCIES = Path('/opt/dependencies')


def make_readable(path):
    for root, dirs, files in os.walk(path):
        for name in dirs:
            os.chmod(os.path.join(root, name), 0o755)
        for name in files:
            os.chmod(os.path.join(root, name), 0o644)
    os.chmod(path, 0o755)


def main():
    env = dict(os.environ, PIP_DISABLE_PIP_VERSION_CHECK='1')
    subprocess.run(['/opt/tools/python/bin/python3', '-m', 'pip', 'install', '--no-cache-dir', '--no-deps',
                    '--only-binary=:all:', '--require-hashes', '--target', str(DEPENDENCIES),
                    '-r', str(HERE / 'memory-requirements.txt')], check=True, env=env)
    for path in DEPENDENCIES.glob('numpy*'):
        make_readable(path)
    if TARGET.exists():
        shutil.rmtree(TARGET)
    shutil.copytree(HERE / 'vendor/holographic', TARGET, ignore=shutil.ignore_patterns('PROVENANCE.md', '__pycache__'))
    make_readable(TARGET)
    smoke_env = dict(os.environ, PYTHONPATH='/opt/platform:/opt/hermes:/opt/dependencies:/usr/lib/python3/dist-packages',
                     HERMES_RUNTIME_DIR='/opt/tools')
    subprocess.run(['/opt/tenant-venv/bin/python3', '-S', '-B', str(HERE / 'memory_smoke.py')], check=True, env=smoke_env)


if __name__ == '__main__':
    sys.exit(main())
