---
id: tenant-native-clickup
title: ClickUp ligado direto no Hermes do tenant, via MCP do Composio, dentro da migração nativa
scope:
  - deploy/tenants/composio_mcp_session.py
  - deploy/tenants/test_composio_mcp_session.py
  - deploy/tenants/native_whatsapp_migrate.py
  - deploy/tenants/test_native_whatsapp_migrate.py
  - deploy/tenants/verify_native_whatsapp.py
  - deploy/tenants/test_verify_native_whatsapp.py
  - deploy/tenants/NATIVE-WHATSAPP-MIGRATION.md
checks:
  - cd deploy/tenants && python3 -m unittest test_composio_mcp_session test_native_whatsapp_migrate test_verify_native_whatsapp test_config_reload test_transport_update -v
---
## Contexto

Leia antes:
- `docs/historico/tasks-codex/batch-04/tenant-native-whatsapp.md`;
- `docs/historico/tasks-codex/batch-04/tenant-native-whatsapp-precheck.md`;
- o item 13.1 de `docs/decisoes/decisoes-plataforma.md`.

O titular decidiu tirar o Steve do Gustavo do overlay Doers e voltar à
conexão original do Hermes v0.23.1.

**Problema encontrado em 09/12, lendo o servidor:**
- Hoje o Steve do Gustavo só acessa o ClickUp pelas ferramentas do overlay
  (`doers_native_whatsapp_clickup_*`). Elas são servidas por
  `backend/whatsapp_native_private.py` e `backend/whatsapp_clickup_routing.py`
  e entram no Hermes da imagem por patches.
- O `config.yaml` do tenant não tem `mcp_servers`, e `platform_toolsets` só
  tem `api_server`.
- Sem o overlay, o agente perde a agenda e as tarefas. A rotina
  "Começar o dia" também quebra, porque chama essas ferramentas pelo nome.
- A própria camada Doers já limitava o agente. Em 09/12,
  `whatsapp_clickup_routing.browser_block()` recusou o navegador duas vezes,
  e o resumo saiu com "O calendário completo não abriu".

**O que já existe e deve ser reaproveitado:**
- A chave do projeto Composio do tenant está em `config/runtime.env`, como
  `DOERS_COMPOSIO_API_KEY`. Ela fica no ambiente do container e nunca entra
  no `.env` do home nem no YAML.
- `state/integration.composio.sqlite` guarda as conexões e as auth configs
  por escopo. Veja `backend/tenant_integrations.py`:
  - `user_id = 'doers_' + scope_key`;
  - tabelas `composio_connections` e `composio_auth_configs`.
- O tenant tem conta conectada em `clickup`, `gmail`, `googledrive` e
  `googlesheets`.

**Hermes v0.23.1 (documentação lida no servidor):**
- `mcp_servers.<nome>` aceita `url`, `headers`, `enabled`, `timeout` e
  `tools.include`/`tools.exclude`, que aceitam glob.
- `${VAR}` em `url` e `headers` é resolvido do ambiente do processo na
  conexão. Placeholder sem valor faz o servidor ser recusado antes de
  conectar.
- As ferramentas de um servidor viram o toolset `mcp-<nome>`.
- `platform_toolsets.<plataforma>` lista os toolsets de cada canal. O Steve
  da Doers usa `hermes-whatsapp` como base do WhatsApp.

**Composio (documentação oficial lida em 09/12):**
- A API de "MCP servers" está depreciada e foi substituída por sessões.
- Criar sessão:
  `POST https://backend.composio.dev/api/v3.1/tool_router/session`, com
  header `x-api-key` e corpo
  `{"user_id": ..., "toolkits": {"enable": ["clickup"]}, "auth_configs": {"clickup": "ac_..."}, "tools": {"clickup": {"enable": [...]}}}`.
- Para ter uma lista fixa de ferramentas:
  `"manage_connections": {"enable": false}`, `"workbench": {"enable": false}`,
  `"search": {"enable": false}`, `"preload": {"tools": "all"}`.
- A resposta traz `mcp.url` e `mcp.headers`. A documentação manda não
  montar a URL à mão. A sessão pode ser relida com
  `GET .../tool_router/session/{id}`.
- O header do cliente MCP é `x-api-key` com a chave do projeto. A URL não
  carrega a chave.
- **Não confirmado:** o formato exato de `mcp.url`, a validade da sessão e
  se ela expira. Trate a resposta como dado não confiável e valide tudo.

## O que fazer

1. **`deploy/tenants/composio_mcp_session.py`**, `--tenant <slug>`.
   - **Sem `--apply`:** lê o SQLite em `mode=ro` e confirma que há uma
     conexão e uma auth config de `clickup` para o único escopo do tenant.
     Imprime só estados e contagens, sem rede e sem gravar nada.
   - **Com `--apply`** (exige root):
     - cria a sessão com `toolkits.enable = ["clickup"]`, a auth config do
       ClickUp e o modo de lista fixa;
     - lê a chave de `DOERS_COMPOSIO_API_KEY` em `config/runtime.env`, com o
       mesmo leitor seguro do verificador. Nunca a imprime nem a grava em
       outro lugar;
     - aceita da resposta apenas `id` e `mcp.url`;
     - exige que `mcp.url` seja `https`, com host `backend.composio.dev` ou
       um subdomínio de `composio.dev`, sem credenciais nem fragmento, com
       até 2 KiB;
     - exige que `mcp.headers` contenha somente `x-api-key`, com valor igual
       à chave enviada; qualquer outro header ou valor causa recusa;
     - grava `{"session_id", "mcp_url", "created_at"}` em
       `private-updates/composio-mcp-<nonce>/session.json`, root 600 em
       diretório 700, de forma atômica.
   - Rede e relógio passam por um transporte injetável (httpx, como em
     `provision_composio.py`): origem fixa, sem proxy do ambiente, sem
     redirect, resposta de até 1 MiB e timeouts curtos.
   - Nenhuma saída mostra URL, chave, user_id ou IDs de conta.
   - Não repita o POST automaticamente. Resposta perdida vira
     `unknown_session_outcome`.
2. **`native_whatsapp_migrate.py`** ganha `--composio-session private-updates/composio-mcp-<nonce>`, opcional.
   - Com a opção, o `config.yaml` encenado recebe:
     - `mcp_servers.composio`, com `url` lida do `session.json`,
       `headers: {x-api-key: "${DOERS_COMPOSIO_API_KEY}"}` (o placeholder,
       nunca o valor), `enabled: true`, `timeout` razoável e
       `tools.include: ["*CLICKUP_*"]`;
     - `platform_toolsets.whatsapp`, com a base do WhatsApp nativo mais
       `mcp-composio`. A base é a que o Hermes usaria sem a chave; se não
       der para determiná-la com segurança, use `hermes-whatsapp`, como no
       Steve da Doers, e explique no plano. Preserve as outras plataformas.
   - O plano mostra só o nome do servidor, o host da URL, o nome do header,
     o filtro de ferramentas e os toolsets.
   - Sem a opção, nada disso muda, e o plano avisa que o agente fica sem
     ClickUp.
   - O manifesto do encenamento passa a registrar o hash do `session.json`
     usado.
3. **`verify_native_whatsapp.py`**, no modo nativo:
   - Se existir `mcp_servers.composio`, exija:
     - URL `https` em `composio.dev`;
     - headers apenas `x-api-key` com o placeholder exato
       `${DOERS_COMPOSIO_API_KEY}`;
     - `tools.include` não vazio;
     - `mcp-composio` em `platform_toolsets.whatsapp`.
   - Recuse qualquer valor literal que pareça chave e servidores MCP
     `stdio` que não existiam antes no arquivo original.
   - Exija `DOERS_COMPOSIO_API_KEY` presente em `runtime.env`, sem ler nem
     mostrar o valor.
4. **`NATIVE-WHATSAPP-MIGRATION.md`**: inclua, antes do passo de encenar, o
   passo do `composio_mcp_session.py` (observar e depois `--apply`). Depois
   da recarga, inclua os testes manuais:
   - pedir na DM a agenda de hoje e as tarefas vencidas;
   - criar uma tarefa de teste e apagá-la;
   - confirmar que o navegador abre o ClickUp quando o agente decidir
     usá-lo.

## Critérios de aceite

- Os testes, com transporte falso e filesystem temporário, provam:
  - a observação não usa rede e não grava nada;
  - `--apply` grava só o `session.json` privado;
  - a recusa acontece para URL fora de `composio.dev`, URL `http`, header
    extra, header com valor diferente ou resposta grande demais;
  - nenhuma saída contém a chave, a URL, o user_id ou os IDs de conta;
  - resposta perdida não gera um segundo POST.
- `native_whatsapp_migrate --composio-session` gera o `mcp_servers.composio`
  com o placeholder e o `platform_toolsets.whatsapp` corretos, preservando
  as demais chaves. O verificador aceita esse YAML.
- O verificador recusa:
  - chave literal no header;
  - host fora de `composio.dev`;
  - `mcp-composio` ausente do canal;
  - `stdio` novo.
- Todos os testes anteriores continuam passando.

## Fora do escopo

- Executar qualquer coisa no servidor ou contra o Composio real.
- Reescrever as rotinas de cron. O operador faz isso depois da recarga, com
  `hermes cron`.
- Gmail, Drive e Sheets: ficam para outra decisão do titular.
- Mudar `config_reload.py`.
