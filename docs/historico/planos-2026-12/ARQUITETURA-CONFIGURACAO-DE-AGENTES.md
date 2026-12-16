# Cadastro de agentes com configuração padrão e Composio

## Atualização de 8 de dezembro de 2026 · expansão após o piloto do Gmail

**Regra de produto proposta.** Toda conta conectada pertence ao agente selecionado naquela organização. Um agente novo recebe um perfil Hermes próprio e pode receber sugestões de ferramentas. Começa com zero contas autorizadas. Se a mesma pessoa quiser usar a mesma conta em dois agentes, deverá autorizá-la explicitamente em cada perfil. No painel, o cabeçalho da conexão deve mostrar organização e agente antes do consentimento. O cartão deve identificar a conta de forma mascarada e distinguir autorização da disponibilidade de cada ação.

**Evidência do piloto.** Na Doers, o chat do Steve leu o assunto `piloto steve`. Para o Snoop, o backend recusou a descoberta e a execução antes de consultar o Gmail. A revisão guiada desse piloto (`5497068`) atende à busca do Gmail no perfil principal. Essa recusa demonstra isolamento para o caso exercitado. Para que o Snoop possa conectar a própria conta, é necessário resolver seu perfil e usar armazenamento próprio. A candidata multiperfil (`b6515d2`) tem esse mecanismo e ainda precisa receber as correções de busca vazia e leitura do assunto verificadas no VPS.

### Contrato obrigatório para uma integração

| Momento | Como o backend deve agir |
| --- | --- |
| Criar organização e agente | Invocar o provisionador administrativo existente para preparar o projeto Composio da organização. Retomadas reutilizam o projeto. O cadastro do agente grava o perfil e a versão do preset. A criação de uma organização no banco, sozinha, ainda não aciona esse provisionador. |
| Conectar uma conta | Resolver organização, vínculo Doers, perfil Hermes e operador pela sessão autenticada. Registrar provedor, conta remota ou referência privada de credencial, permissões, estado e versão do vínculo. Vincular a autorização pendente ao mesmo perfil e iniciador até a conclusão. Na candidata Composio há uma conta ativa por ferramenta e perfil. |
| Descobrir e executar | Oferecer apenas ações permitidas para aquele perfil, ator e canal. No despacho, resolver novamente o vínculo e validar conta, permissão para a operação e destino aplicável. Aplicar o mesmo controle ao chat, painel, API, tarefas, rotinas, eventos e subagentes com ferramentas. Um perfil desconhecido, uma ação nova sem regra ou uma conexão ausente encerram a operação antes do acesso externo. |
| Desconectar ou substituir | Bloquear novos usos daquele vínculo na Doers, invalidar descoberta em cache e revalidar ações agendadas, aprovações e sessões já abertas. Uma aprovação antiga não pode operar sobre uma conta substituta. Processar a revogação remota conforme o provedor e exibir seu estado real. |

### Cobertura por mecanismo

- **Composio.** Reutilizar o catálogo e o armazenamento por perfil para conectores hospedados. A identidade no Composio é derivada do escopo do agente. A seleção da conta para a chamada é feita no servidor. Um conector novo precisa declarar suas ações, permissões e contextos antes de aparecer como utilizável.
- **API, chave, OAuth personalizado e MCP.** Usar credencial própria do perfil e referência privada no backend. Há um caminho legado de importação MCP entre perfis que pode copiar variáveis de credencial. Para cumprir esta regra, oferecer a definição pública do conector e exigir credencial ou autorização nova no destino. Inventariar vínculos legados antes de migrar, preservando o acesso já comprovado do Steve. [Importação nativa atual](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/backend/agent_profiles.py:220)
- **Canais e eventos.** WhatsApp nativo, entrada do Slack e webhooks também precisam resolver o agente pelo vínculo registrado do canal ou da assinatura. Rotinas e subagentes só recebem as ações autorizadas para a identidade sob a qual executam. Para conectores como Supabase MCP, Notion e ClickUp, validar também o projeto, a base ou a lista permitida quando aplicável.

### Ordem de implantação e aceite

1. Unificar as correções do Gmail e o broker multiperfil na candidata. Preservar a conexão existente do Steve e verificar o caso positivo de um segundo perfil. Substituir o caminho de cópia de credenciais entre agentes.
2. Ligar a criação de organização ao provisionador idempotente. Usar a Doers como primeiro destino, com o mesmo preset parametrizado que será usado nas demais organizações.
3. Automatizar uma matriz orientada pelo catálogo. Cada novo conector ou ação deve declarar mecanismo, operações e canais suportados e fornecer um teste positivo com dado identificável. Conferir dois agentes da mesma organização com contas diferentes e uma segunda organização com nomes de agentes iguais. Só o titular do vínculo recebe o dado. Nos casos negados, verificar no adaptador que nenhuma chamada ao provedor foi executada.
4. Cobrir também agente recém-criado, troca de agente durante OAuth, revogação com sessão aberta, tarefa já enfileirada, substituição de conta e tentativa de escrita com autorização de leitura. Usar credenciais de teste e provedores simulados na integração contínua. Antes de ativar uma ação no piloto, fazer um teste real no canal em que será usada.
5. Liberar por organização, conector e ação após aceite. Um conector sem cobertura permanece indisponível para execução. Se houver regressão, desativar a ação afetada e preservar as autorizações existentes.

**Validação local desta revisão.** Na candidata `b6515d2`, passaram 152 testes selecionados de cadastro, escopo de perfis, ações por canal, ferramentas do Office, runtime de integrações, Slack, WhatsApp e Supabase MCP, além de 10 testes do provisionador. Esses testes usaram dados de teste. O aceite com contas reais de dois agentes e de uma segunda organização continua pendente.

O restante do documento registra a arquitetura da candidata e o estado anterior ao aceite real do Gmail no Steve.

**Decisão para o piloto Doers.** O operador abre **Agentes → Novo**, informa o nome e já encontra função, departamento e instruções preenchidos. Ao criar o agente, o Hermes recebe um perfil próprio. Em **Integrações**, as ferramentas indicadas aparecem primeiro. A pessoa escolhe **Conectar** para autorizar uma conta no Composio.

**Estado em 7 de dezembro de 2026.** Candidata local `fa8ce5f`, branch `codex/agent-config-presets`, sobre a revisão `446abb2` do `doers-platform`. Essa base já resolve integrações para especialistas por meio do inventário de perfis. A `main` inspecionada (`34f8bf9`) ainda restringe parte desse caminho ao perfil principal. O aceite com conta real da Doers e a publicação estão pendentes.

## 1. Arquitetura

```mermaid
flowchart LR
    UI["Doers · Agentes e Integrações"] --> API["FastAPI"]
    API --> AUTH["Supabase existente<br/>sessão, organização, vínculo e papel"]
    API -->|"criar ou reler"| CTRL["Broker de controles"]
    BIND["Configuração privada do vínculo<br/>preset ativo"] --> CTRL
    CTRL --> DB["SQLite do vínculo<br/>versões, comandos e perfis"]
    CTRL -->|"criar e confirmar"| H["Perfil Hermes"]
    API -->|"conectar ou consultar"| INT["Broker de integrações"]
    INT -->|"validar perfil"| CTRL
    INT --> STORE["SQLite de conexões<br/>conta, consentimento e idempotência"]
    INT -->|"API com chave do projeto da organização"| CP["Composio"]
    UI -->|"consentimento iniciado pela pessoa"| CP
    H -->|"ação autorizada no canal habilitado"| INT
```

- **Configuração automática.** O broker seleciona o preset pelo vínculo autenticado. Persiste a versão exata e o ID reservado do agente antes de pedir a criação ao Hermes. Uma repetição após falha recupera ambos. O cadastro do perfil exige releitura nativa da persona e confirmação da chave do perfil. [Criação e recuperação](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/backend/agent_profiles.py:596)
- **Integração sob demanda.** O broker Composio confere o perfil no registro privado e abre o armazenamento daquele escopo. Abrir a aba ou criar um agente não inicia OAuth. O consentimento ocorre no site do Composio. Ao voltar ao painel, o serviço consulta a conta e confere ID, identidade, configuração de autenticação, toolkit e estado. [Inventário e serviço por perfil](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/backend/tenant_integration_broker.py:524) · [Verificação da conta](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/backend/tenant_integrations.py:900) · [Connect Link oficial](https://docs.composio.dev/reference/api-reference/connected-accounts/postConnectedAccountsLink)
- **Acesso efetivo.** A tela distingue ferramenta sugerida, conta autorizada e ação disponível. O sistema revalida ator, conta e capacidade ao executar. Um novo perfil começa com consentimento próprio. A receita de configuração não contém contas, credenciais, memórias, históricos ou sessões de outro agente. [Execução de leitura](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/backend/tenant_integrations.py:1478)

## 2. Modelo de dados

A identidade de um agente é **organização + UUID do vínculo Doers + ID do perfil Hermes**. O nome pode mudar. O `scope` privado do cadastro é derivado do diretório autorizado e do vínculo. O escopo de conexão Composio considera também o perfil. A autenticação pública resolve o usuário a cada operação.

| Entidade | Chave e principais campos | Regra |
| --- | --- | --- |
| **Preset ativo do vínculo** | Campo privado `profile_creation_preset` com `id`, `version`, `role`, `department`, `soul` e `composio_toolkits[]` ordenados | Nova organização seleciona os valores em configuração. Sem preset, continua disponível o cadastro manual. O piloto aceita os toolkits Composio do catálogo fixo do painel. |
| **Versão de preset** | `agent_profile_preset_versions(scope, id, version, definition)`. Chave composta pelos três primeiros campos | Uma versão aceita um único conteúdo normalizado. Alterar o conteúdo exige incrementar a versão. Cada vínculo armazena a definição uma vez. |
| **Plano e comando de criação** | `agent_profile_creation_plans(scope, profile, preset_id, preset_version, initial_appearance)` e `agent_profile_commands(scope, key, digest, actor, profile, status, …)` | O comando e sua referência à versão são gravados na mesma transação antes da chamada nativa. Reutilizar a chave com outro ator ou conteúdo produz conflito. |
| **Agente** | `agent_profile_records(scope, id, metadata, managed, policy_set, updated)`. Metadados incluem resumo do preset aplicado e seu digest | A pessoa pode editar o agente depois. A origem da configuração continua consultável. O Hermes conserva a persona efetiva e o estado nativo. |
| **Conexão Composio** | Projeto por organização. Na base da candidata, uma conexão por `(escopo do perfil, toolkit)`, com conta remota, auth config e registro do ator do consentimento | O `user_id` do Composio identifica o escopo do perfil. Os tokens ficam sob custódia do Composio. A indicação de um toolkit organiza o cadastro e preserva as permissões existentes. |

**Receita de exemplo.** O arquivo reutilizável seleciona Gmail e Notion, em ordem, para um especialista de operações. Esses valores foram escolhidos para exercitar o piloto. O ponto de configuração é o objeto `profile_creation_preset` no binding privado do **broker de controles**. Apenas o projeto daquela organização fornece a chave ao **broker de integrações**. O exemplo é inativo até ser selecionado. [Receita JSON](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/backend/agent_templates/creation-preset.example.json) · [Validação da receita](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/backend/agent_profiles.py:367) · [Provisionamento de projeto Composio](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/deploy/tenants/COMPOSIO-ONBOARDING.md:5)

## 3. Contrato de API

As rotas preservam a sessão Bearer, a origem do painel e o cabeçalho `X-Doers-Client: panel`. Escritas recebem JSON. Um membro autorizado pode consultar. Criação e conexão exigem papel `owner` ou `operator`. As respostas de integração incluem organização, vínculo e perfil, permitindo ao painel descartar uma resposta atrasada após a troca de agente.

| Operação | Entrada e saída |
| --- | --- |
| `GET /api/agents/{vinculo}/profiles?organization_id={org}` | Retorna a lista, `revision` e `default_creation_preset`. Valor nulo indica fluxo manual. Cada perfil criado com preset traz `creation_preset` com ID, versão, digest e ferramentas indicadas. |
| `POST /api/agents/{vinculo}/profiles?organization_id={org}` | Com preset, exige `name`, a `revision` do GET e `idempotency_key` UUID. Aceita os campos existentes de personalização. Campos de função, departamento e persona omitidos ou vazios recebem os padrões. Valores explícitos válidos têm precedência. Retorna **200**, `created_profile_id` e a lista atualizada. |
| `GET /api/agents/{vinculo}/integrations?organization_id={org}&profile_id={perfil}` | Retorna estados observados das integrações. A interface cruza os IDs com a lista ordenada do preset daquele perfil. A disponibilidade de ações continua vindo do broker. |
| `POST /api/agents/{vinculo}/integrations/{toolkit}/connect` | Mesma query de escopo. Corpo `{"idempotency_key":"<UUID>"}`. Retorna o estado e, quando aplicável, o link de consentimento para o iniciador. O backend usa `POST /api/v3.1/connected_accounts/link` do Composio. |
| `GET /api/agents/{vinculo}/integrations/{toolkit}` e `POST …/{toolkit}/disconnect` | Mesma query. O GET relê o estado. O POST recebe nova chave de idempotência e devolve o resultado observado da desconexão. A interface só informa revogação no provedor quando confirmada por ele. |

**Exemplo de criação.** O cliente obtém a revisão na abertura do editor, gera um UUID para esta tentativa e envia o corpo abaixo. Em caso de resposta perdida, repete o mesmo corpo com a mesma chave.

```json
{
  "name": "Especialista de operações",
  "revision": "<revisão de 64 caracteres devolvida pelo GET>",
  "idempotency_key": "1e1465dc-6719-4860-a40f-f00cb892e6eb"
}
```

O `created_profile_id` identifica o perfil a selecionar, inclusive se duas pessoas criarem agentes ao mesmo tempo. O campo legado `integrations` do cadastro mantém o contrato de referências MCP. O campo `composio_toolkits` pertence ao preset do servidor. Valores de credenciais, IDs de conta e URLs escolhidas pelo navegador ficam fora do contrato de criação. [Rota pública](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/backend/app.py:354) · [Contrato do Composio sobre contas e autorizações](https://docs.composio.dev/docs/auth-configuration/connected-accounts)

| Resposta | Tratamento no app |
| --- | --- |
| **400 / 401** | Corrigir dados inválidos ou renovar a sessão, conforme o código. |
| **403 / 404** | Informar permissão insuficiente ou recurso indisponível naquele escopo. Encerrar a operação no perfil solicitado. |
| **409** | Com revisão desatualizada, reler a lista. Com chave reutilizada para outro conteúdo, tratar como outra operação. Respeitar os limites existentes de 10 perfis visíveis e 32 registrados por vínculo. |
| **503** | Exibir a etapa indisponível. Recuperar a criação com a chave original ou reconciliar a autorização no broker. Uma falha externa conserva o perfil e o histórico. |

## 4. Implementação e validação Doers

**Implementação local.** A candidata acrescenta o preset ao broker existente, fixa a sua versão na transação de criação e expõe a configuração ao editor. O painel destaca e ordena as ferramentas indicadas na aba do especialista. O consentimento usa o cliente REST do Composio existente e o registro dinâmico de perfis. Para o piloto, o serviço de integrações precisa consultar esse registro por socket, usar a chave do projeto correto e oferecer uma ação de leitura verificável para o toolkit escolhido.

| Ensaio executado | Resultado |
| --- | --- |
| Backend completo, Python 3.12 | **1.272 passaram, 12 foram pulados, 0 falharam**. Onze dependem de fontes ou dependências nativas do Hermes e um depende de credenciais de processo em sockets Linux. |
| Interface em Node 24 | **132 passaram, 0 falharam** na suíte `tests/*.test.mjs`. Passaram também as verificações do editor, integrações por tenant, contexto do agente, sintaxe e Office 3D. |
| Provisionamento de projeto Composio | **10 passaram** com transporte simulado, incluindo isolamento, reaplicação e resposta perdida. |
| Fluxo do preset em duas organizações sintéticas | A suíte exercitou a API real do app, os dois brokers e SQLite. Verificou criação concorrente, retomada depois de trocar o preset, consentimento simulado, leitura pelo especialista, revogação e ausência da conta na segunda organização. |
| Chrome com app em loopback | O formulário abriu preenchido. Informar só o nome criou o especialista. A aba correta mostrou Gmail e Notion primeiro. **Conectar** iniciou o consentimento para o ID recém-criado. Auth, Hermes e Composio usaram respostas de teste. |

Os ensaios do preset usaram a receita JSON fornecida. Os testes específicos fazem parte da suíte de backend. [Percurso reproduzível](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/backend/test_agent_creation_presets.py:158) · [Verificação no DOM](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/scripts/check-tenant-integrations.mjs)

**Aceite que falta dentro da Doers.** O responsável pelo piloto registra o SHA da candidata, a versão do Hermes, o vínculo, o toolkit e o resultado de cada etapa. O ciclo real termina quando os quatro itens abaixo passam no mesmo ambiente de homologação.

1. **Preparar e comparar.** Carregar o preset apenas no vínculo de homologação da Doers. Executar os testes nativos pendentes no Linux com o Hermes compatível. Registrar as contas e o estado de um agente existente para conferir a preservação.
2. **Criar na interface.** Criar um especialista informando só o nome. Reabrir o app e conferir perfil, persona, versão do preset e ordem dos conectores. Repetir a mesma solicitação e obter o mesmo ID.
3. **Autorizar e usar.** O titular autoriza uma conta de teste em um toolkit da receita. Confirmar uma leitura inofensiva com resultado conhecido, iniciada pelo especialista em um canal habilitado. Verificar a ausência desse acesso no segundo perfil.
4. **Revogar e recuperar.** Revogar a conexão de teste, repetir a leitura e observar a recusa. Testar expiração ou cancelamento e uma falha de rede. Conferir novamente o agente que já existia e registrar os resultados sem dados de conta ou links de consentimento.

**Critério de liberação.** OAuth real, leitura efetiva, revogação, isolamento e regressão do fluxo anterior precisam passar na Doers. Até esse aceite, a candidata permanece local. Depois, expandir um vínculo por vez. Para interromper o piloto, retirar o preset ativo e recarregar o broker em janela controlada. Novos cadastros voltam ao fluxo manual. Perfis já criados conservam sua versão. A eventual revogação da conta de teste é uma operação separada.

## 5. Replicação e uso de subagentes

1. **Selecionar a receita.** Reutilizar o JSON ou criar nova versão para mudar função, instruções e ordem dos toolkits. No piloto, as sugestões vêm do catálogo fixo do painel. Outros conectores continuam disponíveis pelo catálogo dinâmico de integrações. Para promover um deles a sugestão padrão, ampliar o catálogo validado e repetir o ensaio.
2. **Preparar a organização de destino.** Usar seus UUIDs para configurar vínculo, runtime Hermes, sockets e projeto Composio próprios. Rodar a verificação do provisionador em modo de simulação. A configuração privada de autenticação pode referenciar os auth configs do projeto de destino. [Procedimento do provisionador](/Users/iagoamorim/.codex/worktrees/agent-config-presets/doers-platform/deploy/tenants/COMPOSIO-ONBOARDING.md:30)
3. **Homologar um agente.** Repetir a matriz de criação, conexão, leitura, revogação e recuperação. Usar conta de teste da nova organização e comparar com o tenant anterior. Critério de isolamento: zero contas, históricos ou ações atribuídos ao outro tenant.
4. **Ampliar após o aceite.** Registrar versão da receita, SHA dos componentes e resultado por vínculo. Acompanhar criações concluídas, conflitos, autorizações pendentes e leituras verificadas. Atualizações de preset afetam os cadastros futuros. Migração de agentes existentes exige decisão explícita.

**Trabalho paralelo utilizado.** Três subagentes analisaram separadamente cadastro e persistência, contrato Composio e homologação pela interface. A coordenação implementou a candidata e executou os testes. A delegação ocorreu durante a engenharia. Criar agentes ou ordenar integrações em produção usa código determinístico e exige **zero chamadas a modelo**. Para outra organização, fornecer aos analistas o SHA, a diferença da receita e o teste que divergiu. O consumo de tokens das análises não foi medido.
