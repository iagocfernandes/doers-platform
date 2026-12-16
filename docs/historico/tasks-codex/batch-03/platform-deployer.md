---
id: platform-deployer
title: Deployer do servidor com verificação, drenagem, healthcheck e rollback
scope:
  - deploy/deployer/
checks:
  - python3 -m unittest discover -s deploy/deployer -p 'test_*.py' -v
---
## Contexto

Leia antes `docs/historico/tasks-codex/batch-03/_contract.md`. Ele define `release.json`, a
configuração do host e o `status.json` que esta tarefa produz.

**Como é hoje:**
- Cada publicação é um script root de uso único com a release fixa no código
  (`deploy/restricted-panel/install-panel-publisher.py` e
  `publish-office-auto-only.py`). Reaproveite as técnicas dele: lock, pedidos
  num diretório, status atômico e worker root disparado por systemd path.
- O painel roda em container (`deploy/compose.platform.yml`).
- Os brokers rodam como units systemd que executam código de
  `/srv/doers/platform/app` (por exemplo `deploy/doers-control.service`).
- **Risco:** atualizar só a imagem deixa painel e brokers em versões
  diferentes. O protocolo de controle versionado
  (`backend/service_protocol.py`, `/api/health` → `control_protocol`) detecta
  isso.

**Regras do AGENTS.md:**
- deploy com identidade restrita;
- versões coerentes entre os serviços;
- sem interromper runs em andamento.

`deploy/tenants/update-runtime.py`, em `preflight()`, mostra como conferir
trabalho pendente no SQLite em modo somente leitura.

## O que fazer

1. `deploy/deployer/deployer.py`: worker root, com tudo o que toca o host
   passando por um `Runner` injetável (comandos, HTTP e relógio).
   - **Configuração:** carrega `/etc/doers/deployer.json` (ou `--config`) e
     recusa o arquivo se ele não for root:root 0600 ou tiver chaves
     desconhecidas.
   - **Pedidos:**
     - processa um pedido por vez, com `flock` no diretório de estado;
     - o pedido é `requests/<commit>.json`, com no máximo 8 MiB e sem link
       simbólico, e o nome do arquivo precisa ser o commit;
     - valida o release com as mesmas regras do contrato. Implemente um
       validador local: não importe `deploy/release/`, que está sendo escrito
       em paralelo.
   - **Verificação** (qualquer falha → `rejected`, nada muda):
     1. `git -C <mirror> fetch` do branch configurado, usando a chave privada
        configurada no próprio espelho;
     2. o commit precisa ser ancestral de `origin/<branch>`;
     3. `git archive` do commit (somente `backend dist deploy`) é extraído em
        `releases/<commit>.staging/` e conferido arquivo a arquivo contra
        `files`;
     4. `control_protocol` do release precisa bater com o
        `backend/service_protocol.py` extraído, lido com `ast`;
     5. `panel_image` precisa estar em `image_repository`;
     6. `docker pull <ref@sha256>` e `docker image inspect`: o label
        `org.opencontainers.image.revision` precisa ser o commit.
   - **Drenagem:** se o SQLite do Office (`office_db`, modo `ro`) tiver
     `office_runs` ou `office_work_executions` em estado não terminal, o
     pedido fica pendente, com `state: idle` e `reason: busy_retry`, e nada
     muda. O deployer nunca interrompe trabalho.
   - **Troca** (`running`):
     - renomeia a staging para `releases/<commit>/`;
     - troca o link simbólico `app` (`platform_root/app`) de forma atômica
       (`symlink` temporário + `rename`);
     - regrava a linha `image:` do serviço do compose com o `ref@sha256` e
       guarda a versão anterior;
     - reinicia as `services` na ordem configurada e depois o painel com
       `docker compose up -d --no-deps <compose_service>`;
     - **nunca** toca nas `protected_services`. Antes e depois, confere que
       continuam `active` com o mesmo `MainPID`; se mudarem, é falha.
   - **Healthcheck:**
     - as `services` precisam estar `active`;
     - `GET health_url` precisa responder 200, com
       `control_protocol.compatible == true` e
       `control_protocol.expected == release.control_protocol`;
     - tenta por até 90 s.
   - **Rollback:** em qualquer falha depois da troca, volta o link `app` e a
     linha `image:` anteriores, reinicia de novo e roda o healthcheck.
     - deu certo → `rolled_back`, com o `reason` da falha original;
     - falhou → `failed_needs_operator`, e novos pedidos ficam bloqueados até
       existir o arquivo `deployer/ack-<commit>`, criado pelo operador.
   - **Primeira execução:** se `app` for um diretório comum e não um link,
     recusa com `app_not_symlink` e explica no README a migração única que o
     administrador faz.
   - **Retenção:** mantém `keep_releases` versões e nunca apaga a atual nem a
     anterior.
   - **Idempotência:** reenviar o commit já publicado só confirma a saúde e
     não reinicia nada.
2. Unit files de exemplo:
   - `deploy/deployer/doers-deployer.path`, observando `requests/`;
   - `deploy/deployer/doers-deployer.service`, root, oneshot e com
     hardening compatível com Docker e systemctl.
   - `deploy/deployer/README.md` com:
     - a instalação feita pelo administrador: grupo `doers-deploy`,
       diretórios e modos, espelho Git com chave de deploy somente leitura e
       `docker login ghcr.io` com token somente leitura de pacotes;
     - a migração do `app`;
     - como a identidade restrita envia um pedido;
     - os estados possíveis e o que o operador faz em cada um.
3. Testes em `deploy/deployer/test_deployer.py`, com runner falso e
   filesystem temporário:
   - publicação feliz;
   - pedido com commit fora do branch;
   - arquivo divergente;
   - protocolo divergente;
   - imagem de outro repositório, sem digest ou com label errado;
   - Office ocupado (nada muda);
   - health falhando, levando a rollback bem-sucedido;
   - rollback falhando, levando a `failed_needs_operator` e bloqueio até o
     ack;
   - serviço protegido reiniciado (falha);
   - reenvio idempotente;
   - configuração com permissão errada;
   - pedido com link simbólico;
   - retenção.

## Critérios de aceite

- Nenhum teste executa `docker`, `systemctl`, `git` de rede ou HTTP real.
- O status nunca contém conteúdo de cliente nem segredos.
- O deployer nunca reinicia `protected_services`.

## Fora do escopo

- `deploy/release/`, `.github/`, `deploy/monitor/` e
  `deploy/restricted-panel/`. Não apague o publicador antigo.
- Executar qualquer coisa no servidor.
- Atualizar runtimes de tenant (isso continua em `deploy/tenants/update-runtime.py`).
