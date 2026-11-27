# Frente E · Conversas e Slack

Base desta integração: `7a9caf5`; a prova inicial partiu de `0b45ac698b2f19f874ec6057fc0d92243824d323`. O fluxo de revisão existente associa entrega a run e perfil, registra versões, decisões e participantes e mantém a conversa de origem privada. `backend.test_office_reviews` exercita entrega, pedido de ajuste, nova versão, aprovação, reabertura e acesso dos participantes.

A prova Slack usa `OfficeActions`, SQLite e a interface de runs nativa com `FakeNative`; apenas capacidade e transporte são fixtures. Um evento autorizado cria uma conversa e um run para o perfil explícito; a resposta simulada usa o canal e a thread raiz do evento. Ingresso e run são transacionais; replay e concorrência não criam outro run. Falha ou confirmação perdida no transporte deixa o envio como `uncertain`, sem repetição automática. Outro destino ou participante é recusado. Os testes também cobrem revogação e limites. Não houve comunicação externa.

## Integração autenticada preparada

- `slack_event_ingest` não aceita `actor_id`: o Office exige corpo bruto, timestamp e assinatura Slack v0, verifica HMAC e janela de cinco minutos e só então resolve o ator pelo binding privado de app, workspace e canal. Uma chamada direta forjada falha antes de criar conversa ou run.
- `backend.slack_events_http` implementa o endpoint Events API limitado a 64 KiB. Responde ao `url_verification` assinado e encaminha somente `event_callback` do `api_app_id` e `team_id` configurados. O Office repete a verificação; o receptor HTTP não é a única fronteira de confiança.
- `HermesSlackTransport` adapta a interface oficial do runtime `BasePlatformAdapter.send(chat_id, content, reply_to, metadata)` no loop que já pertence ao gateway; ele não cria outro loop para o cliente Slack. Preserva workspace e thread raiz e exige confirmação por `SendResult`. Essa interface não oferece chave de idempotência: resultado desconhecido permanece `uncertain`, sem retry.
- A configuração privada exige `app_id` no binding e `slack_signing_secrets` por workspace. O receptor recebe organização, agente, app, workspace, segredo e socket Office fora do Git; nenhum deles vem do payload como identidade Doers.

## Dependências para integração

- O contrato C agora registra `slack_team_receive_and_reply` somente no contexto `slack`. A ação aparece apenas quando `composio.slack_executors.<perfil>` está habilitado e seu `account_ref` coincide com a conta Slack ativa e consentida naquele perfil. A conta conectada, sozinha, não habilita o executor. Substituir ou revogar a conta remove a ação.
- `SlackCapabilityAdapter` consulta `integration_action_capabilities` com organização, agente, perfil e ator exatos. Ele exige, adicionalmente, um executor privado habilitado para o mesmo `team_id`, o mesmo `account_ref` e uma autoridade atual de ator/participante. A ponte reconsulta essa decisão no ingresso, antes da admissão nativa e antes da entrega. Exceção, resposta malformada, troca de conta ou revogação resultam em recusa.
- O receptor HTTP tem inicialização opt-in no `supervise.py`, limitada ao loopback; não há reverse proxy ou rota pública. Office e gateway são processos separados; falta uma ponte privada de entrega, versionada junto do runtime, que forneça o adapter autenticado ao transporte (ou contrato equivalente sobre socket). Não tratar fixture como transporte real ativo. Não habilitar bindings antes de validar essa ligação, a configuração administrativa e a conta efetiva no Steve. Conciliação incerta exige operação humana; não reenviar automaticamente.
- Antes de ativar Events API, comprovar que o gateway Slack nativo não processa também os mesmos eventos: duas entradas independentes poderiam produzir duas respostas, fora da deduplicação local da Doers. A barreira de ingresso nativo precisa ser implementada e ensaiada na versão instalada.
- O consentimento de C comprova o consentimento do ator para a conta observada, mas não prova que a credencial do gateway pertence a essa conta, que o ator continua membro da organização ou que o usuário Slack continua no canal. O `account_ref` deve ser provisionado somente após verificar o token e o workspace do executor. O adaptador falha fechado sem a função `authorize_actor` atual. Ainda é necessário ligá-la a uma fonte autorizada da frente A e à verificação de membership do workspace/canal; binding privado não deve ser apresentado como sessão verificada. O piloto de grupos continua separado: esta fatia não integra sua interface ou delegação de grupo.
- Na mesma versão integrada e após coordenação no chat principal, ensaiar no Steve da Doers com canal autorizado: pedido, resposta na thread correta, seguimento, revogação, reinício e ausência de duplicata. Conferir também entrega, ajuste, aprovação, autoria, acesso dos participantes e versões após reabrir a conversa.

### Prova de identidade preparada, ainda sem fonte live

`SlackRuntimeIdentityVerifier` é o `authorize_actor` estrito do executor. A cada ingresso e rechecagem ele exige: `current_actor(organization_id, agent_id, actor_id, profile_id, slack_user_id)` retornando exatamente o vínculo ativo; `auth_test(..., account_ref)` no serviço da conta Composio efetiva; `auth_test(...)` no adapter Slack nativo do Hermes; e `conversations_members(..., channel_id, cursor, limit)` no mesmo cliente nativo. Os dois `auth.test` precisam retornar o mesmo `(team_id, user_id)`, e tanto esse usuário executor quanto o autor Slack do evento precisam constar no canal. Não há cache. Erro, método indisponível, resposta parcial, cursor repetido ou mais de 10 páginas de 200 membros recusam a autorização.

O receptor Doers e o gateway Slack nativo não podem admitir o mesmo evento. Antes de qualquer opt-in, cada canal ligado ao receptor precisa estar explicitamente fora de `slack.allowed_channels` no gateway; o overlay de identidade recusa inicialização sem essa barreira. Não usar `ignored_channels`: no Hermes revisado ele também bloqueia `send`, impedindo a resposta na thread. Essa exclusão é pinada aos hashes do snapshot e deve ser revalidada a cada atualização do Hermes. O bridge desta candidata é somente leitura (`auth.test` e `conversations.members`) e não envia mensagens.

O `SlackCapabilityAdapter` agora passa o `account_ref` do executor privado para essa prova e continua comparando-o com a capacidade Composio corrente depois da verificação. O lado Composio possui uma operação privada tenant-only: ela revalida consentimento, conta ativa, `account_ref` corrente e executor habilitado; chama somente `POST https://slack.com/api/auth.test` por `/tools/execute/proxy`; e devolve apenas `ok`, `team_id` e `user_id`. O chamador não escolhe endpoint nem ID de conta. O socket usa a restrição existente por `SO_PEERCRED`: o UID externo configurado recebe 404 para essa operação, enquanto processos do mesmo runtime tenant compartilham a autoridade. Isto não diferencia dois processos com o mesmo UID.

Os testes usam somente fixtures; nenhum token é lido e nenhuma conexão externa é aberta. O plugin de leitura Hermes e seu cliente foram preparados para o snapshot `959ffffa9da8ca92250dd33bff4bca4642488a50`, com hashes conferidos pelo instalador; ainda não estão ligados ao Office ou instalados no Steve. `PlatformGateway.memberships` confirma membership somente com o JWT atual de uma sessão Doers; o ingresso Slack não possui esse JWT nem uma autoridade privada equivalente para consultar o ator pelo UUID. Portanto não há hoje fonte suficiente para implementar `current_actor` no runtime. Manter executor desabilitado até A fornecer uma consulta privada, autenticada entre serviços, que confirme membership ativa, agente/perfil corrente e o binding Slack exato. O aceite no Steve também precisa confirmar que o projeto Composio permite o proxy fixo de `auth.test` para a conexão Slack instalada.

O instalador de leitura é `deploy/tenants/slack_runtime_identity_overlay.py`; ele recusa arquivos Hermes com hashes diferentes e não substitui plugin existente. Ele não é chamado pela imagem ou supervisor automaticamente. O receptor opt-in também não é uma integração completa: `OfficeActions.main` ainda não injeta transporte nem as autoridades reais, e não existe operação de entrega na ponte de leitura. Não habilitar o executor ou a recepção de produção com esta revisão.

## Reproduzir

```sh
python -m unittest backend.test_slack_capability_adapter -v
python -m unittest backend.test_slack_runtime_identity -v
python -m unittest backend.test_slack_events_install backend.test_slack_runtime_identity_bridge -v
python -m unittest backend.test_slack_team_channels backend.test_office_reviews -v
python -m unittest backend.test_slack_events_http -v
python -m unittest backend.test_slack_end_to_end_fixture -v
python -m unittest discover -s backend -t . -p 'test_*.py'
npm run check:shared-communications
```

O limite local é 4.000 caracteres por entrada e saída (saída longa é truncada), 64 KiB por evento, 10.000 eventos por destino e os limites já existentes do Office (100 conversas por ator, 200 mensagens por conversa e 12 runs ativos). Os limites e a estratégia de retenção precisam ser revistos antes de uma operação contínua.
