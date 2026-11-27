# Slack da Doers · configuração e bloqueios para o primeiro ensaio

Esta revisão é preparação local, sem instalação, consentimento ou envio. A base é
`e6bcb7d`, que contém a identidade OIDC e a prova local integrada. A configuração
abaixo descreve um vínculo por organização, agente, perfil e workspace. Não é uma
autorização para habilitar o ingresso: as ligações de serviço listadas adiante
ainda faltam.

## O que o titular precisa preparar

1. Escolher a organização Doers, o agente/perfil Hermes, o workspace Slack e um
   canal específico. Registrar os IDs, não nomes ou e-mails. O agente do canal
   atual permite um único ator Doers por binding de canal; vários participantes
   não devem ser atribuídos ao mesmo ator sem uma associação individual.
2. Preparar um aplicativo Slack com bot instalado nesse workspace e convidado ao
   canal escolhido. Para o primeiro ensaio por menção, configurar o evento de bot
   `app_mention` e os escopos `app_mentions:read`, `chat:write` e
   `channels:read` para canal público. Em canal privado, verificar e conceder
   `groups:read` conforme o tipo de canal. `chat:write.public` não é necessário
   quando o bot participa do canal. A assinatura de `app_mention` exige mencionar
   o bot também nos acompanhamentos; não se deve adicionar eventos de histórico
   sem decidir explicitamente pela leitura mais ampla.
3. Configurar Sign in with Slack em fluxo separado de autorização de bot, com
   `openid` e `profile` e redirect HTTPS exato
   `{origem-publica-da-Doers}/integrations/oauth/callback`. A própria pessoa
   deve autenticar no Slack e confirmar o vínculo na Doers. Nome e e-mail não
   substituem a prova dos IDs de usuário e workspace.
4. Após a publicação autorizada de uma rota HTTPS para o receptor, apontar a
   Events API para a URL exata aprovada que encaminha `/slack/events` ao processo
   local. O valor público ainda não existe no inventário e não deve ser inventado.
   O receptor responde ao desafio Slack e verifica HMAC antes do despacho.
5. Provisionar em arquivos privados, por tenant: client ID e client secret OIDC;
   signing secret do app; IDs de organização, agente, perfil, app, workspace e
   canal; ator Doers e IDs Slack autorizados; e a referência opaca da conta
   conectada para o perfil. A conta Composio e a credencial nativa precisam ser
   confirmadas como o mesmo principal Slack, e a pessoa precisa continuar membro
   ativo da organização e do canal. Nunca registrar tokens no repositório, painel,
   logs ou evidência.

Referências oficiais: [evento app_mention](https://docs.slack.dev/reference/events/app_mention/),
[permissão chat:write](https://docs.slack.dev/reference/scopes/chat.write/),
[membros do canal](https://docs.slack.dev/reference/methods/conversations.members/),
[Sign in with Slack](https://docs.slack.dev/authentication/sign-in-with-slack/) e
[Events API por HTTP](https://docs.slack.dev/apis/events-api/using-http-request-urls/).

## Mapa técnico da configuração existente

- OIDC do painel: `DOERS_SLACK_OIDC_CONFIG_FILE` aponta para JSON privado regular
  `0600` com `database`, `client_id`, `client_secret_file`, `panel_origin`,
  `redirect_uri` e `scopes` de organização/agente/perfil/team. A nota
  `frente-e-conversas-slack.md` contém o formato. Banco e WAL/SHM exigem diretório
  privado persistente gravável; painel é montado somente leitura por padrão.
- Office: `slack_team_channels` exige `organization_id`, `agent_id`, `actor_id`,
  `profile_id`, `app_id`, `team_id`, `channel_id`, `participant_user_ids` e
  `event_types`; `slack_signing_secrets` é um mapa privado por `team_id`. Para o
  ensaio mínimo, usar apenas `app_mention` e os IDs autorizados.
- Receptor tenant: `slack-events.json` privado `0600` exige `organization_id`,
  `agent_id`, `app_id`, `team_id`, `signing_secret` e `office_socket` igual a
  `/tenant/sockets/office/broker.sock`. O supervisor só inicia o receptor com
  `DOERS_SLACK_EVENTS_MANAGED=1`, em `127.0.0.1:8662` dentro do tenant. A URL
  pública e seu proxy ainda precisam ser desenhados para preservar o corpo bruto.
- C: `composio.slack_executors.<perfil>` usa `enabled` e `account_ref`. Não ligar
  o executor até provar a conta corrente, o vínculo humano e a revogação. Não
  transportar ou copiar segredos de Hermes para o painel.

## Trabalho técnico que ainda bloqueia o ensaio

1. `OfficeActions.main` ainda não monta as autoridades e o transporte Slack.
   Há agora um transporte para a operação real `chat.postMessage` através do
   proxy Composio, além do adaptador Hermes anterior. O novo transporte fixa a
   conta e somente admite a linha `sending` exata do Office, com autoridade atual
   independente, chave de entrega e cerca de duplicidade. A inicialização real
   ainda não injeta essa autoridade: sem ela, o broker recusa antes da rede.
   `HermesSlackTransport` permanece sem ponte entre os processos Office/gateway.
2. O vínculo OIDC gravado pelo painel ainda não é consultado por uma autoridade
   privada que prove membership Doers atual no ingresso e na entrega. Não usar
   `actor_id` estático como prova. Exigir também `auth.test` das duas contas e
   `conversations.members` para o bot e o autor no canal.
3. O gateway nativo e o receptor não podem processar o mesmo pedido. No snapshot
   revisado, excluir explicitamente o canal Doers de `slack.allowed_channels`,
   mantendo uma lista não vazia, e verificar de novo o comportamento no Hermes
   instalado; `ignored_channels` também bloqueia envio e não serve para isso.
4. O inventário de publicação existente contém publicadores restritos para
   versões anteriores e WhatsApp, sem release Slack. É necessário um candidato
   integrado com versões coerentes do painel, Office, integração e gateway,
   mounts/sockets, proxy e rollback revisados. Não reutilizar um publicador
   restrito como autorização de publicação Slack.

O snapshot local Hermes usado para checar o plugin não tem metadados Git próprios:
`959ffff` identifica a worktree Doers que o continha; `3b421578588243f920886e6fe79a6faa87ea026e`
é o Hermes original observado. Não há prova local de equivalência do snapshot a
esse commit. A compatibilidade do overlay é conferida pelos quatro hashes de arquivo.

## Prova local sem rede

Com dependências do projeto já instaladas, executar:

```sh
python -m unittest backend.test_slack_binding_oidc_integration backend.test_slack_end_to_end_fixture backend.test_slack_actor_binding backend.test_slack_runtime_identity backend.test_slack_team_channels backend.test_slack_events_http -v
python -m unittest backend.test_slack_composio_transport -v
npm run check:slack-binding
```

Os testes usam assinatura OIDC de chave gerada localmente e eventos assinados.
O teste do transporte executa código Office, broker e store reais com proxy HTTP
substituído por fixture: confirma corpo `chat.postMessage`, thread, escopo, recusa
de alteração, revogação e cerca para confirmação perdida. Não prova configuração,
OAuth, rede, identidade da conta ou entrega no Slack real. Resultado incerto
após um envio não é repetido automaticamente; requer conciliação antes de qualquer
nova tentativa.
