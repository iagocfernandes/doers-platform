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

Os testes usam somente fixtures; nenhum token é lido e nenhuma conexão externa é aberta. O plugin de leitura foi preparado com quatro arquivos de um snapshot local Hermes sem metadados Git, dentro de uma worktree Doers no commit `959ffffa9da8ca92250dd33bff4bca4642488a50`. Este é um commit Doers, não Hermes. O Hermes original observado foi `3b421578588243f920886e6fe79a6faa87ea026e`; não há prova local de que o snapshot sem Git corresponda a esse commit. A compatibilidade do instalador depende exclusivamente dos quatro hashes SHA-256 em `SOURCE_HASHES`, não de um SHA de commit. O plugin e seu cliente ainda não estão ligados ao Office ou instalados no Steve. `PlatformGateway.memberships` confirma membership somente com o JWT atual de uma sessão Doers; o ingresso Slack não possui esse JWT nem uma autoridade privada equivalente para consultar o ator pelo UUID. Portanto não há hoje fonte suficiente para implementar `current_actor` no runtime. Manter executor desabilitado até A fornecer uma consulta privada, autenticada entre serviços, que confirme membership ativa, agente/perfil corrente e o binding Slack exato. O aceite no Steve também precisa confirmar que o projeto Composio permite o proxy fixo de `auth.test` para a conexão Slack instalada.

O instalador de leitura é `deploy/tenants/slack_runtime_identity_overlay.py`; ele recusa arquivos Hermes com hashes diferentes e não substitui plugin existente. Ele não é chamado pela imagem ou supervisor automaticamente. O receptor opt-in também não é uma integração completa: `OfficeActions.main` ainda não injeta transporte nem as autoridades reais, e não existe operação de entrega na ponte de leitura. Não habilitar o executor ou a recepção de produção com esta revisão.

### Vínculo explícito de ator em fixture

`SlackActorBindingStore` fecha localmente o contrato de `current_actor` sem transformar `auth.test` em identidade humana. O início exige que o ator autenticado seja o próprio ator, membership Doers atual, consentimento booleano explícito e um `team_id` confirmado por uma autoridade privada de times/executores. O adaptador OIDC recebe a resposta de autorização apenas em memória e valida a assinatura por JWKS, `iss=https://slack.com`, `aud`, `nonce` e `exp`; ele normaliza somente `sub` para `subject`/`user_id` (que o store exige serem iguais) e o claim `https://slack.com/team_id` para `team_id`. Nome e e-mail não entram no contrato. Código, token, `state` e `nonce` em claro não são persistidos. A fixture integrada usa uma chave RSA gerada no teste; o ensaio com Slack real permanece pendente.

O SQLite privado guarda hashes de `state` e `nonce`, IDs canônicos e timestamps. O estado expira em no máximo 10 minutos, é consumido uma única vez antes de verificar a prova e fica preso a organização, agente, perfil, ator e time. Há no máximo 8 desafios pendentes e 8 vínculos ativos por ator; a resposta de autorização aceita até 16 KiB. Um mesmo sujeito Slack não pode representar dois atores no mesmo escopo. Revogação também cancela uma primeira tentativa ainda sem vínculo ativo: ela invalida desafios do escopo e incrementa uma geração durável, inclusive para impedir que uma prova já em andamento recrie o vínculo depois da revogação. Membership e time autorizado são reconsultados depois da prova e em toda consulta do runtime.

As rotas autenticadas `begin`, `complete` e `revoke` ficam sob
`/api/agents/{agent_id}/integrations/slack/actor-binding/`. Elas aceitam somente
JSON same-origin, derivam o ator exclusivamente do JWT Doers e permitem que o
próprio membro ativo, inclusive viewer, vincule sua identidade sem receber
permissão de escrita em integrações. Organização, agente e perfil são
revalidados; o time vem exclusivamente do arquivo privado. A conclusão fica
presa ao mesmo ator que iniciou o estado e reconsulta membership e perfil Hermes
depois da prova OIDC, antes da escrita local. O início devolve a URL de autorização,
que contém state e nonce temporários; as demais respostas não devolvem código,
claims, JWT, usuário Slack ou time.

`DOERS_SLACK_OIDC_CONFIG_FILE` aponta para JSON regular `0600`, fora da árvore
publicada e sem symlink. O arquivo fixa banco privado, client ID, arquivo de
segredo `0600`, `panel_origin`, callback e os escopos exatos
organização/agente/perfil/time. O callback aceito é exatamente
`{panel_origin}/integrations/oauth/callback`, em HTTPS e sem query ou fragmento.
O verificador live troca o código e busca JWKS apenas nos endpoints Slack fixos,
sem redirects. A área Integrações consulta somente `bound`/`pending`, inicia o
consentimento, abre a URL Slack validada, recebe a landing por `BroadcastChannel`
preso ao `state`, conclui e revoga o vínculo. Código e estado permanecem apenas
em memória, não entram em DOM, `localStorage` ou `sessionStorage`; retorno que
chega enquanto `begin` ainda está ocupado fica enfileirado. Configuração ausente
mostra o pré-requisito sem botão inoperante. Ingresso/executor continuam
desligados e o ensaio real no Steve ainda depende da configuração privada e do
consentimento no provedor.

Para preparar uma instalação, o operador deve cadastrar no aplicativo Slack o
redirect exato da Doers e as permissões Sign in with Slack `openid` e `profile`.
O painel precisa de um diretório privado persistente gravável para o banco SQLite
e seus arquivos WAL/SHM; a imagem atual é somente leitura, portanto esse diretório
precisa de montagem própria. A configuração e o segredo devem ser montados em
arquivos privados somente de leitura acessíveis ao processo do painel. Exemplo de
estrutura, com valores substituídos pelo operador e sem credenciais no Git:

```json
{
  "database": "/run-private/slack-bindings/actors.sqlite",
  "client_id": "CLIENT_ID_DO_SLACK",
  "client_secret_file": "/run-private/slack-oidc/client-secret",
  "panel_origin": "https://doers.example.com",
  "redirect_uri": "https://doers.example.com/integrations/oauth/callback",
  "scopes": [{
    "organization_id": "UUID_DA_ORGANIZACAO",
    "agent_id": "UUID_DO_AGENTE",
    "profile_id": "PERFIL_HERMES",
    "team_id": "ID_DO_WORKSPACE_SLACK"
  }]
}
```

O JSON e o arquivo de segredo exigem modo `0600`; a variável
`DOERS_SLACK_OIDC_CONFIG_FILE` deve apontar para o JSON privado. O processo precisa
conseguir acessar os endpoints oficiais de token e JWKS do Slack. Sem essa
configuração, a interface informa que o vínculo está indisponível. A instalação
deve ser homologada com a configuração e autorização reais, sem habilitar o
ingresso ou o envio Slack nesta etapa.

## Reproduzir

`backend.test_slack_end_to_end_fixture` também encadeia, na mesma prova offline,
OIDC assinado por RSA → vínculo pessoal persistido → verificador de identidade e
capacidade → evento Slack assinado → run Office → resposta simulada na thread.
O replay cria um único run e uma única entrega; outro time, canal ou usuário é
recusado. Revogar o vínculo após o run nativo e antes da entrega impede a resposta.
As autoridades de membership, conta, executor Hermes e transporte são fixtures:
esta prova não liga nem habilita o ingresso ou o envio reais.

```sh
python -m unittest backend.test_slack_capability_adapter -v
python -m unittest backend.test_slack_runtime_identity -v
python -m unittest backend.test_slack_actor_binding -v
python -m unittest backend.test_slack_actor_binding_routes backend.test_slack_oidc -v
python -m unittest backend.test_slack_binding_oidc_integration -v
npm run check:slack-binding
python -m unittest backend.test_slack_events_install backend.test_slack_runtime_identity_bridge -v
python -m unittest backend.test_slack_team_channels backend.test_office_reviews -v
python -m unittest backend.test_slack_events_http -v
python -m unittest backend.test_slack_end_to_end_fixture -v
python -m unittest discover -s backend -t . -p 'test_*.py'
npm run check:shared-communications
```

O limite local é 4.000 caracteres por entrada e saída (saída longa é truncada), 64 KiB por evento, 10.000 eventos por destino e os limites já existentes do Office (100 conversas por ator, 200 mensagens por conversa e 12 runs ativos). Os limites e a estratégia de retenção precisam ser revistos antes de uma operação contínua.
