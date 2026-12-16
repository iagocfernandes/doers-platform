# Hermes como backend operacional do Doers

**Comece pela aba Rotinas no Steve e em um especialista da mesma organização.** Compare cada lista com o cron nativo do respectivo perfil e pause uma rotina de teste. A pausa precisa aparecer no Hermes, persistir ao reabrir o app e afetar somente o agente escolhido.

O Doers já usa o Hermes. A migração consiste em completar a cobertura dos recursos nativos e tornar cada ação verificável pela interface. Toda a mudança cabe no painel, na API e nos serviços privados existentes. Supabase continua responsável pelo acesso à plataforma, e o Office conserva os dados de trabalho dos usuários.

## 1. Arquitetura atual

**Base da análise em 7 de dezembro de 2026.** A pasta `Projects/doers-app` estava vazia. A captura fornecida coincide com a navegação do `doers-platform`. Conferi a `main` no GitHub (`34f8bf9`), a linha operacional `6a3f193` e as revisões locais indicadas abaixo. O registro de 27/11 identifica o painel `284ca5e` e um pacote Hermes com alterações próprias. São referências históricas distintas. A versão em execução em 07/12 permanece por confirmar. [Main no GitHub](https://github.com/iagocfernandes/doers-platform/commit/34f8bf96937ba7b2c109af7f25fccd6d108a5a56) · [Navegação no código](/Users/iagoamorim/Projects/doers/30_operations/doers-gustavo-kickoff/dist/index.html:25) · [Registro do painel](/Users/iagoamorim/Projects/doers/30_operations/plano-operacional-plataforma.md:133) · [Registro do pacote Hermes](/Users/iagoamorim/Projects/doers/30_operations/plano-operacional-plataforma.md:164)

O diagrama abaixo reconstrói o caminho do painel a partir do código e da documentação de implantação. O diagrama de sequência encontrado para a demo de setembro descreve um experimento separado com Codex App Server. [Arquitetura da plataforma](/Users/iagoamorim/Projects/doers/30_operations/doers-work-manager/CONTINUE-WITH-STEVE.md:24) · [Diagrama da demo](/Users/iagoamorim/Projects/doers/07_outputs-review/doers-experience-demo-v01/ARCHITECTURE.md:22)

```mermaid
flowchart LR
    UI["Painel Doers"] --> API["API FastAPI do Doers"]
    API --> AUTH["Supabase existente<br/>sessão, organização, vínculo e papel"]
    API -->|"socket privado"| CTRL["Broker de controles"]
    API -->|"socket privado"| OFFICE["Ponte Office"]
    CTRL -->|"operação no perfil autorizado"| H["Hermes<br/>perfil do agente"]
    OFFICE -->|"API nativa em loopback"| H
    OFFICE --> DB["SQLite Office<br/>trabalho, fila e histórico"]
```

| Quem responde pelo dado | O que o painel pode afirmar |
| --- | --- |
| **Supabase e API Doers** | A pessoa pertence à organização e pode acessar o vínculo. Um vínculo pode conter vários perfis Hermes. O agente selecionado corresponde a **organização + UUID do vínculo + ID do perfil**. Conversas privadas também dependem do usuário autenticado. |
| **Hermes** | Rotinas nativas, skills reconhecidas, memória do perfil, execuções e sinais do gateway. Cada observação tem alcance próprio. Um sinal recente do agendador confirma atividade daquele componente. |
| **Doers e Office** | Tarefas, projetos, conversas do produto, fila, autorizações da plataforma e registros de comandos. Uma tarefa criada pode aguardar execução. A interface deve ligar seu identificador ao resultado nativo quando houver. |

O navegador já envia o UUID do vínculo e o seletor de perfil. A FastAPI verifica o acesso antes de usar a conexão privada configurada no servidor. O modo local de leitura e a demonstração com dados fictícios têm entradas próprias. Preservar ambos para os usos existentes. [Resolução de identidade](/Users/iagoamorim/Projects/doers/30_operations/doers-gustavo-kickoff/dist/agent-context.js:1) · [Autorização da API](/Users/iagoamorim/Projects/doers/30_operations/doers-gustavo-kickoff/backend/app.py:159) · [Modos do painel](/Users/iagoamorim/Projects/doers/07_outputs-review/painel-steve-prototipo-v01/PLATFORM-PLAN.md:17)

**Duas lacunas condicionam a migração.** Na `main`, o leitor de Processos declara cobertura limitada às skills do diretório do perfil. Na linha operacional examinada, o WhatsApp também tem tabela e agendador próprios para lembretes. A revisão local `446abb2` já exercita inventário ampliado, memória em nova sessão e histórico de rotinas. A documentação oficial descreve perfis e cron do Hermes. O suporte efetivo precisa ser medido na combinação de versão, patches e canal instalada para cada agente. [Leitor da main](https://github.com/iagocfernandes/doers-platform/blob/34f8bf96937ba7b2c109af7f25fccd6d108a5a56/backend/processes.py#L115) · [Agendador do WhatsApp](/Users/iagoamorim/Projects/doers/30_operations/doers-gustavo-kickoff/backend/whatsapp_access_broker.py:902) · [Revisão local](/Users/iagoamorim/Projects/doers/30_operations/plano-operacional-plataforma.md:119) · [Perfis no Hermes](https://hermesagent.com/docs/user-guide/profiles) · [Cron no Hermes](https://hermesagent.com/docs/user-guide/features/cron)

## 2. Estratégia de migração

| Etapa | Trabalho | Critério para avançar |
| --- | --- | --- |
| **1 · Identificar a instalação** | Registrar versão do painel, broker, ponte Office e Hermes com patches. Levantar as operações habilitadas para Steve e para um especialista. Registrar o comportamento atual de login, seleção do agente, chat, Office e canais. | Cada operação tem perfil, versão, responsável pelo dado e evidência classificada como **local**, **publicada** ou **verificada na instalação**. |
| **2 · Comparar em leitura** | Usar as rotas existentes e comparar o que a tela mostra com a consulta nativa independente, no mesmo perfil e canal. Percorrer todas as páginas. Incluir skill externa ou desativada, rotina pausada e item criado fora do Doers. | Zero IDs faltantes, extras ou atribuídos a outro perfil no inventário autorizado. Estados e horários coincidem. Fontes indisponíveis aparecem como tal. |
| **3 · Liberar escritas por capacidade** | Começar com pausa e retomada. Depois liberar, por perfil, alterações de agenda, memória, canais e integrações que tiverem suporte demonstrado. Para cada ação, testar painel → Hermes e Hermes → painel. | A alteração persiste após recarga. Conflito entre operadores, permissão revogada e resposta perdida têm resultado verificável. O especialista mantém o próprio estado ao alternar com Steve. |
| **4 · Transferir os lembretes legados** | Onde coexistirem duas agendas, mapear ID antigo ↔ ID Hermes por perfil, destino, fuso e próxima ocorrência. Preparar o cron pausado, impedir novos disparos no legado e reconciliar os já iniciados. Só então transferir o disparo para o Hermes. | Uma ocorrência de teste gera uma única entrega ao destino previsto, inclusive após reinício ou repetição. Recibo ausente ou destino ambíguo mantém o item pendente de conciliação. |
| **5 · Expandir por vínculo** | Homologar os dois perfis da Doers antes de habilitar outra organização. Repetir login, edição do agente, conversa, tarefa, reunião, aprovação, interrupção, abertura do histórico e uso do canal já conectado. | Dados, permissões e histórico preservados. Cada novo vínculo passa pelo mesmo teste de isolamento e pela matriz das seis áreas. |

**Reversão.** Se a leitura divergir ou a confirmação falhar, suspender a escrita daquela operação. A última leitura confiável pode ser exibida com horário visível enquanto o perfil e a autorização continuarem válidos. Antes da transferência do cron, o legado pode retomar após reconciliar ocorrências em andamento. Depois da transferência, manter uma única agenda autorizada a disparar. Qualquer retorno ao legado exige pausar o cron e reconciliar seus recibos primeiro. O ensaio de recuperação deve usar o mapeamento persistido. [Teste de transferência](/Users/iagoamorim/Projects/doers/.local/revisao-rodada-2/backend/test_routine_cutover_fixture.py:240) · [Teste de restauração](/Users/iagoamorim/Projects/doers/.local/revisao-rodada-2/backend/test_routine_fence_restore.py:30)

## 3. Controle e verificação de cada agente

| Área da captura | Controle no app | Prova de funcionamento |
| --- | --- | --- |
| **Visão geral** | Exibir o perfil ativo, a hora da consulta, contagens de rotinas e o último sinal do agendador. Vincular execuções e incidentes ao registro de origem quando disponíveis. | As contagens batem com Rotinas. Se a fonte parar de responder, a interface mostra a última observação ou “Sem confirmação”. Ao trocar de agente, descarta a resposta atrasada do anterior. |
| **Rotinas** | Consultar agenda, fuso, próxima execução e destino. Pausar, retomar e editar quando permitido. Habilitar criação após confirmar suporte no perfil. | Criar uma rotina de teste por um caminho nativo, editá-la no painel e conferir o mesmo ID no Hermes. Indicar separadamente agendamento, execução, aceitação pelo canal e entrega comprovada. |
| **Processos** | Listar as skills que o Hermes resolve para o perfil, com origem, ativação e restrição por canal quando informadas. Manter detalhes sob demanda. A edição exige capacidade nativa própria. | A lista completa coincide com a resolução do Hermes, incluindo fontes externas permitidas. Exercitar uma skill de teste no agente e canal em que ela aparece como disponível. |
| **Memória** | Ler e editar entradas existentes de memória e preferências. Indicar onde a mudança passa a valer e preservar o rascunho em caso de conflito. | A releitura confirma a alteração. Em nova conversa, verificar que o Hermes carregou o valor de teste e que ele permanece ausente no segundo perfil. |
| **Integrações** | Mostrar conta, autorização e ações disponíveis para o agente naquele canal. Expor conexão, verificação e revogação segundo as permissões. | Com uma conta já autorizada, executar uma leitura inofensiva, confirmar a conta usada e revogar. Na próxima tentativa, o mesmo agente perde o acesso. Escritas sensíveis passam pela aprovação existente. |
| **Canais** | Exibir a sessão observada pelo gateway e o estado do pareamento. Autorizar ou revogar contatos e grupos quando o titular e o canal tiverem essa capacidade. | Em um canal de teste, associar o QR à tentativa e ao perfil corretos, conferir a sessão após reabrir e verificar o efeito da autorização e revogação. Preservar a sessão anterior em cancelamento ou expiração quando recuperável. |

**Exemplo de ponta a ponta — pausar uma rotina do especialista**

1. **Selecionar.** A tela carrega a rotina com `GET /api/agents/{vínculo}/routines`, passando `organization_id` e `profile_id`. O servidor confere sessão, organização, vínculo e perfil autorizado. Um perfil inválido deve encerrar a consulta sem recorrer ao Steve.
2. **Solicitar.** Ao clicar em **Pausar**, mostrar “Pausando…” e enviar `PATCH /api/agents/{vínculo}/routines/{job_id}` com o mesmo escopo, `enabled=false`, a revisão lida e uma chave de idempotência. O servidor revalida papel e capacidade. Quem possui acesso de leitura continua podendo consultar o estado.
3. **Confirmar.** O broker compara a revisão, executa a operação nativa e relê o mesmo ID no mesmo perfil. A tela mostra “Pausada” após a confirmação. Nos registros de auditoria, guardar ator, escopo, operação, revisão e resultado, preservando o conteúdo privado.
4. **Recuperar.** Se a revisão mudou, recarregar e mostrar o conflito. Se a resposta se perdeu, consultar o estado do comando e a rotina antes de repetir com a mesma chave. Uma pausa confirmada vale para os próximos disparos. A execução já em andamento tem estado próprio.

Aplicar esse padrão no painel e nas ações iniciadas pelo agente. Manter o nome do agente junto ao comando, mensagens de estado legíveis por teclado e leitor de tela, e feedback equivalente com movimento reduzido. Em homologação, incluir um leitor, um operador autorizado, um usuário revogado e um vínculo de outra organização. A separação lógica de perfis no Hermes exige também verificar a fronteira do runtime antes de compartilhar infraestrutura entre clientes. [Contrato do broker](/Users/iagoamorim/Projects/doers/30_operations/doers-gustavo-kickoff/backend/broker.py:273) · [Escopo dos perfis e canais](/Users/iagoamorim/Projects/doers/30_operations/doers-work-manager/CONTINUE-WITH-STEVE.md:40) · [Fluxo do painel](/Users/iagoamorim/Projects/doers/30_operations/doers-frente-d-notion-gestor/dist/live.js:978)

**Validação feita para este plano.** Executei 19 testes na revisão local `446abb2`. Passaram os 8 de navegação e memória no DOM e os 11 do modelo de transferência e recuperação de rotinas. Os testes usam dados simulados. O modelo de transferência pressupõe controle de disparos em andamento e deduplicação no destino. Esses mecanismos ainda precisam ser demonstrados no transporte instalado. [Testes da interface](/Users/iagoamorim/Projects/doers/.local/revisao-rodada-2/tests/memory-state.dom.test.mjs:14) · [Premissas do modelo](/Users/iagoamorim/Projects/doers/.local/revisao-rodada-2/backend/test_routine_cutover_fixture.py:1)

## 4. Uso de subagentes nas análises paralelas

| Frente executada | Escopo | Entrega para a decisão |
| --- | --- | --- |
| **Arquitetura Doers** | Rastrear rotas, persistência e diagramas. | Separação entre identidade, trabalho do Office e recursos Hermes. Localização da segunda agenda. |
| **Contrato Hermes** | Comparar documentação, versão, patches e evidência da instalação. | Operações por perfil, limites por canal e capacidades que precisam de homologação. |
| **Interface por agente** | Rastrear as seis áreas da captura até controles, chamadas e testes. | Diferenças entre dados reais e demo, critérios de isolamento e confirmação visível. |

As três frentes trabalharam em paralelo, somente em análise e com contexto próprio. As duas investigações de arquitetura usaram `gpt-6-astra` com esforço alto. O rastreamento da interface usou `gpt-5.6-luna` com esforço alto. A coordenação conferiu referências, executou os testes selecionados e consolidou o documento. Nas próximas rodadas, reabrir apenas a frente afetada por uma mudança de versão ou por uma divergência.

## 5. Otimização de tokens

1. **Enviar um recorte por frente.** Usar objetivo, SHA, caminhos relevantes e critério de aceite. Pedir até cinco achados com arquivo, linha, nível de evidência e uma pendência. Referenciar o código pelo caminho.
2. **Comparar inventários em código.** Calcular diferenças de IDs e estados de forma determinística. Entregar ao modelo contagens, divergências e exemplos anonimizados. Consultar detalhes de skills, memória ou evento somente quando explicarem uma divergência. A navegação comum do painel pode usar leituras estruturadas com zero chamadas a modelo.
3. **Reusar por versão.** Guardar a matriz de evidências da análise junto do SHA, pacote Hermes e canal. Em uma nova rodada, enviar o diff e os critérios afetados. Uma mudança do broker reabre os testes de escrita que passam por ele.
4. **Medir o custo do resultado aceito.** Somar tokens de entrada e saída da coordenação e dos subagentes, incluindo reanálises. Dividir pelo número de operações com evidência aceita e registrar retrabalho. Usar a primeira rodada instrumentada como referência para comparar as seguintes com a mesma cobertura. O consumo desta análise não foi medido.
