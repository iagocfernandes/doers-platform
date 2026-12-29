"""Liga ou desliga, no Hermes, a sala de trabalho de um agente criado pelo painel.

    HERMES_HOME=<casa do Hermes> python -m backend.agent_room ligar <perfil> <chave>
    HERMES_HOME=<casa do Hermes> python -m backend.agent_room desligar <perfil>

Roda com o usuário e o Python do Hermes, sem trabalho em andamento. A sala em si é montada por
deploy/ops/sala-do-agente.py. Vale para as próximas conversas do agente.
"""
import os
from pathlib import Path
import sys

from backend.agent_profiles import NativeAgentProfiles


def main(arguments):
    if len(arguments) not in (2, 3) or arguments[0] != ('ligar' if len(arguments) == 3 else 'desligar'):
        raise SystemExit(__doc__)
    key = Path(arguments[2]) if len(arguments) == 3 else None
    if key is not None and not (key.is_absolute() and key.is_file()):
        raise SystemExit('Chave da sala não encontrada.')
    NativeAgentProfiles(Path(os.environ['HERMES_HOME'])).set_room(arguments[1], key)
    print('OK', *arguments[:2])


if __name__ == '__main__':
    main(sys.argv[1:])
