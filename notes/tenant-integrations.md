# Integrações por organização e agente

O painel lista o estado real informado pelo serviço privado do binding. WhatsApp
usa autorização por QR; Gmail, Google Agenda, Drive, Slack, Notion, GitHub e HubSpot
têm catálogo e conexão hospedada Composio. O catálogo permite buscar outras
ferramentas. Sem a chave privada do serviço, **Conectar** abre a orientação de
ativação; o estado continua **Não configurado** e nenhuma conta é criada.

## Contrato da API e da interface

`register_integrations_routes(app, agent_context=..., member_role=..., bindings=...)`
recebe os mesmos verificadores de sessão/membership do painel. O binding deve expor
`integration_client(organization_id, agent_id)`. Não há socket global como fallback.

- `GET /api/agents/{agent_id}/integrations`: catálogo e estado.
- `GET /api/agents/{agent_id}/integrations/catalog?query=...&cursor=...`: descoberta
  paginada de ferramentas, sem iniciar autorização.
- `GET /api/agents/{agent_id}/integrations/{integration_id}`: estado de um item.
- `POST /api/agents/{agent_id}/integrations/{integration_id}/connect` e `/disconnect`:
  somente `{"idempotency_key":"UUID"}` no corpo.

Todas as rotas exigem `organization_id` e `profile_id` explícitos na query.
Owner/operator podem alterar; viewer consulta sem receber QR ou link de autorização.
Escritas exigem mesma origem e JSON. A resposta sempre confirma organização, agente
e perfil; estados de outro contexto são recusados, inclusive `default` como fallback.
Chaves, tokens, contas Composio completas, paths e respostas nativas não são públicos.

O frontend exporta `mountTenantIntegrations(root, {api, url, organizationId, agentId,
profileId, readOnly, mode, onSessionExpired})`. `url(suffix)` preserva o contexto
completo. `mode` aceita `channels`, `tools` ou `all`. O retorno oferece `refresh()`,
`busy()` e `destroy()`. A destruição invalida respostas pendentes e remove QR/timers.
Nenhuma mutação é feita ao montar ou atualizar a tela.

## Protocolo privado

Transporte JSON por linha em socket Unix privado, utilizando `OperationClient`:

```json
{"operation":"whatsapp_connect","organization_id":"UUID","agent_id":"UUID","profile_id":"default","actor_id":"UUID","idempotency_key":"UUID"}
```

As operações são `integration_status`, `whatsapp_connect`, `whatsapp_disconnect`,
`composio_connect`, `composio_disconnect` e `integration_catalog`. As mutações
Composio incluem `integration_id`; o catálogo recebe `query` e `cursor`.
O slug deve corresponder a um toolkit nativo confirmado pelo serviço privado.
`whatsapp` é reservado ao canal nativo e é omitido da descoberta Composio.
Status não recebe chave nem inicia autorização. O broker
confere a allowlist do binding/perfil e a identidade do processo que acessa o socket.
Persistência de idempotência pertence ao broker/adaptador, não ao navegador.

Resposta: `{"data":{"organization_id":"...","agent_id":"...","profile_id":"...",
"integrations":[...]}}`. Cada item contém `id`, `state`, `configured`, `observed_at`,
`expires_at`, `qr_data_url`, `can_connect`, `can_disconnect` e, opcionalmente,
`connect_url`/`reason_code`. `state` aceita `not_configured`, `disconnected`,
`connecting`, `qr_pending`, `connected`, `expired`, `error` e `unsupported`.

QR é PNG em data URL, limitado a 192 KiB e 2048×2048 pixels, exclusivamente durante
`qr_pending`, com prazo futuro de até cinco minutos. Link Composio exige HTTPS em
`connect.composio.dev/link/...` e prazo válido. Consultas antigas não comprovam
conexão: uma observação com mais de dois minutos vira estado não confirmado.
O navegador também remove o desafio ao expirar, mesmo sem resposta nova do servidor.

## Composio privado

O broker integra `ComposioConnectStore`, usando SQLite exclusivo e chave em
`DOERS_COMPOSIO_API_KEY`. O mapa opcional `composio.auth_configs` permite reaproveitar
configs `ac_...` explicitamente administradas. Sem uma config existente, somente
um POST **Conectar** pode criar a config correspondente e iniciar um Connect Link.
`composio.callback_url` é opcional e vem apenas da configuração privada.
Configurar somente escopos necessários ao serviço.
O runtime consulta o inventário privado de perfis pelo broker de controle. Um
perfil novo ganha seu escopo Composio ao abrir Integrações. Perfis já cadastrados
usam o mesmo fluxo e preservam as conexões gravadas nos seus próprios escopos.
O canal nativo WhatsApp continua configurado no perfil `default`.

O `user_id` Composio deriva de organização+agente+perfil. A conexão hospedada usa
`POST /api/v3.1/connected_accounts/link`; o retorno é persistido antes de ser
apresentado. `ACTIVE` só é mostrado após GET do ID salvo confirmar também usuário,
auth config e toolkit. Callback/URL nunca são prova de autenticação. Credenciais
retornadas no estado nativo não são salvas nem enviadas à interface.

Antes de conectar, um GET do toolkit confere novamente nome, slug e suporte atual.
OAuth gerenciado usa `use_composio_managed_auth`. Toolkits API_KEY sem campos
obrigatórios na criação da config usam `use_custom_auth`, `API_KEY` e credenciais
vazias: o titular informa a chave no site hospedado Composio. OAuth que exige app
próprio precisa de configuração administrativa explícita. Catálogos locais,
customizados, desativados ou sem autenticação suportada não ganham botão funcional.

Autoconfigs e metadados públicos validados são persistidos em tabelas aditivas,
escopadas por organização+agente+perfil. O HTTP nunca altera JSON de configuração
do runtime. A reserva idempotente é gravada antes de criar auth config ou link:
resposta perdida em qualquer fase bloqueia repetição automática, inclusive com
outra chave, até reconciliação. O mapa privado existente permanece como override.

O catálogo retorna 24 itens por página; busca tem limite de 100 caracteres. Cursores
são handles locais aleatórios ligados ao escopo e à busca, válidos por dez minutos.
Cache de páginas dura 60 segundos e guarda no máximo 32 páginas; o cache persistido
de metadados é limitado a mil entradas sem conexões/configs. O snapshot inclui as
ferramentas conectadas além das sete iniciais, com limite de 32 conexões/configs.
Ele não faz sete consultas de toolkit a cada poll. Leituras de status têm orçamento
global de seis segundos, ordem alternada e cache de conexões confirmadas por até
30 segundos, preservando o horário real da observação. Falha nunca renova a prova.

Catálogo e snapshot incluem `connection_setup:{configured,state,reason_code}`.
Sem chave do projeto, `state` é `required`; um POST retorna HTTP 503 com
`integration_setup_required`. Viewer continua sem mutações, QR ou links de auth.

Uma retentativa usa a mesma chave e consulta o estado. Resultado incerto de POST
permanece pendente e impede novas tentativas automáticas para evitar duplicação;
reconciliação administrativa é necessária. A desconexão solicita revogação ao
provedor. Quando a API não confirma suporte/revogação, a interface mantém a
desconexão sem confirmação. O estado da conta registra o consentimento OAuth.
A execução também depende de uma ferramenta autorizada no canal.

## Leitura de contas conectadas no Doers

A cada pergunta em um chat privado, o Hermes busca as ações de leitura do
perfil pelo socket privado do Office, inclusive no painel de Integrações. O
socket resolve organização, agente, perfil e ator pelo run Office autenticado.
O broker da conta confere o iniciador do consentimento e revalida o estado e a
identidade da conta no provedor antes de executar cada ação. Após revogação,
o turno seguinte consulta a lista atualizada, inclusive em conversas existentes.

As ações registradas cobrem agenda principal do Google Agenda, busca de e-mails
no Gmail, arquivos no Drive, mensagens no Slack, páginas e bases no Notion,
issues no GitHub, contatos no HubSpot e workspaces e tarefas com prazo no ClickUp.
O catálogo de ações define o endpoint, o tipo de consulta e os campos retornados.
O cartão identifica as ações que o agente pode tentar no Doers, e o resultado
da conversa confirma se o serviço permitiu a leitura.

No WhatsApp gerenciado, a ferramenta exige uma conversa direta de um
administrador atual e um vínculo privado confirmado. Em `integration.json`,
`calendar_whatsapp_actors` mapeia o UUID da pessoa no catálogo do WhatsApp ao
UUID do usuário Doers que autorizou o Agenda. Confirme o número com o titular
antes de gravar o vínculo. O controller restringe ao DM a resposta que usa
eventos e exclui esse turno do histórico que segue para a próxima inferência.

A chamada lista a agenda principal em horário de Brasília, com intervalo de
até 31 dias. O retorno traz até 30 eventos com título e horário e indica
quando há mais resultados. OAuth, edição de eventos e consultas a calendários
secundários seguem fora desta ferramenta de leitura.

Contratos externos: [Composio Execute Proxy](https://docs.composio.dev/reference/api-reference/tools/postToolsExecuteProxy),
[Google Calendar Events: list](https://developers.google.com/workspace/calendar/api/v3/reference/events/list),
[ClickUp Get Filtered Team Tasks](https://developer.clickup.com/reference/getfilteredteamtasks),
[HubSpot CRM Search](https://developers.hubspot.com/blog/when-to-use-crm-search-api-vs.-object-specific-apis).

Documentação oficial conferida em 16/11/2026:
[Connect Link](https://docs.composio.dev/reference/api-reference/connected-accounts/postConnectedAccountsLink),
[detalhes da conta](https://docs.composio.dev/reference/api-reference/connected-accounts/getConnectedAccountsByNanoid),
[revogação](https://docs.composio.dev/reference/api-reference/connected-accounts/postConnectedAccountsByNanoidRevoke)
e [autenticação manual](https://docs.composio.dev/docs/authentication/manually-authenticating).
O catálogo e a criação administrativa seguem
[toolkits](https://docs.composio.dev/reference/api-reference/toolkits/getToolkits),
[detalhes de toolkit](https://docs.composio.dev/reference/api-reference/toolkits/getToolkitsBySlug)
e [auth configs programáticas](https://docs.composio.dev/docs/authentication/programmatic-auth-configs).
Se a verificação de identidade de callback estiver habilitada no projeto Composio,
é necessário implementar seu endpoint autenticado `complete_auth` antes de liberar
essas conexões; este patch usa polling e não implementa esse callback opcional.

## Validação e publicação

O supervisor do tenant inicia o socket privado `office/connected-tools.sock`
e fornece ao broker de integrações o socket de controle do mesmo binding.
No host, `run-office-actions.sh` seleciona o broker de integrações por
`agent-bindings.json`, e a unit do gateway aponta para o socket privado do Office.
Aplique `office_calendar_overlay.py --source DIRETORIO` à fonte Hermes
preparada para publicação no host. As imagens de tenant aplicam o mesmo overlay
durante o build. Nas instâncias legadas de configurações e consentimento,
disponibilize o `agent-bindings.json` e o socket de controle do binding ao
serviço, por mounts somente leitura quando rodarem em container. Esses serviços
aceitam o inventário via `--agent-bindings` ou `DOERS_AGENT_BINDINGS_FILE`.
Um binding que só possui controle precisa receber um serviço de
conversa e um broker de integrações próprios antes de participar da publicação.
Para uma organização nova, o [provisionamento Composio](../deploy/tenants/COMPOSIO-ONBOARDING.md)
precisa estar concluído antes de abrir o catálogo de integrações.

Os testes `backend/test_office_connected_tools.py` e
`backend/test_connected_read_catalog.py` verificam a troca de ações na mesma
conversa, o perfil e ator escolhidos pelo Office, a projeção do cartão e
consultas com respostas simuladas. Para a aceitação com contas reais, valide
conectar, perguntar e desconectar no mesmo chat de um agente existente e de
um perfil recém-criado, respeitando os dados autorizados a cada um.

`backend/test_tenant_integrations.py`: testes com Supabase/Auth simulado, HTTP
Composio simulado, SQLite e socket Unix temporários. Cobrem autorização, revogação,
isolamento, perfil, idempotência após reinício, resultado incerto, QR/TTL, URLs
permitidas e descarte de dados privados. Nenhum teste usa conta ou envio externo.
Também cobrem catálogo/cache/paginação, cursor de outra organização/perfil,
metadados inválidos, fresh GET antes de conectar, autoconfig OAuth/API_KEY,
resposta perdida em ambas as fases e ferramenta dinâmica no snapshot após reinício.
O broker tem testes próprios do wire de catálogo e conexão dinâmica após autorização.

`scripts/check-tenant-integrations.mjs`: DOM com jsdom do lockfile. Exercita leitor,
mudança de contexto, respostas tardias, QR vencido, foco durante polling, falha de
consulta, chave preservada após resposta perdida, links e XSS. Verifica regras
responsivas de grid/QR e alvos de toque; inspeção visual real é etapa separada.

Publicação requer painel/API e broker coerentes, socket montado no painel e runtime
isolado. Na ausência de chave Composio, o catálogo inicial permanece acessível com
orientação de ativação. Auth configs podem ser criadas somente ao conectar.
A prova final de WhatsApp depende de leitura do QR pelo titular e
confirmação do bridge; não enviar mensagem para testar a conexão.
