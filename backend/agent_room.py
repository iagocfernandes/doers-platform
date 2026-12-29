"""Liga ou desliga, no Hermes, a sala de trabalho de um agente criado pelo painel.

    HERMES_HOME=<casa do Hermes> python -m backend.agent_room ligar <perfil> <chave>
    HERMES_HOME=<casa do Hermes> python -m backend.agent_room desligar <perfil>

Roda com o usuário e o Python do Hermes, sem trabalho em andamento. A sala em si é montada por
deploy/ops/sala-do-agente.py. Vale para as próximas conversas do agente. Só liga a partir do Hermes 1.0.8;
antes de voltar a uma versão anterior, desligue a sala.
"""
import os
from pathlib import Path
import sys

from backend.agent_profiles import NativeAgentProfiles
from backend.operations import BrokerError


def main(arguments):
    if len(arguments) not in (2, 3) or arguments[0] != ('ligar' if len(arguments) == 3 else 'desligar'):
        raise SystemExit(__doc__)
    key = Path(arguments[2]) if len(arguments) == 3 else None
    if key is not None and not (key.is_absolute() and key.is_file()):
        raise SystemExit('Chave da sala não encontrada.')
    try:
        NativeAgentProfiles(Path(os.environ['HERMES_HOME'])).set_room(arguments[1], key)
    except BrokerError as error:
        if error.code != 'hermes_version_unsupported':
            raise
        raise SystemExit('A sala exige o Hermes 1.0.8 ou mais novo. Nada mudou no agente.') from None
    print('OK', *arguments[:2])


if __name__ == '__main__':
    main(sys.argv[1:])
