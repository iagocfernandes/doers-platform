"""Teste de fumaça do provedor de memória Holographic embutido na imagem.

Roda sem rede, num HERMES_HOME e num banco temporários. Confere que:
- o Hermes encontra ``holographic`` como provedor embutido (sem instalar pela rede);
- o numpy da imagem carrega;
- um fato em português é gravado e volta numa busca com outra forma da palavra.

Não lê nem escreve a home real do tenant.
"""

import os
import sys
import tempfile
from pathlib import Path


def main():
    with tempfile.TemporaryDirectory(prefix='holo-smoke-') as home:
        os.environ['HERMES_HOME'] = home
        import numpy  # noqa: F401 - a dependência precisa existir na imagem

        from plugins.memory import find_provider_dir
        provider_dir = find_provider_dir('holographic')
        expected = Path('/opt/hermes/plugins/memory/holographic')
        if provider_dir is None or provider_dir.resolve() != expected.resolve():
            raise SystemExit('holographic_not_bundled')

        from plugins.memory import load_memory_provider
        provider = load_memory_provider('holographic', register_skills=False)
        if provider is None or provider.name != 'holographic':
            raise SystemExit('holographic_not_loadable')

        from plugins.memory.holographic.retrieval import FactRetriever
        from plugins.memory.holographic.store import MemoryStore
        store = MemoryStore(db_path=Path(home) / 'memory_store.db')
        try:
            store.add_fact('Gustavo prefere treinar à noite; o treino de manhã não funciona para ele.',
                           category='user_pref', tags='treino rotina')
            hits = FactRetriever(store).search('treinos de manhã')
            if not any('treinar' in hit.get('content', '') for hit in hits):
                raise SystemExit('holographic_recall_failed')
        finally:
            store.close()
    print('holographic_smoke_passed')


if __name__ == '__main__':
    sys.exit(main())
