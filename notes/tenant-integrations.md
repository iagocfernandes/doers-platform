# Integrações por organização e agente

O painel lista o estado real informado pelo serviço privado do binding. WhatsApp
usa autorização por QR; Gmail, Google Agenda, Drive, Slack, Notion, GitHub e HubSpot
têm catálogo e conexão hospedada Composio. Sem configuração privada, os itens ficam
**Não configurado**, sem botão que simule uma conexão.

## Contrato da API e da interface

`register_integrations_routes(app, agent_context=..., member_role=..., bindings=...)`
recebe os mesmos verificadores de sessão/membership do painel. O binding deve expor
`integration_client(organization_id, agent_id)`. Não há socket global como fallback.

- `GET /api/agents/{agent_id}/integrations`: catálogo e estado.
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
`composio_connect` e `composio_disconnect`. As duas últimas incluem `integration_id`
do catálogo fechado. Status não recebe chave nem inicia autorização. O broker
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

O broker integra `ComposioConnectStore`, usando SQLite exclusivo, chave em
`DOERS_COMPOSIO_API_KEY` e `composio.auth_configs` no binding privado. O mapa
associa IDs do catálogo a IDs `ac_...`; `composio.callback_url` é opcional e vem
apenas da configuração privada. Configurar somente escopos necessários ao serviço.
O runtime atual permite o perfil `default` do binding; outro perfil é recusado
até ganhar ambiente/serviço próprio, sem herdar a conexão.

O `user_id` Composio deriva de organização+agente+perfil. A conexão hospedada usa
`POST /api/v3.1/connected_accounts/link`; o retorno é persistido antes de ser
apresentado. `ACTIVE` só é mostrado após GET do ID salvo confirmar também usuário,
auth config e toolkit. Callback/URL nunca são prova de autenticação. Credenciais
retornadas no estado nativo não são salvas nem enviadas à interface.

Uma retentativa usa a mesma chave e consulta o estado. Resultado incerto de POST
permanece pendente e impede novas tentativas automáticas para evitar duplicação;
reconciliação administrativa é necessária. A desconexão solicita revogação ao
provedor. Quando a API não confirma suporte/revogação, a interface não declara
desconectado. Conectar uma conta não configura automaticamente ferramentas Hermes
nem comprova leitura, envio, execução ou permissão em um aplicativo externo.

Documentação oficial conferida em 16/11/2026:
[Connect Link](https://docs.composio.dev/reference/api-reference/connected-accounts/postConnectedAccountsLink),
[detalhes da conta](https://docs.composio.dev/reference/api-reference/connected-accounts/getConnectedAccountsByNanoid),
[revogação](https://docs.composio.dev/reference/api-reference/connected-accounts/postConnectedAccountsByNanoidRevoke)
e [autenticação manual](https://docs.composio.dev/docs/authentication/manually-authenticating).
Se a verificação de identidade de callback estiver habilitada no projeto Composio,
é necessário implementar seu endpoint autenticado `complete_auth` antes de liberar
essas conexões; este patch usa polling e não implementa esse callback opcional.

## Validação e publicação

`backend/test_tenant_integrations.py`: 18 testes com Supabase/Auth simulado, HTTP
Composio simulado, SQLite e socket Unix temporários. Cobrem autorização, revogação,
isolamento, perfil, idempotência após reinício, resultado incerto, QR/TTL, URLs
permitidas e descarte de dados privados. Nenhum teste usa conta ou envio externo.

`scripts/check-tenant-integrations.mjs`: DOM com jsdom do lockfile. Exercita leitor,
mudança de contexto, respostas tardias, QR vencido, foco durante polling, falha de
consulta, chave preservada após resposta perdida, links e XSS. Verifica regras
responsivas de grid/QR e alvos de toque; inspeção visual real é etapa separada.

Publicação requer painel/API e broker coerentes, socket montado no painel e runtime
isolado. Na ausência de credencial/auth configs Composio, o catálogo permanece
desabilitado. A prova final de WhatsApp depende de leitura do QR pelo titular e
confirmação do bridge; não enviar mensagem para testar a conexão.
