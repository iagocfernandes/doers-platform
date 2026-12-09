# Revisão independente · onboarding · rodada 01

Código revisado em `88cc293`, intervalo `72d0b1a..88cc293`, com comparação
contra `codex/modulos-base`. A revisão usou a fixture local com dados sintéticos.

## Apontamentos

1. **Importante · O-011 · Recarregar troca a organização ativa.**
   [dist/live.js:139](../../../../dist/live.js#L139).
   **Reprodução.** Abra a escolha na Empresa A, troque para a Empresa B e
   confira o resumo de viewer. Recarregue com `#organization-tools`. No Chromium
   a 390 px, o breadcrumb mudou de Empresa B para Empresa A e a tela reabriu
   com controles de titular. O login sempre seleciona `organizations[0]`.
   **Esperado.** Recuperar a organização ativa validando o vínculo novamente,
   manter o modo somente leitura em B e ler as escolhas desse espaço. A API
   continua validando a organização de cada chamada. O risco aqui é a pessoa
   confirmar a escolha no espaço errado.
   [Captura após recarregar](rodada-01/organizacao-apos-recarregar-390.png).

2. **Importante · O-001 · O convite perde o destino de saída ao recarregar.**
   [dist/live.js:707](../../../../dist/live.js#L707) e
   [dist/live.js:725](../../../../dist/live.js#L725).
   **Reprodução.** Abra o convite fictício, defina a senha e entre como titular.
   Antes da recarga, **Pular para depois** aponta para `#overview`. Recarregue
   na primeira etapa e use a mesma ação. O destino passa para `#organization`
   porque o marcador da sessão já foi consumido e a origem ficou em memória.
   **Esperado.** Preservar a origem pós-convite até concluir ou adiar. Nesse
   percurso, a saída leva à visão geral antes e depois da recarga.
   [Captura da saída após recarga](rodada-01/convite-apos-recarregar-390.png).

3. **Importante · O-008 · O salvamento remove o foco do fluxo.**
   [dist/organization-tools.js:142](../../../../dist/organization-tools.js#L142).
   **Reprodução.** Use Tab, setas e Espaço para escolher Notion. Pressione Enter
   em **Continuar** com o PUT retido no Playwright. Enquanto aparece
   **Salvando…**, `document.activeElement` vira `BODY` e some o indicador de
   foco, em 1440 e 390 px. O título recebe foco no sucesso, o botão de retry no
   erro e **Recarregar escolha** no conflito.
   **Esperado.** Manter um ponto de foco visível dentro da etapa durante a espera,
   com indicação da operação e proteção contra submissão duplicada.
   [Desktop](rodada-01/salvando-1440.png) · [Mobile](rodada-01/salvando-390.png).

4. **Importante · O-020 · O Steve lateral ainda propõe edição de tarefa nativa
   com Notion pendente.**
   [backend/office_actions.py:933](../../../../backend/office_actions.py#L933),
   [dist/live.js:1096](../../../../dist/live.js#L1096) e
   [dist/panel-assistant-actions.js:33](../../../../dist/panel-assistant-actions.js#L33).
   **Reprodução.** Na fixture Office com Notion pendente, abra tarefa existente
   em Trabalho, peça uma edição no Steve lateral e devolva pelo Hermes falso
   uma proposta legítima `panel-config/work_update` para a tarefa em foco.
   A resposta expõe `panel_proposal` com `work_proposal=null`. A gravação exige
   **Aplicar sugestão** e usa o ID e a revisão do item Doers. O parser também
   admite `work_open` nesse caminho.
   **Esperado.** Aplicar a política do turno às propostas de gestor. Orientar
   a concluir a configuração externa e manter a edição manual disponível no módulo.

5. **Importante · O-020 · Falha de leitura da preferência interrompe chats,
   reuniões e entrevistas.**
   [backend/app.py:698](../../../../backend/app.py#L698),
   [backend/tool_preferences.py:158](../../../../backend/tool_preferences.py#L158) e
   [backend/platform.py:109](../../../../backend/platform.py#L109).
   **Reprodução.** Com sessão e membership válidas, devolva 403 apenas na
   leitura da tabela nova no gateway simulado. A API responde
   `401 session_invalid` para o chat, a reunião e a entrevista de criação
   antes de enfileirar. Um 5xx segue o caminho de contingência.
   **Esperado.** Distinguir sessão inválida de preferência indisponível, seguir
   com o chat comum e restringir operações de gestor. Reunião e entrevista
   ficam fora da consulta de preferência.

6. **Importante · Contrato de ações nativas · A escolha só tem mutação no
   contexto de usuário.**
   [backend/tool_preferences.py:126](../../../../backend/tool_preferences.py#L126),
   [backend/tool_preferences.py:140](../../../../backend/tool_preferences.py#L140) e
   [backend/tool_providers/registry.py:13](../../../../backend/tool_providers/registry.py#L13).
   **Verificação.** Compare as rotas registradas e os chamadores do registry.
   O PUT de titular tem revisão e idempotência, mas recebe somente organização
   e identidade humana. A rota com UUID pai e perfil só consulta. O executor
   Hermes e os adaptadores das operações O-038–O-057 seguem pendentes.
   **Esperado.** Disponibilizar as operações previstas no contrato com política
   de papel, revisão e idempotência nas mutações e auditoria da identidade
   completa. O-018 permanece válido para a leitura estruturada que foi entregue.

7. **Importante · O-017 e O-021–O-036 · O atalho de conexão depende de agente
   cadastrado e perde o contexto do provedor.**
   [dist/organization-tools.js:56](../../../../dist/organization-tools.js#L56),
   [dist/organization-tools.js:85](../../../../dist/organization-tools.js#L85) e
   [dist/live.js:395](../../../../dist/live.js#L395).
   **Reprodução.** Salve Notion/Slack e clique **Abrir integrações**. Com agente,
   abre a lista genérica do perfil ativo, começando por Gmail e Google Agenda
   na fixture móvel, sem destacar os dois provedores pendentes ou o próximo
   passo de cada um. Com catálogo legítimo vazio simulado no Playwright,
   o botão abre **Nenhum agente cadastrado** e encerra o percurso.
   **Esperado.** Preservar a escolha e identificar qual conexão resolver,
   em qual espaço e com qual ação. Se o fluxo exigir um agente, explicar
   o requisito e oferecer um caminho de retorno. Notion delimita as páginas
   autorizadas e Slack explicita o workspace e as permissões. Esses estados
   de autorização e destino ainda não podem ser comparados na Doers. A rota
   `POST /api/organization/tool-preferences/{kind}/verify` prevista no contrato
   também está pendente (O-035/O-036).
   O aviso de conexão pendente de O-017 funciona.
   [Integrações no desktop](rodada-01/destino-integracoes-1440.png) ·
   [Mobile](rodada-01/destino-integracoes-390.png) ·
   [Sem agentes](rodada-01/integracoes-sem-agentes-390.png) ·
   [Notion](https://www.notion.com/help/add-and-manage-connections-with-the-api) ·
   [Slack](https://slack.com/help/articles/202035138-Add-apps-to-your-Slack-workspace).

8. **Menor · O-020 · O contexto do turno ainda inclui documento nativo
   vinculado com ClickUp pendente.**
   [backend/office_chat_work.py:55](../../../../backend/office_chat_work.py#L55) e
   [backend/office_work_proposals.py:88](../../../../backend/office_work_proposals.py#L88).
   **Reprodução.** Na fixture Office, vincule uma tarefa Doers ao chat com
   ClickUp pendente. O contexto capturado pelo Hermes falso mostra
   `can_manage_work=false`, `trusted_tasks=[]` e o documento em
   `trusted_pages`. A edição automática do documento fica bloqueada.
   **Esperado.** Tratar a página explicitamente aberta como anexo informado
   pela pessoa, com política documentada de leitura, ou omitir esse documento
   nos turnos em que a política veda consulta ao gestor nativo.

9. **Importante · O-019/O-054 · O registry ainda não valida o vínculo da
   conexão externa ao perfil.**
   [backend/tool_providers/registry.py:20](../../../../backend/tool_providers/registry.py#L20).
   **Verificação.** Inspecione `resolve` com adaptador simulado e uma preferência
   externa verificada sintética. A seleção se limita a organização, tipo e
   provedor. `agent_id` e `profile_id` do contexto não participam da autorização
   da conexão. A escolha real da rodada fica pendente e o registry ainda está
   fora do executor Hermes.
   **Esperado.** Checar a autorização da referência para organização, UUID pai
   e perfil antes de despachar, inclusive quando a conexão já foi verificada.

10. **Menor · O-030/O-036 · O esquema de destino ainda precisa de limites
    antes de habilitar gravações verificadas.**
    [supabase/migrations/20261209153219_organization_tool_preferences.sql:3](../../../../supabase/migrations/20261209153219_organization_tool_preferences.sql#L3) e
    [backend/tool_preferences.py:104](../../../../backend/tool_preferences.py#L104).
    **Verificação.** Compare as constraints e a projeção de leitura. `config`
    aceita qualquer objeto, `connection_ref` aceita texto livre e `verified_at`
    pode ser infinito no banco, valor que o leitor recusa. A leitura retorna
    a linha completa para membros ativos. O PUT atual veda esses campos
    no corpo, então O-016 continua atendido na superfície atual.
    **Esperado.** Definir formato, tamanho e campos retornados para cada
    destino antes de introduzir os novos escritores, mantendo referências
    opacas, sem credenciais, e datas finitas.

## Comprovado nesta revisão

| Verificação | Resultado |
| --- | --- |
| Suíte do brief e verificações locais do CI | `npm ci` offline pelo lockfile, Node 24.22.3, jsdom 31.0.1, três builds, `npm run check`, `npm run check:office3d`, `scripts/check-agent-context.mjs`, verificações JS/DOM do workflow e 89 testes Node passaram. |
| Python 3.12.13 | 840 testes descobertos, 837 passaram e 3 skips de Linux/Hermes. Fixture de estrutura (6) e testes de tenants (92) passaram. As verificações de regressão cobriram tarefas, execução por perfil, entregas, aprovação, comentários, chat do Escritório e revisão otimista. |
| Chromium/Playwright | 1440 × 900 e 390 × 844. Convite, login, configurações, Tab/setas/Espaço/Enter, duas etapas, **Voltar**, adiar sem gravar a etapa aberta, recarga na Empresa A, papel viewer após troca e conflito com foco no botão certo. No 503, retry manteve a mesma chave e o mesmo corpo. O carregamento e o salvamento foram observados com requisições retidas. |
| Medidas da primeira etapa | Desktop com coluna de 560 px e título de 28 px. Mobile com coluna de 350 px, margens de 20 px e título de 24 px. Cartões de 68 px, com 87 px para a recomendação no mobile, gap de 8 px, raio de 10 px, preenchimento de 14 px e sem overflow. |
| Banco e API | Seis migrations e cinco arquivos SQL passaram em PGlite 17.5 com Auth fictício. Confirmados RLS por membership ativa, leitura operator/viewer, escrita exclusiva de owner, escopo composto, replay exato, colisão de chave e revisão obsoleta. A migration é aditiva. A API valida origem, limite de 16 KiB, enum por área, timestamp e UUID. A tela usa rótulos e estados fixos e não aceita conteúdo rico na escolha. Os testes existentes de renderização segura passaram. |
| Identidade e código | A consulta por agente separa organização, vínculo e perfil. Um perfil inexistente é recusado. O turno preserva perfil e bloqueia `work-action` e `work-task` para externo pendente nas fixtures. UI e persistência estão em módulos próprios, com montagem e roteamento no shell. No diff, não encontrei assets da referência nem alterações na lógica interna das trilhas irmãs. |

[Capturas produzidas nesta revisão](rodada-01/).

A imagem Docker e o teste dentro do container ficaram sem verificação nesta
máquina por falta de runtime. O PostgreSQL nativo ficou sem verificação de
concorrência entre duas sessões. O sandbox bloqueou a memória compartilhada
e a revisão automática rejeitou o comando de execução do banco descartável em
`/tmp`. Os testes SQL acima cobrem revisão e idempotência em uma conexão.
OAuth e execução Hermes real ficaram fora das fixtures desta rodada.

VEREDITO: REPROVADO

## Resolução

1. A sessão guarda a organização por conta. Antes de retomar a escolha, o painel confere o vínculo e usa o papel retornado pelo catálogo. O teste recarrega a Empresa B como viewer e repete após a revogação simulada. [Playwright](../../../../tests/organization-tools.browser.mjs)
2. A origem pós-convite permanece na sessão até concluir ou adiar. O teste sai para a visão geral antes e depois de recarregar. [Playwright](../../../../tests/organization-tools.browser.mjs)
3. Durante o PUT, **Continuar** mantém foco visível, informa **Salvando…** e ignora ativações adicionais. O jsdom retém a requisição e confere foco e envio único. O Chromium repete em 1440 e 390 px. [DOM](../../../../tests/organization-tools.dom.test.mjs)
4. O Steve lateral usa a política persistida do turno para work_open e work_update. A resposta orienta a configuração do provedor e a edição manual em Trabalho. A fixture força uma proposta válida sob Notion pendente e comprova que ela fica oculta. [Testes Office](../../../../backend/test_office_tasks_provider.py)
5. Uma falha restrita à tabela de ferramentas preserva o chat comum e restringe o gestor. Reuniões e entrevistas, inclusive mensagens de continuação, dispensam essa leitura. A fixture REST simula o 403 da tabela, sessão expirada e vínculo revogado. [Testes Office](../../../../backend/test_office_tasks_provider.py)
6. O executor e o socket Hermes oferecem as onze operações do contrato com verificação de papel, identidade completa, auditoria, recibos duráveis e revisão em update_task. Os testes cobrem o despacho pelo Hermes e a reconsulta de preferência e membership. Os adaptadores nativos continuam pendentes de integração com as trilhas irmãs e foram exercitados com fakes. Atualizações Notion e ClickUp ficam indisponíveis porque suas APIs de atualização documentam escrita sem condição pela revisão observada. O teste comprova a recusa no adaptador antes de acionar o broker. [Executor](../../../../backend/test_tool_provider_executor.py) · [Hermes](../../../../backend/test_office_provider_tools.py) · [Adaptadores](../../../../backend/test_tool_verification.py) · [Notion](https://developers.notion.com/reference/patch-page) · [ClickUp](https://developer.clickup.com/reference/updatetask)
7. O atalho reabre os provedores escolhidos na organização e no perfil indicados. A tela explica a autorização do workspace ou das páginas, indica o requisito quando não há agente e oferece retorno. O titular informa IDs de destino e o mapeamento Notion, confirma a gravação de teste e pode voltar para verificar outro destino. O POST valida leitura e escrita para os quatro provedores e persiste a prova por revisão e chave. A descoberta paginada de destinos e o callback OAuth real seguem pendentes. [Navegador](../../../../tests/organization-tools.browser.mjs) · [API e Composio fake](../../../../backend/test_tool_verification.py)
8. Turnos com gestor externo ou indisponível dispensam a leitura da página Doers vinculada e a omitem do contexto confiável. A regressão intercepta a leitura e examina as instruções enviadas ao Hermes falso. [Testes Office](../../../../backend/test_office_tasks_provider.py)
9. A autorização exige a referência opaca da conta e o escopo da organização, vínculo, perfil e ator. A execução consulta a conta atual e confirma que o destino foi verificado naquela conexão. Os testes invalidam a prova ao mudar o perfil, ator, referência, destino ou estado da conta. [Registry](../../../../backend/test_tool_provider_executor.py) · [Broker](../../../../backend/test_tool_verification.py)
10. A migration define campos e limites por provedor, referência em formato UUID e data finita. A API projeta a preferência sem a referência interna. Os testes de API e SQL recusam configuração arbitrária, data infinita e referência inválida. [SQL](../../../../supabase/tests/organization_tool_verification.sql) · [API](../../../../backend/test_tool_verification.py)
