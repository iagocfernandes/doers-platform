# Registro de decisões da plataforma Doers

**Prioridade vigente:** [20. Núcleo modular](20-nucleo-modular.md). O item 19
fica reservado ao PR #96. Leia os itens anteriores no contexto de suas datas.

Conclusões importantes sobre o app e sobre a estrutura padrão dos agentes Hermes.
A página oficial fica no Notion ("Steve · Assistente Executivo"); este arquivo é a
cópia versionada, escrita para ser importada lá. Cada entrada diz o que foi
decidido, por quê, onde está no código e o que foi **implementado** separado do
que foi **comprovado**.

Atualizado em 17/12/2026. O que vem a seguir está em [../PLANO.md](../PLANO.md).

## 1. Identidade do agente

- **Decisão:** um agente é o trio (organização, vínculo Supabase, perfil Hermes).
  O perfil viaja em URLs (`?profile_id=`), revisões, cache, provedor e respostas.
  Nunca se usa a raiz `default` como fallback de outro perfil.
- **Por quê:** vários perfis compartilham o mesmo vínculo; um fallback silencioso
  gravaria memória, rotina ou credencial no agente errado.
- **Onde:** `backend/broker.py` (`profile_reader`, `profile_scope`),
  `dist/live.js` (`agentResourceURL`).
- **Estado:** implementado e coberto por testes; comprovado em produção para o Steve.

## 2. Fronteira entre painel e Hermes

- **Decisão:** o painel nunca recebe a pasta do Hermes nem chaves. Fala com
  serviços privados por socket Unix: controle, Office, provedor e integrações,
  um binding por organização e agente, sem socket global como fallback.
- **Por quê:** o navegador e o container web são a superfície mais exposta.
- **Onde:** `backend/app.py`, `backend/broker.py`, `deploy/`.
- **Estado:** implementado e em produção.

## 3. Padrão de toda escrita

- **Decisão:** toda alteração exige revisão atual, chave de idempotência UUID,
  papel owner/operator, auditoria sem conteúdo privado e releitura confirmando
  que a mudança entrou. Sem suporte nativo, a ação falha fechada (501) e o
  painel esconde o botão.
- **Por quê:** evita sobrescrever edição concorrente, duplicar comando em retry
  e registrar texto sensível em log.
- **Onde:** `backend/broker.py` (`_begin`, `_finish`, `_command`),
  `backend/agent_admin.py`.
- **Estado:** implementado e testado; funções nativas da administração ainda sem
  homologação com o Hermes v0.23.1 (ver item 9).

## 4. Estrutura padrão de um agente Hermes novo

- **Home próprio** por perfil. Nada é clonado do principal: SOUL, skills,
  histórico, memória, autenticação e canais começam vazios.
- **SOUL** = bloco gerenciado (instruções + skill `i-have-adhd` completa) +
  persona editável. O painel mostra e edita só a persona, até 12.000 caracteres;
  `context_file_max_chars` comporta os dois.
- **Arquivos próprios:** `AGENTS.md` e `skills/i-have-adhd/SKILL.md`, com origem
  canônica em `backend/agent_templates/`.
- **Idioma:** `display.language=pt`, `locales/pt.yaml` e `status_phrases.yaml`
  com `mode: replace`.
- **Comunicação:** português, direto e humano; a skill vale em todos os canais.
  `normal mode` e `stop adhd mode` valem por pessoa, nunca para o perfil todo.
- **Sem integrações** no início; importações usam só handles do catálogo
  autorizado e variáveis privadas `DOERS_MCP_`.
- **Limites:** até 10 perfis visíveis e 32 registrados por espaço. Ocultar não
  pausa canais, cron nem trabalho em andamento.
- **Rotinas** criadas pelo painel entregam sempre em `local`: nada é enviado
  para fora sem pedido explícito.
- **Processos protegidos:** `hermes-agent` e `i-have-adhd` não podem ser
  desativados pelo painel.
- **Onde:** `backend/agent_behavior.py`, `backend/agent_profiles.py`,
  `docs/specs/agent-communication-baseline.md`.
- **Estado:** implementado; smokes nativos sem inferência passaram em fixture.
  Comportamento de linguagem em inferência real por canal ainda não comprovado.

## 5. Isolamento entre clientes

- **Decisão:** cada cliente roda em container próprio, com usuário sem
  privilégios, raiz somente leitura, 2 GiB / 1 CPU / 256 processos, rede e
  firewall dedicados e API Hermes só em loopback.
- **Limite declarado:** dentro de um mesmo cliente, os perfis compartilham o
  usuário do sistema. Restringir ferramentas não isola arquivos nem processos.
- **Esclarecimento (14/12/2026):** a fronteira é a organização. Cada
  organização cliente tem o próprio Hermes, e os agentes que ela cria são
  perfis dentro dele, com o limite de 10 visíveis e 32 registrados. Agentes de
  organizações diferentes nunca dividem runtime.
- **Onde:** `deploy/tenants/`.
- **Estado:** implementado para o Gustavo; ainda não parametrizado para novos
  clientes (ver item 8).

## 6. Hospedagem

- **Decisão:** Hostinger (VPS). Vercel não serve: o app depende de sockets Unix,
  runtime Hermes e bancos locais no mesmo host.
- **Estado:** em produção, um único servidor.

## 7. CI não é deploy

- **Decisão:** o workflow de CI só valida. Publicar exige pipeline próprio:
  imagem por digest, credencial restrita, versões coerentes entre painel,
  broker, ponte Office e runtimes, drenagem de trabalhos, healthcheck e rollback.
- **Estado:** pipeline de deploy ainda não existe.

## 8. Homologação e replicação para clientes

- **Conclusão (09/12/2026):** o produto está maduro, mas não replicável. Antes
  do primeiro cliente pagante faltam: provisionamento por comando parametrizado,
  pipeline de deploy com rollback, backup com restauração testada, alertas,
  homologação do Hermes real e as fases restantes da administração.
- **Sequência:** base (Hermes homologado + deploy) → replicação e administração
  em paralelo → piloto com 1–2 clientes → cobrança e painel interno.
- **Checklists:** documento "Doers — homologação e replicação para clientes"
  (Claude Docs): https://claude.ai/artifact/ES7BKRJknCUEQuKwCtbVUe

## 9. Administração dos agentes pelo painel

- **Decisão do titular:** memória, rotinas, processos, agentes, integrações e
  canais precisam estar operacionais no app antes de qualquer outra feature.
- **Fase 0 (PR #69):** memória incluir/remover, rotinas criar/excluir,
  processos ativar/desativar.
- **Fase 1:** smoke nativo `backend/native_admin_smoke.py` (antes em
  `scripts/`; foi para `backend/` em 17/12 para ir junto na release), a rodar no
  servidor com o Hermes v0.23.1. É o gate das fases seguintes.
- **Plano completo:** `docs/operacao/hermes-agent-admin.md` (26–37 dias úteis).
- **Decisão pendente:** a instrução de uma rotina é só de escrita (não aparece
  depois de salva). Editar rotina depende de o produto decidir se esse texto
  pode aparecer no painel.

## 10. Versão homologada do Hermes

- **Produção:** Hermes v0.23.1 (commit `3b421578`) no Steve; a v0.21.0 anterior
  foi preservada.
- **Regra:** imagens de cliente e brokers usam a versão homologada; atualizar o
  Hermes é uma release própria, com os smokes nativos rodados antes.

## 11. Delegação do desenvolvimento para o Codex

> Substituído pelo item 16 em 16/12/2026: o script saiu da `main` e os lotes estão em `docs/historico/tasks-codex/`.

- **Decisão (09/12/2026):** o Claude planeja e revisa; o Codex executa em
  paralelo na conta do titular, que tem limite maior. Cada tarefa é um arquivo em
  `tasks/<lote>/` com escopo de arquivos, verificações e critérios de aceite.
- **Como roda:** `scripts/codex-fanout.mjs` cria um worktree e um branch
  `codex/<id>` por tarefa e roda `codex exec --sandbox workspace-write`. Tarefas
  do mesmo lote não podem tocar os mesmos arquivos. O Codex não faz commit; o
  orquestrador commita e só envia branches cujo diff ficou dentro do escopo.
- **Gate:** uma tarefa só conta como pronta depois da revisão do Claude com a
  suíte completa; o relatório do Codex não basta. Nada vai para `main` nem para
  produção sem pedido explícito.
- **Onde:** `docs/historico/tasks-codex/README.md`, `scripts/codex-fanout.mjs`, `tests/codex-fanout.test.mjs`.
- **Requisitos do Codex CLI (validados no lote 1):** usar o binário que vem no
  app ChatGPT (`/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex`).
  O CLI avulso 0.147 não aceita o modelo da conta. Rodar com
  `--ignore-user-config`, para não carregar MCPs pessoais, e com `nohup`, porque
  um processo em segundo plano no Mac pelo Remote Control morre em 30 min.
- **Lote 1 (09/12/2026):** 3 tarefas, todas com status `ok`, enviadas e
  revisadas. A combinação dos três branches passa na suíte completa (backend 869,
  tenants 101, backup 10 e os 53 passos JS do CI). Viraram PRs em rascunho
  empilhados sobre o #69:
  - #70: protocolo de controle versionado;
  - #71: backup local verificável;
  - #72: provisionamento de tenant parametrizado, com o Gustavo idêntico byte a
    byte.
  - Pendências da revisão: `compatible: false` no health em modo local (#70);
    incluir `deploy/backup` no CI após o merge (#71); usuário Linux
    `doers-gustavo` fixo nos Dockerfiles (#72). Nada disso foi exercitado no
    servidor.
- **Lote 2 (09/12/2026):** as pendências da revisão do lote 1 foram
  corrigidas pelo Codex em 3 agentes paralelos, todos `ok`, e integradas depois
  de passar na suíte completa (backend 871, tenants 107, backup 10, 53 passos
  JS):
  - `deploy/backup` passou a rodar no CI;
  - o health devolve `compatible: null` quando não há broker;
  - o usuário Linux da imagem (`TENANT_USER`) e os scripts de manutenção
    (`config_reload`, `transport_update`, `enroll_whatsapp_access`,
    `whatsapp_smoke`, `isolation_smoke`) aceitam `--tenant`, com `gustavo` como
    padrão.
  - **Mudança operacional:** instalar os scripts de manutenção em `ops/` agora
    exige copiar também `tenant_profile.py` e `profiles/`. As cópias antigas em
    produção continuam funcionando até serem substituídas.

## 12. Pipeline de deploy e alertas

- **Decisão (09/12/2026):** o deploy deixa de ser feito por scripts root de uso
  único e passa por este fluxo:
  1. o CI no `main` aprova o commit;
  2. o workflow `release.yml` publica a imagem do painel no GHCR, identificada
     por digest, e gera o `release.json` (commit, digest, protocolo e sha256 de
     cada arquivo de `backend/`, `dist/` e `deploy/`). O GitHub não guarda
     nenhuma credencial do servidor;
  3. uma identidade restrita no servidor grava o pedido;
  4. o deployer root confere tudo de forma independente (espelho Git, arquivos,
     protocolo, digest e label da imagem), espera o Office ficar ocioso, troca
     painel e brokers juntos, faz o healthcheck (inclusive do protocolo) e faz
     rollback automático. Ele nunca toca no `steve-gateway`.
- **Alertas:** o timer `doers-monitor`, a cada 5 min, verifica painel e
  protocolo, units, containers de tenant, backups, deployer, disco e TLS. Só
  avisa quando um estado muda, com lembrete a cada 6 h. O padrão é só registrar
  no journal; o envio externo depende de um webhook configurado pelo titular.
- **Onde:** `deploy/release/`, `.github/workflows/release.yml`,
  `deploy/deployer/` e `deploy/monitor/`. O contrato entre eles está em
  `docs/historico/tasks-codex/batch-03/_contract.md`.
- **Estado:** implementado pelo Codex (lote 3), revisado e integrado.
  - **Comprovado:** a suíte completa passou (release 16, workflow 7, deployer
    20, monitor 17, além das anteriores). Um `release.json` real do commit
    integrado é aceito pelo validador do deployer, e o build dos bundles não
    altera `dist/`.
  - **Não comprovado:** o workflow nunca rodou no GitHub (as versões
    principais de `docker/login-action` e `upload-artifact` não foram
    verificadas). Nada foi instalado no servidor.
- **Falta para o primeiro deploy real** (administrador):
  - espelho Git com uma chave de deploy só de leitura;
  - `docker login ghcr.io` com um token só de leitura de pacotes;
  - migração única de `/srv/doers/platform/app` para link simbólico;
  - grupo `doers-deploy`;
  - instalação das units do deployer e do monitor;
  - escolha do canal de alerta.
- **Riscos aceitos:**
  - entre a troca do link `app` e o fim dos reinícios, um subprocesso que um
    broker antigo iniciar já usa o código novo; essa janela dura poucos
    segundos;
  - se o rollback encontrar trabalho novo em andamento, o deployer não o
    interrompe e para em `failed_needs_operator`;
  - o monitor precisa ler o socket do Docker para checar os containers, o que
    na prática equivale a acesso root. O README registra esse risco.
- **Canal de alerta (decisão do titular, 09/12/2026):** os alertas de operação
  vão para o grupo de WhatsApp da Doers, enviados pelo Steve principal da
  organização Doers. Nenhum agente de cliente recebe ou conhece esse destino:
  - o JID do grupo fica só na configuração privada do monitor;
  - o texto vem de modelos fixos, sem LLM no caminho do alerta.
  - **Antes de implementar, confirmar no servidor:** qual bridge de WhatsApp o
    `steve-gateway` usa (a do Hermes original ou o overlay Doers com tickets),
    se o Steve está no grupo e se a política de acesso dele permite enviar para
    lá.
  - **Complemento obrigatório:** um verificador de uptime externo, porque o
    alerta pelo Steve não sai quando o próprio servidor está fora do ar.

## 13. WhatsApp volta para a conexão nativa do Hermes

- **Decisão do titular (09/12/2026):** abandonar o overlay Doers de acesso
  por ticket (`DOERS_WHATSAPP_ACCESS_MANAGED=1`, `whatsapp_access_overlay.py`,
  `whatsapp_access_broker.py`). Ele gerou vários problemas, inclusive no
  Gustavo. Todos os agentes passam a usar a conexão original do Hermes, e o
  controle de acesso é construído sobre os controles nativos dela.
- **Estado em 17/12/2026:** o Steve do Gustavo já está no modo nativo
  (conferido no servidor: `DOERS_WHATSAPP_ACCESS_MANAGED=0` e
  `DOERS_WHATSAPP_NATIVE_PRIVATE=0` em `config/runtime.env` e `home/.env`).
  `deploy/tenants/bootstrap.py` ainda liga o overlay em tenants novos. Trocar
  esse padrão exige desenhar a conexão inicial, porque o modo nativo pede
  allowlists com números que um tenant novo não tem. Fica pendente antes do
  próximo cliente (ver `docs/PLANO.md`).
- **O que o nativo oferece:**
  - quem pode falar: `allow_from`, `WHATSAPP_ALLOW_ALL_USERS` e
    `WHATSAPP_ALLOWED_USERS`;
  - quais grupos: `group_allow_from`, além de `require_mention` e
    `mention_patterns`;
  - o modo: `bot` ou `self-chat`.
- **O que o nativo não oferece:** permissões diferentes por pessoa. Quem é
  autorizado fala com o mesmo agente, com as mesmas ferramentas e a mesma
  memória.
  - Níveis de permissão exigem perfis separados por público (por exemplo,
    interno e atendimento) ou ferramentas restritas por canal.
  - A confirmar no Hermes v0.23.1: `platform_toolsets` por canal e
    pareamento de DMs.
- **Atenção:** sem o overlay, o `POST /send` local da bridge nativa não exige
  ticket.
  - Nos tenants, a rede do container isola essa porta.
  - No host do Steve, qualquer processo local poderia enviar mensagens. É
    preciso restringir a porta 3000 por UID (nftables) antes de usá-la para
    alertas.
- **Alertas:** enviados ao grupo "Doers" pelo Steve Hermes, pela bridge
  nativa, com texto fixo.

### 13.1 Levantamento e tentativa no Gustavo · 09/12/2026

Sessão local no Mac do titular, com acesso `doers-ops` ao VPS (chave
`~/.ssh/doers_ops`, atalho `doers-vps`, sudo completo, revogável com
`rm /etc/sudoers.d/doers-ops && userdel -r doers-ops`).

**Comprovado (somente leitura):**
- **Hermes:** v0.23.1, commit `3b421578`, `dirty: false`, pelo
  `install-stamp.json`. A mesma versão roda no Steve e no Gustavo.
- **Steve:**
  - usa a bridge **original** do Hermes, sem overlay, em modo `bot`, em
    `127.0.0.1:3000`;
  - `POST /send` e `GET /messages` não exigem token (só conferem o Host), e
    o `GET /messages` esvazia a fila de entrada;
  - a política dele é aberta: `WHATSAPP_ALLOWED_USERS=*`, allow-all `true`,
    grupos `open`, menção obrigatória;
  - `platform_toolsets.whatsapp` = `hermes-whatsapp`, `fazenda-lagoa`.
- **Grupo "Doers":** JID `120363411266301150@g.us`, 5 participantes. O
  Steve é membro e o grupo é o canal principal dele
  (`WHATSAPP_HOME_CHANNEL`). O Steve não está no "Doers & Gustavo"
  (`120363413005192621@g.us`).
- **Opções nativas de acesso:**
  - `dm_policy`/`group_policy` (`open|allowlist|disabled|pairing`);
  - `allow_from`/`group_allow_from`, sendo que este último aceita JIDs de
    grupo;
  - `WHATSAPP_ALLOWED_USERS`/`WHATSAPP_ALLOW_ALL_USERS`;
  - `require_mention`/`mention_patterns`;
  - `platform_toolsets` por plataforma;
  - pareamento de DMs (`dm_policy: pairing`, `hermes pairing approve`).
- **Limitação nativa:**
  - não há lista de grupos por variável de ambiente;
  - a ponte YAML→env copia `allow_from` para `WHATSAPP_ALLOWED_USERS`. Com
    allow-all falso, o gateway passa a exigir a lista de DM também dos
    remetentes em grupo;
  - "DM fechada + qualquer participante do grupo com menção" exige manter
    `WHATSAPP_ALLOW_ALL_USERS=true`. Quem filtra é `dm_policy: allowlist`,
    na bridge e no adapter.
- **Gustavo no overlay** (política na revisão 7):
  - 3 pessoas: Iago e Gustavo como admin, Diego como operator sem envio;
  - 2 grupos: "Doers" (público, sem envio) e "Doers & Gustavo" (público,
    com envio);
  - `public_chat` ligado e nenhuma rotina de DM.

**Tentativa de migração (revertida):**
- **Decisão do titular:** grupos abertos a qualquer participante com
  menção, DM só para Gustavo, Iago e Diego.
- **12:47 UTC:** a configuração nativa foi gravada nos arquivos vivos, com
  backup em `private-updates/native-whatsapp-20261209T124742Z`.
  - O gateway relê o `.env` ao vivo. A parte Python saiu do modo gerenciado
    e a bridge continuou nele.
  - Daí em diante, o container ficou `unhealthy`
    (`access_boundary_not_ready`).
- **13:15 UTC:** `config_reload.py --allow-scheduled-cron-window` parou e
  recriou o container.
  - O pré-check do systemd (`40-native-whatsapp.conf` →
    `verify_native_whatsapp.py` do release `e738a9b`) exige
    `DOERS_WHATSAPP_ACCESS_MANAGED=1` e recusou a subida.
  - O Gustavo ficou fora do ar.
- **13:35 UTC:** os três arquivos foram restaurados do backup. O Gustavo
  voltou `healthy`, com o WhatsApp conectado e a política do overlay igual à
  de antes.
  - Indisponibilidade total: cerca de 20 minutos.
  - Saúde degradada: de 12:49 a 13:15.
- **Atualização automática (fora desta sessão):** às 06:14 UTC, o
  `unattended-upgrades` atualizou a `libc6`, e o `needrestart` reiniciou
  cerca de 30 serviços, incluindo o `steve-gateway` e o `doers-gustavo`.
  - Os dois voltaram conectados.
  - Isso se repete a cada atualização.

**Pendente:**
- **Migração do Gustavo:** delegada ao Codex em
  `docs/historico/tasks-codex/batch-04/tenant-native-whatsapp.md`. A tarefa cobre:
  - encenar os arquivos sem tocar nos vivos;
  - verificador com modo nativo;
  - troca dos arquivos só dentro da janela parada, com rollback;
  - retrato de política lido dos arquivos.

  A aplicação no servidor continua sendo passo do operador, com aprovação.
- **O que muda no Steve do Gustavo com a conexão original:**
  - o titular decidiu voltar à conexão original do Hermes, sem repor as
    funções do overlay;
  - passam a ser itens de teste depois da troca:
    - ClickUp na DM;
    - rotinas "Começar o dia" e "Resumo do dia — Gustavo";
    - Diego com o mesmo acesso que Iago e Gustavo;
    - no grupo "Doers", o Steve do Gustavo passa a responder à @menção (hoje
      só reage).
- **Gatilho nos grupos (decisão do titular, 09/12):**
  - mantido como hoje: @menção ou resposta a uma mensagem do agente;
  - nenhum padrão de nome é criado, e os existentes são preservados;
  - "Steve" por nome ficou de fora, porque acionaria o Steve do Gustavo
    também quando falassem com o Steve da Doers no grupo "Doers";
  - o grupo "Doers" continua na lista.
- **Porta 3000 do Steve:** restringir por UID antes de usá-la para alertas.
- **Reinício automático:** decidir se o `needrestart` passa a só listar
  (`$nrconf{restart} = 'l'`).
- **Resíduos no servidor:** `~doers-ops/ops/` guarda o script de
  levantamento e o rascunho `gustavo_native_whatsapp.py`, que também está em
  `deploy/ops/` neste branch, marcado como "não usar como está".

### 13.2 Regra final do Steve do Gustavo · 11/12/2026

Decisão do titular, que substitui a regra de grupos de 09/12:
- **Conexão:** o Steve do Gustavo volta à conexão original do Hermes, sem o
  overlay de tickets.
- **Quem fala com ele:** Gustavo (o cliente, dono do agente), Iago e Diego,
  todos com acesso total, igual na DM e no grupo.
- **Grupos:**
  - o titular tira o Steve do Gustavo do grupo "Doers", e o "Doers" fica
    como canal do Steve principal e dos alertas;
  - fica só o grupo "Doers & Gustavo", aberto apenas a essas três pessoas
    (`--groups list`, allow-all falso);
  - o gatilho continua sendo a @menção ou a resposta a uma mensagem do
    agente.
- **Rotinas:** podem ser criadas e entregues na DM do Gustavo e também na
  DM do Iago, para testes. A restrição "rotinas só na DM do Gustavo" fica
  para depois.
- **Funções do overlay que deixam de existir:** permissões por pessoa,
  `can_send` por grupo e `public_chat`, sem substituto por enquanto. O
  ClickUp passa a vir do MCP do Composio.

**Revisão desta sessão (11/12):**
- O branch `codex/tenant-native-whatsapp` foi integrado.
- Um teste falhava de forma intermitente: a conexão SQLite do próprio teste
  ficava aberta, e o aviso do Python se misturava à saída. O teste foi
  corrigido, e o código que vai para o servidor não mudou.
- O roteiro `NATIVE-WHATSAPP-MIGRATION.md` foi ajustado à regra acima.
- **Comprovado aqui:** todas as suítes Python e as checagens JS e DOM do CI.
- **Ainda não comprovado:** nada foi executado no servidor. A janela de
  migração precisa de aprovação do titular.

## 14. Foco e organização do repositório · 14/12/2026

Revisão do planejamento feita com a skill grill-me, com as decisões do titular.

- **Núcleo do produto:** o agente funcionando nos canais do cliente (WhatsApp
  nativo e integrações) e o painel de controle desse agente (rotinas, memória,
  processos, integrações e canais).
- **Congelados:** Escritório 3D, guarda-roupa dos avatares, app para Mac e os
  módulos próprios no estilo Notion e Slack. O código fica, sem novas
  funcionalidades.
- **Tronco único:** a `main`. Todo PR vai para a `main`; nenhum PR é mesclado
  em outro branch. O PR #69 foi dividido em três PRs empilhados:
  1. `claude/bloco-1-admin-agentes`: administração de memória, rotinas e
     processos, mais o orquestrador do Codex (`tasks/`);
  2. `claude/bloco-2-infra-release`: lotes 1 a 3 do Codex (protocolo, backup,
     tenants, release, deployer e monitor);
  3. `claude/bloco-3-whatsapp-nativo`: WhatsApp nativo, migração do Gustavo,
     ClickUp e rascunho das rotinas do Steve do Gustavo.

  A ordem segue o histórico: a infraestrutura depende do commit de
  administração, por isso ela não veio primeiro.
- **Pipeline antes de funcionalidades:** release, deployer e monitor entram na
  `main` e são instalados antes do próximo bloco de produto.
- **Delegação ao Codex:** só pelo fluxo de `tasks/`. A delegação longa de
  `codex-modulos` foi encerrada (ver `docs/decisoes/prs-arquivados.md`).
- **PRs fechados:** #60, #61, #63, #64, #65 e #66, com o que cada um fazia em
  `docs/decisoes/prs-arquivados.md`. O #67 (conexões do Composio por texto e voz no
  WhatsApp) é núcleo e será rebaseado na `main` depois do bloco 3.
- **Fluxo de trabalho do time:** `CONTRIBUTING.md`. A `CONTINUE-WITH-STEVE.md`
  virou `ARQUITETURA.md`: o Steve não desenvolve a plataforma, e o
  desenvolvimento acontece em checkouts locais.

## 15. O agente principal como assistente do painel · 14/12/2026

- **Decisão:** cada organização tem um **agente principal**, escolhido pelo
  owner no onboarding e alterável depois (na Doers, o Steve; no Gustavo, o
  Steve do Gustavo). Ele fica sempre disponível no painel como assistente, para
  ajudar a pensar e executar: explicar a memória, criar rotinas em um canal,
  criar agentes com a SOUL deles e sugerir skills.
- **Mesmo perfil:** o assistente é o próprio perfil Hermes do agente
  principal, com a mesma SOUL e a mesma memória do WhatsApp. As conversas do
  painel ficam separadas das conversas dos canais.
- **Escritas:** sempre como proposta com **Aplicar**, executadas com as
  permissões de quem aplica. Um viewer vê a proposta, mas não aplica.
- **Já existe:** o assistente lateral (`dist/panel-assistant.js`) com propostas
  de criar e editar agente, editar rotina, editar memória, preparar integração,
  navegar e alterar tarefas (`backend/office_actions.py`).
- **Próximo bloco de produto, nesta ordem:**
  1. campo "agente principal" na organização, usado pelo assistente;
  2. criar rotinas com destino em um canal (WhatsApp, Slack ou um grupo
     específico), com confirmação do destino. Hoje as rotinas criadas pelo
     painel só entregam em `local` (item 4);
  3. ativar e desativar skills existentes pelo assistente.
- **Depois:** o agente escrever skills novas. Isso exige revisão do conteúdo e
  um caminho nativo de instalação, que ainda não existe.

## 16. Organização auditável do repositório · 16/12/2026

- **Critério:** alguém que conhece programação mas não o projeto abre o GitHub
  e entende em 15 minutos o que está ativo, o que está congelado e onde está
  cada decisão. Ponto de entrada: o mapa do README e `docs/README.md`.
- **Documentação:** `notes/` e `tasks/` viraram `docs/`, com quatro pastas:
  `decisoes/` (está valendo), `operacao/` (como operar), `specs/` (como a
  feature funciona) e `historico/` (só registro). Os dois planos que ficavam
  fora do repo entraram em `docs/historico/planos-2026-12/`.
- **Regras:** `AGENTS.md` é a fonte única de regras para agentes; o
  `CLAUDE.md` só aponta para ele. Todo trabalho de agente entra por PR, com o
  brief na descrição. O `scripts/codex-fanout.mjs` saiu da `main`.
- **Código congelado:** `desktop/` saiu da `main` (tag `congelado-2026-12`).
  O 3D e os avatares ficam, marcados no mapa, porque o painel ativo os importa;
  separá-los é trabalho de produto. O nome "office" não muda agora (glossário
  em `ARQUITETURA.md`).
- **Bundles:** `dist/vendor/` continua commitado porque o deploy publica `dist/`
  como está. O CI falha se os bundles divergirem das fontes.
- **Serviços na VPS:** `doers-office.service` e `doers-provider-office.service`
  estavam ativos em 16/12/2026 e continuam no repositório.
- **Máquina local:** um único checkout (`doers-platform`, na `main`). Worktrees
  só durante uma tarefa. O que estava solto foi para
  `~/Projects/_arquivo/doers-app-2026-12/`.
- **Fora deste escopo:** renomear "office" e refatorar 3D e avatares.
- **Lint (PR próprio, 16/12):** ruff só com regras de erro (`E9`, `F63`, `F7`,
  `F82`), sem formatação, configurado em `ruff.toml` e rodando no CI.
  `deploy/tenants/fixtures/` fica fora porque são trechos copiados do Hermes.
  Imports e variáveis sem uso (42 em 16/12) não bloqueiam; ampliar as regras
  exige outro PR.
- **PRs:** #80 a #83. Fechados sem merge: #55 a #59.

## 17. A Doers como primeiro cliente · 17/12/2026

- **Decisão do titular:** o app ainda não está pronto nem para a própria Doers.
  O ciclo atual deixa o app redondo para o time operar os próprios agentes por
  ele. O segundo cliente e o item 15 esperam.
- **Pronto quando:** uma semana em que o titular opera o Steve só pelo app,
  sem terminal, SSH ou edição manual, fechando sem issue `uso-interno` de
  prioridade alta.
- **Ordem:** núcleo comprovado no servidor antes do uso (inventário, backup,
  deployer e monitor, segurança, fase 1 da administração, Steve em container),
  como manda o item 14. Os marcos e o estado de cada um ficam em
  `docs/PLANO.md`, que passa a ser a fonte única do que vem a seguir.
- **Steve da Doers em container:** sem isso, o uso interno não testa o caminho
  dos clientes.
- **Backup:** cópia local para restaurar rápido e cópia externa criptografada,
  porque tudo roda numa VPS só. O Supabase tem backup próprio.
- **Autorização:** mudanças no servidor com OK do titular a cada janela;
  leitura sem OK. PRs revisados pelo titular ou mesclados com autorização dele
  quando o CI passar.
- **Issues:** só para falhas de uso (`uso-interno`) e bugs reportados. O
  registro do trabalho é o PR com o pedido na descrição (item 16).
- **PR #79:** fechado sem merge. As partes vivas voltam em PRs pequenos quando
  um marco precisar delas.
- **CI:** os testes DOM do assistente e os testes SQL de `supabase/tests/`
  passaram a rodar no CI. Os testes `*.browser.mjs` seguem manuais.

## 18. Teste controlado com quatro organizações · 17/12/2026

- **Decisão do titular:** o teste controlado do app é feito por Doers,
  Gustavo, Fazenda do João e Todo Dia Energia. A Econtabi fica de fora. Amplia
  o item 17, que previa só a Doers.
- **Ordem:** a Doers primeiro. As outras três entram juntas quando a Doers
  fechar a semana dela, cada uma com o mesmo critério de pronto.
- **Produção = `main`:** a produção hoje roda branches de novembro (inventário
  de 17/12). O que está no ar e falta na `main` volta para ela em PRs
  pequenos antes do deployer. Até lá, nenhuma publicação nova.
- **TDE:** testa com um agente novo, num container na nossa VPS. O Tobi de
  produção continua na DigitalOcean da TDE e não é tocado. Migrar o Tobi
  decide-se depois do teste. Isso traz para dentro do ciclo o novo bootstrap
  do WhatsApp nativo (item 13).
- **Mesmo formato:** os quatro agentes em container, com isolamento próprio.
- **Fazenda do João:** o código entra na `main`, os dados entram no backup e o
  `doers-provider-joao` é corrigido numa janela aprovada.
- **Econtabi:** serviços intocados (`doers-econtabi-*`, `marina-clickup-pilot`,
  Hermes da Hostinger), fora do deployer e do backup.
- **`assistant-pilot`:** desligado numa janela aprovada, depois do backup, com
  os dados guardados.
- **Limpeza:** releases antigas, rollbacks e containers parados só depois do
  backup testado.
- **Como a produção volta para a `main` (17/12, F1–F5, G1–G2):**
  - um único PR de merge da linha `release/rotina-fazenda`, com a revisão
    concentrada nos conflitos;
  - as partes congeladas que estão no ar (computador do escritório,
    guarda-roupa, importação de workspace) entram e continuam congeladas;
  - o runtime do Gustavo entra num PR separado, só com o que vale no WhatsApp
    nativo; o código que roda fora do Git entra num PR próprio, sem dados;
  - Gmail e leituras conectadas: fica a implementação de produção;
  - regra para funções duplicadas: o que o usuário vê continua funcionando;
    por baixo fica a implementação mais completa. Na criação de rotinas, fica a
    administração da `main` (#75) e sai a criação de validação da produção.


## 19. Steve da Doers em container · 17/12/2026

O titular aceitou as recomendações D1–D5 de
`docs/operacao/janelas/marco-8b-steve-container.md`:

- **D1:** tenant `doers`, usuário `doers-doers`, uid 22003, GID 987, sub-rede
  `172.31.242.0/24`. O agente continua "Steve" e a organização continua Doers.
- **D2:** a sessão atual do WhatsApp vai junto, no modo nativo, sem novo QR.
- **D3:** troca com o Office drenado. O histórico do Office e a auditoria de
  controle vão para o tenant.
- **D4:** as integrações de leitura no privado do titular (relay do Chief) vão
  junto. O relay passa a aceitar só o gateway iniciado pelo supervisor do
  container, e nunca há dois gateways do Steve ao mesmo tempo.
- **D5:** depois das janelas 4, 5 e 8a e antes da semana de uso (marco 9).
- Os serviços do Steve no host ficam desabilitados, não apagados, até a
  semana de uso terminar.
