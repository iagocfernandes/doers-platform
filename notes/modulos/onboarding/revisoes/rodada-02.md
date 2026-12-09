# Revisão independente · onboarding · rodada 02

Código revisado em `8a3e2d8`, intervalo `eb3e0202fd20574a1bcb57bff0aff045e5f82bbd..HEAD`, com comparação a `codex/modulos-base`. A rodada acrescentou descoberta e seleção de destinos, mapeamento de propriedades do Notion e consulta do estado da prova por perfil. Esta revisão altera o checklist e registra evidências em [37 capturas](rodada-02/).

## Verificação e isolamento

1. **Bloqueante · O-035 · Recarregar perde a chave de uma gravação incerta.**
   **Reprodução.** Na fixture, selecione **#produto**, confirme a escrita e devolva `tool_verification_uncertain`. Recarregue, escolha o mesmo canal e confirme novamente. Em 1440 e 390 px, o Playwright observou o mesmo perfil, destino e revisão com dois UUIDs diferentes. O recibo do broker é indexado pela chave. Se a primeira escrita já chegou ao provedor, a chave nova permite uma segunda gravação.
   **Esperado.** Recuperar a tentativa pendente no escopo da organização, vínculo, perfil, destino e revisão. Permitir uma nova tentativa com nova chave depois de a pessoa resolver explicitamente a incerteza.
   [dist/organization-tool-verification.js:258](../../../../dist/organization-tool-verification.js#L258) · [dist/organization-tool-verification.js:344](../../../../dist/organization-tool-verification.js#L344) · [backend/tool_providers/composio.py:231](../../../../backend/tool_providers/composio.py#L231) · [1440 px](rodada-02/verificacao-incerta-apos-recarregar-1440.png) · [390 px](rodada-02/verificacao-incerta-apos-recarregar-390.png).

2. **Importante · O-036, O-067 · Uma prova revogada volta a valer e pode continuar em uso pelo agente.**
   **Reprodução.** Verifique um destino ClickUp com o broker falso. Faça a leitura devolver 403 e depois 200 para a mesma conta e destino. A consulta passa de `reconnect` a `verified` sem nova escrita. O Playwright confirmou em ambos os tamanhos que o cartão reaparece como **Destino verificado** sem novo POST de verificação quando o status volta a aprovar a prova. Outra sonda removeu a propriedade Descrição de uma fonte Notion verificada. A consulta devolveu acesso inválido e a operação do agente ainda criou uma tarefa sintética com apenas o título. Se a permissão de escrita for removida e a leitura continuar disponível, a consulta também preserva `verified`.
   **Esperado.** Preservar a prova histórica em Configurações e invalidar seu uso corrente na interface e no executor até nova verificação explícita quando a perda de acesso for constatada. Informar o que a leitura atual de fato confirma.
   [backend/tool_providers/composio.py:210](../../../../backend/tool_providers/composio.py#L210) · [backend/tool_providers/composio.py:297](../../../../backend/tool_providers/composio.py#L297) · [1440 px](rodada-02/prova-antiga-restaurada-1440.png) · [390 px](rodada-02/prova-antiga-restaurada-390.png).

3. **Importante · O-035, O-036 · O fluxo confunde negativa definitiva e resultado incerto.**
   **Reprodução.** Com leitura aceita, faça o transporte falso do ClickUp devolver 403 na criação de teste. A API responde `tool_verification_uncertain`. Após corrigir a permissão, repita com a mesma chave. O recibo bloqueia a tentativa antes da escrita. Em outra sonda, altere a revisão da preferência após o preflight. A escrita sintética ocorre e a confirmação devolve 409 com mensagem de revisão, sem mencionar a gravação.
   **Esperado.** Explicar a recusa confirmada e permitir retry seguro após corrigir a autorização. Conservar o recibo quando a escrita puder ter ocorrido. Se a revisão mudar após o preflight, impedir a escrita quando possível e informar o efeito quando ela já tiver sido executada.
   [backend/tool_providers/composio.py:254](../../../../backend/tool_providers/composio.py#L254) · [backend/tool_preferences.py:358](../../../../backend/tool_preferences.py#L358) · [supabase/migrations/20261209155824_organization_tool_verification.sql:111](../../../../supabase/migrations/20261209155824_organization_tool_verification.sql#L111).

4. **Importante · O-029 · Canais válidos do Teams somem do catálogo.**
   **Reprodução.** No transporte do Microsoft Graph, retorne um canal com ID `@thread.tacv2` e outro com `@thread.skype`. O catálogo só devolve o primeiro. O segundo formato é usado inclusive no exemplo do canal Geral do Graph. A validação do destino em Python e SQL também o rejeita.
   **Esperado.** Listar e verificar canais autorizados nos formatos válidos do Graph. Alinhar descoberta, verificação, armazenamento e execução do agente.
   [backend/tool_providers/discovery.py:141](../../../../backend/tool_providers/discovery.py#L141) · [backend/tool_providers/destination.py:11](../../../../backend/tool_providers/destination.py#L11) · [supabase/migrations/20261209155824_organization_tool_verification.sql:25](../../../../supabase/migrations/20261209155824_organization_tool_verification.sql#L25) · [Microsoft Graph](https://learn.microsoft.com/en-us/graph/api/team-get-primarychannel?view=graph-rest-1.0).

5. **Importante · O-030 · A gravação de teste aceita lista fora da seleção do catálogo.**
   **Reprodução.** Na fixture do broker, verifique uma lista ClickUp que responde à leitura direta, sem tê-la escolhido pela hierarquia de workspace, espaço e pasta do catálogo. A verificação recebe só o ID, a gravação de teste ocorre e o recibo é salvo. A leitura direta comprova acesso à lista. O servidor carece de uma checagem da relação entre essa lista e a seleção feita no formulário. No Slack, `team_id` é opcional no esquema e a verificação do workspace depende dele.
   **Esperado.** Antes de gravar, confirmar a seleção e sua hierarquia no catálogo autorizado para aquele ator, organização, vínculo, perfil e conexão.
   [backend/tool_preferences.py:348](../../../../backend/tool_preferences.py#L348) · [backend/tool_providers/composio.py:129](../../../../backend/tool_providers/composio.py#L129) · [backend/tool_providers/composio.py:142](../../../../backend/tool_providers/composio.py#L142) · [dist/organization-tool-verification.js:228](../../../../dist/organization-tool-verification.js#L228).

## Interface e contrato dos agentes

6. **Importante · O-028 · Cursor expirado no Slack deixa a paginação sem recuperação.**
   **Reprodução.** Com cursor local ainda válido, faça a segunda página devolver `invalid_cursor` no transporte Slack. O broker classifica a resposta como destino indisponível. **Tentar novamente** repete o cursor rejeitado e a ação **Recarregar lista** só aparece quando expira o cursor local.
   **Esperado.** Mapear o erro do Slack para o estado de cursor expirado. Oferecer recarga junto ao seletor e conservar a escolha quando ela continuar disponível.
   [backend/tool_providers/composio.py:86](../../../../backend/tool_providers/composio.py#L86) · [backend/tool_providers/discovery.py:124](../../../../backend/tool_providers/discovery.py#L124) · [dist/organization-tool-verification.js:141](../../../../dist/organization-tool-verification.js#L141) · [Erros de paginação do Slack](https://docs.slack.dev/reference/methods/conversations.list/#errors).

7. **Importante · Contrato de agentes · As operações equivalentes do onboarding e os provedores nativos seguem incompletos.**
   **Verificação.** As rotas de escolha, descoberta e verificação exigem um titular autenticado. A única rota de preferências por agente consulta o estado. O executor em produção registra os adaptadores externos e inicializa o registry nativo vazio. Os testes exercitam adaptadores nativos falsos, idempotência e CAS de tarefa com adaptador compatível. Atualização condicional de Notion e ClickUp continua indisponível. O runtime confere o papel vigente e preserva organização, UUID pai e perfil sem recorrer ao perfil raiz. A mutação usa chave e auditoria, e a operação de atualização exige a revisão.
   **Esperado.** Expor operações estruturadas para as ações do onboarding que também devem ser feitas por agentes, com papel correspondente, identidade completa e auditoria. Registrar os adaptadores das trilhas irmãs para que a escolha Doers funcione pelo mesmo contrato.
   [backend/tool_preferences.py:244](../../../../backend/tool_preferences.py#L244) · [backend/tool_preferences.py:274](../../../../backend/tool_preferences.py#L274) · [backend/tool_preferences.py:288](../../../../backend/tool_preferences.py#L288) · [backend/tool_providers/runtime.py:104](../../../../backend/tool_providers/runtime.py#L104) · [backend/tool_providers/executor.py:166](../../../../backend/tool_providers/executor.py#L166) · [Contrato](../../_contrato.md).

8. **Importante · O-036 · A conferência automática compete com as consultas do agente ao Slack.**
   **Reprodução.** Deixe Integrações visível com prova Slack registrada e sem OAuth em andamento. A atualização de 15 s dispara `/status`, que chama `conversations.history` sem cache. Isso dá cerca de quatro consultas por minuto por página aberta. A documentação do Slack limita a uma por minuto as instalações comerciais abrangidas pela regra de apps fora do Marketplace. O uso dessa regra pela conta Composio depende da instalação.
   **Esperado.** Usar um sinal de autorização apropriado, consolidar as consultas por conexão e respeitar o intervalo do provedor. A tela deve distinguir limite de taxa, falha transitória e revogação.
   [dist/tenant-integrations.js:71](../../../../dist/tenant-integrations.js#L71) · [dist/tenant-integrations.js:268](../../../../dist/tenant-integrations.js#L268) · [backend/tool_providers/composio.py:142](../../../../backend/tool_providers/composio.py#L142) · [Limites do Slack](https://docs.slack.dev/reference/methods/conversations.history/#rate-limits-for-apps-outside-the-slack-marketplace).

9. **Menor · UX · Escape no título focado mantém o formulário aberto.**
   **Reprodução.** Abra **Configurar e verificar destino** com Enter e pressione Escape assim que o título **Verificar destino no Slack** receber foco. O formulário permanece aberto em 1440 e 390 px. Tab chega ao seletor. Escape em **Cancelar** fecha o formulário e devolve o foco ao botão de origem. O listener fica no `form` e o título fica fora dele.
   **Esperado.** Escape fecha o formulário fora do seletor, inclusive após a abertura e no estado de resultado, com retorno de foco à ação de origem. Durante a gravação, o botão de verificação conserva o foco como previsto.
   [dist/organization-tool-verification.js:277](../../../../dist/organization-tool-verification.js#L277) · [dist/organization-tool-verification.js:328](../../../../dist/organization-tool-verification.js#L328) · [1440 px](rodada-02/escape-no-titulo-1440.png) · [390 px](rodada-02/escape-no-titulo-390.png).

10. **Menor · UX · O destino externo carece de contexto e busca quando o catálogo cresce.**
    **Reprodução.** Abra Slack em 1440 e 390 px. A fixture devolveu **Doers Workspace** e a tela mostrou apenas o nome da organização Doers e o agente. O formulário do Slack oferece um seletor nativo e **Carregar mais**. Digitar o nome de um canal ainda fora da página carregada não o localiza. No Notion, o seletor também exibe só o nome da fonte. Após o sucesso, a mensagem identifica o serviço sem dizer qual canal ou fonte foi verificado.
    **Esperado.** Tornar a conta ou workspace externo, o destino autorizado e a gravação confirmada identificáveis. Permitir encontrar um canal pelo nome em listas extensas. A referência do Notion situa a autorização no workspace e nas páginas. O seletor de conversas do Slack permite filtrar por texto.
    [dist/organization-tool-verification.js:80](../../../../dist/organization-tool-verification.js#L80) · [dist/organization-tool-verification.js:229](../../../../dist/organization-tool-verification.js#L229) · [dist/organization-tool-verification.js:361](../../../../dist/organization-tool-verification.js#L361) · [Slack a 390 px](rodada-02/destino-slack-390.png) · [Notion a 1440 px](rodada-02/mapeamento-notion-1440.png) · [Notion](https://www.notion.com/help/add-and-manage-connections-with-the-api) · [Slack](https://docs.slack.dev/reference/block-kit/block-elements/select-menu-element/).

## Suíte e regressões

11. **Bloqueante · Três roteiros de regressão Playwright têm falhas preexistentes.**
    **Reprodução.** Rode `tests/task-pages-flow.browser.mjs` com seu servidor descartável. O roteiro aguarda o botão **+ Nova tarefa** e a ação atual se chama **Nova tarefa**. Sirva a raiz do checkout por HTTP loopback para executar `tests/office-chat-send.browser.mjs` e `tests/chat-work-inline.browser.mjs`. Os dois stubs encerram com **Unhandled fixture request** para `/provider/models`. Repeti as três falhas em uma cópia de `eb3e020` com as mesmas condições.
    **Esperado.** Atualizar os roteiros para a ação acessível atual e fornecer a resposta de catálogo de modelos por perfil. A suíte de CI local abaixo passou. Esses três roteiros adicionais continuam vermelhos no SHA da rodada e na base.
    [tests/task-pages-flow.browser.mjs:11](../../../../tests/task-pages-flow.browser.mjs#L11) · [dist/work-ui.js:441](../../../../dist/work-ui.js#L441) · [tests/office-chat-send.browser.mjs:30](../../../../tests/office-chat-send.browser.mjs#L30) · [tests/chat-work-inline.browser.mjs:34](../../../../tests/chat-work-inline.browser.mjs#L34).

## Comprovado nesta revisão

| Verificação | Resultado |
| --- | --- |
| Node 24.23.0 e jsdom 31.0.1 do lockfile | `npm ci`, os três builds, todos os checks JS/DOM do workflow, `npm run check`, `npm run check:office3d` e `scripts/check-agent-context.mjs` passaram. A execução de `node --test tests/*.test.mjs` teve 93 aprovações. |
| Python 3.12.13 | 878 descobertos, 875 passaram e 3 foram pulados. Também passaram 6 testes da fixture de estrutura e 92 de tenants. Os testes existentes cobrem tarefas, execução, aprovações, histórico, chat, idempotência e revisão. |
| SQL local | Sete migrations e seis arquivos de testes passaram no PGlite com Auth fictício, incluindo RLS, credencial de verificador restrita, claims do runtime, revisão e replay. O diff desta rodada não contém migration. |
| Playwright de onboarding | Chromium em loopback, 1440 × 900 e 390 × 844 com movimento reduzido. Convite, digitação no login, escolha com teclado, erro e retry, persistência da preferência após recarga, troca de organização para viewer e perfil nomeado sem fallback. Fluxo nominal dos quatro provedores, título/prazo/descrição do Notion, retenção da seleção ao paginar e repetir Slack, confirmação explícita, foco na gravação e resultado, reconexão e resumo histórico. |
| Dimensões e conteúdo | 560 px de largura no desktop, 350 px no mobile com 20 px em cada lado. Seletores de 44 px e texto de 16 px, sem overflow nos dois tamanhos. Um nome sintético com marcação de texto apareceu literalmente na opção, sem criar HTML. O render de campos e opções usa escape, e a suíte DOM/backend cobre o conteúdo rico existente. |

Os roteiros `workspace-pages`, `task-page-native`, `task-page-clean` e `task-deliveries-review` passaram em Chromium. Cobriram edição, vínculos, persistência após recarga, comentários, histórico, revisões, PDF de entrega e aprovação com owner e viewer. Os dois roteiros de chat passaram em desktop e mobile depois que cópias temporárias receberam apenas a resposta sintética de `/provider/models`. O envio preservou o perfil selecionado. A edição e o agendamento por agente passaram no chat do Escritório.

O catálogo e a verificação de destinos usaram respostas externas sintéticas. A API confere vínculo e perfil explícitos, exige titular em catálogo e verificação e limita o corpo dessas rotas a 16 KiB. A leitura de preferências permite owner, operator e viewer conforme RLS. O catálogo vincula cursores à conta, ator, provedor e nível, dentro do escopo da organização, vínculo e perfil. O caso de validação de seleção que ainda falta está no item 5.

No diff da rodada, os ganchos em `dist/live.js`, `dist/tenant-integrations.js` e `backend/app.py` ficaram nos pontos de integração e somam 50 linhas adicionadas e 17 removidas. Catálogo e formulário estão em módulos próprios. A inspeção não encontrou cópia de código ou adição de assets de referência. Ícones já existentes no catálogo de integrações aparecem nos cartões.

Docker está indisponível neste checkout. O sandbox bloqueou a memória compartilhada do PostgreSQL nativo. A execução escalada do teste local descartável recebeu `approval request failed`. A etapa de contêiner do CI e a concorrência entre sessões de PostgreSQL permanecem sem comprovação. As verificações desta rodada usaram fixture local e fontes públicas para as referências de produto.

VEREDITO: REPROVADO
