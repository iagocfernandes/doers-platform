# Memória local Holographic num tenant

O Hermes guarda a memória nativa em `MEMORY.md` e `USER.md`, que juntos aceitam cerca de 3.500 caracteres. Num agente pessoal esse espaço lota em semanas. Depois disso o agente para de gravar fatos novos. O provedor Holographic guarda fatos num SQLite dentro da home do tenant (`memory_store.db`). Ele busca por palavras, entende português e não usa rede nem chave de API.

## O que vai na imagem

- `vendor/holographic/`: cópia conferida do plugin no commit fixado. A procedência e a conferência estão em `vendor/holographic/PROVENANCE.md`.
- `memory-requirements.txt`: o `numpy`, fixado por hash. O `snowballstemmer` já está na imagem base.
- `install_memory_provider.py` roda como root no build e faz três coisas:
  - instala o numpy em `/opt/dependencies`, só a partir de wheel com hash conferido;
  - copia o plugin para `/opt/hermes/plugins/memory/holographic`, a pasta de provedores embutidos do Hermes;
  - roda `memory_smoke.py`.
- Dois caminhos de build chamam esse mesmo script:
  - `Dockerfile.release`, usado num build completo;
  - `Dockerfile.memory`, uma camada incremental `FROM` a imagem catalog que já roda. Não repete overlays: muda só `/opt/platform`, o numpy e o plugin. É o caminho quando a imagem base foi removida do host ou quando se quer o menor risco.
- `memory_smoke.py` confere quatro pontos, sem rede e numa home temporária:
  - o Hermes acha o provedor embutido;
  - o numpy carrega;
  - um fato em português é gravado;
  - o fato volta numa busca.

Como o provedor vem embutido, o Hermes não tenta instalar o plugin do catálogo pela rede, e a pasta somente leitura do Python não precisa mudar.

## O que vai na configuração

`memory_provider_stage.py` muda só `home/config.yaml`:

- `memory.provider: holographic`;
- em `plugins.hermes-memory-store`:
  - `scope: user`: um banco por pessoa, para que o que outra pessoa diz não vire fato do dono;
  - `mirror_memory_writes: true`;
  - `auto_extract: false`;
  - `recall_indicator: false`, para não sair uma mensagem extra no WhatsApp a cada recordação;
  - `recall_source: off`.

Os dois arquivos env ficam idênticos. Sem `--stage` o script só simula e imprime as chaves de memória antes e depois.

## Ordem da troca

A configuração só pode chegar ao gateway junto com a imagem nova. Se o gateway antigo lesse `memory.provider: holographic`, não acharia o provedor e tentaria instalá-lo do catálogo.

1. Construa a imagem com `Dockerfile.memory` (`--build-arg TENANT_RUNTIME_IMAGE=<imagem catalog atual>`), a partir do commit que já roda no tenant mais estas mudanças. O build já roda `memory_smoke.py`; repita-o num container de teste sem rede.
2. Simule e depois encene: `python3 ops/memory_provider_stage.py --tenant gustavo` e, em seguida, `--stage`.
3. Aplique com `config_reload.py --apply --reload-config --staged private-updates/native-whatsapp-NONCE --target-image ... --target-image-id ... --source-release ... --commit ...`.
   - A recarga verifica os arquivos encenados e a imagem.
   - Ela troca os arquivos com o runtime parado e recria o container com a imagem nova.
   - Se algo falhar, ela desfaz tudo.
4. Teste:
   - conte um fato ao agente numa conversa;
   - abra uma conversa nova e pergunte sobre o fato;
   - confira que `memory_store.db` (ou `holographic-users/`) apareceu na home.

## Voltar atrás

Rode a mesma recarga com a imagem anterior e um encenamento com `memory.provider: ''`. O banco de fatos fica na home e não é apagado.
