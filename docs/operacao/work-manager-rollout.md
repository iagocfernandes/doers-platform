# Trabalho: projetos, tarefas e execução agendada

## Uso

Em **Trabalho**, crie projetos e vincule tarefas. Cada tarefa tem briefing,
entrega esperada, responsável, situação, prioridade e prazo. Propriedades
personalizadas aceitam texto, número, seleção, múltipla seleção, data e checkbox.
As visualizações Tabela, Quadro e Calendário mostram os mesmos registros.
Filtros, ordenação e colunas podem ser guardados como uma visualização nomeada.

**Prazo de entrega** organiza o calendário; **Executar em** define quando o
servidor pode começar o trabalho. As datas do formulário usam São Paulo.
Preencher a data não agenda: use **Agendar execução**. **Executar agora** faz
uma solicitação imediata. A tarefa é salva antes da solicitação; falha no segundo
passo mantém a tarefa, o rascunho e a chave da solicitação para repetição segura.

O agendamento é único. O servidor continua trabalhando com o navegador fechado.
Se o agente estiver ocupado ou seu perfil não puder ser confirmado, a tarefa
aguarda e mostra o motivo. Após uma indisponibilidade do servidor, os agendamentos
vencidos são retomados; o horário não é garantia de início ou entrega exatos.
A prioridade é uma propriedade de organização, sem interromper execuções atuais.

O agente recebe uma cópia aprovada do título, briefing e entrega esperada. Alterar
essas instruções ou o responsável exige encerrar/cancelar a execução ativa. Uma
execução ainda pendente pode ser reagendada; a aprovação anterior é substituída.
O resultado devolvido entra em **Para revisar**; conclusão humana da tarefa fica
separada de término do processamento. **Ver execução e resultado** abre a conversa
com atividade, eventuais aprovações e resposta do agente.

## Trabalho pelo chat · 16/11/2026

Pedidos imediatos recebem a entrega na própria conversa, sem cadastro prévio.
Pedidos explícitos de registrar, delegar ou agendar autorizam a ação pelo chat:
o servidor persiste a tarefa completa e devolve um cartão com responsável,
briefing, entrega, prazo e estado. O cartão permite editar, executar, agendar,
reagendar ou cancelar sem abrir a página da tarefa. Pessoas recebem registros;
somente agentes podem receber execução. Os controles de execução também ficam
no topo da página da tarefa, separados do prazo de entrega.

`work-action` é processado no término do run com a autoridade do ator e o
diretório validado no envio HTTP. O body público não fornece essa autoridade.
Registro e execução são atômicos; a identidade do run evita duplicação após
repetição ou reinício. Entrega já feita pelo mesmo perfil é vinculada ao
registro e fica para revisão, sem iniciar outra execução. Atualizações por
chat são PATCH sobre IDs e revisões fornecidos pelo servidor naquele turno.
GET e polling apenas consultam. `work-task` antigo continua como rascunho.

Horário ambíguo exige esclarecimento; prazo sozinho não agenda. O cartão
confirma o estado persistido e apresenta falhas. Uma execução terminada não
comprova, por si, a qualidade semântica da entrega nem um envio externo.

## Persistência e fronteiras

- SQLite existente, com tabelas adicionais para metadados, catálogo e execuções.
  As colunas/linhas antigas de tarefas e históricos são preservadas.
- Projetos, tarefas, propriedades e views são compartilhados por organização e
  vínculo operacional, conforme a escolha explícita do titular em 15/11. O autor
  original é preservado. Conversas e sessões de execução mantêm sua identidade privada.
- Escritas HTTP exigem sessão, organização, papel owner/operator e mesma origem.
  O navegador nunca recebe chave Hermes nem escolhe caminhos ou comandos.
- Execução reutiliza `office_runs`, perfil exato e chave `office:<run_id>`;
  reserva da tarefa e criação do run são atômicas. Não há segundo cron Hermes.
- A autorização é registrada ao agendar; a autoridade de perfis é consultada
  novamente na admissão. Remover/ocultar uma pessoa no catálogo não é cancelar
  seu trabalho; use Cancelar execução para interromper um agendamento.
- Resultado da reunião de origem permanece origem; evidência da nova execução
  fica em `item.execution.evidence`. Entrega externa não é declarada verificada.
- Retentativa de admissão incerta respeita a janela de recuperação existente de
  12 horas. Resultado desconhecido não dispara uma segunda execução automática.

Não incluídos nesta versão: recorrência, fórmulas, dependências entre tarefas,
conversão em lote de um plano de reunião.

## Validação e publicação

As suítes Python cobrem isolamento, conflitos, idempotência, migração aditiva,
tipos, paginação, duas pontes concorrentes, reinício, cancelamento e recuperação.
Os testes DOM cobrem as três views, propriedades, persistência de filtros,
rascunhos e respostas perdidas. O fluxo HTTP real foi exercitado em fixture
SQLite, incluindo criar projeto/propriedade/tarefa, agendar, reabrir e cancelar.

Publicar exige atualizar painel e reiniciar **doers-office** de forma coerente.
Drene novas entradas e confira ausência de runs ativos antes da parada. Faça
backup SQLite; preserve o banco em rollback de código. Gateway, controles e
provedores não precisam ser reiniciados. O CI valida; não publica sozinho.

## Propriedades, quadro e colaboração · 15/11

A tabela e os cartões permitem editar propriedades sem abrir a página. Seletores
contextuais oferecem busca, seleção múltipla e edição de valores tipados. Na página,
as propriedades continuam como rascunho até Salvar; na tabela/quadro, a escolha salva
diretamente com revisão e chave de idempotência. O calendário de data/hora usa Brasília.

O quadro permite arrastar a partir de qualquer ponto do cartão com mouse/toque.
Um clique sem movimento continua abrindo a tarefa ou o seletor da propriedade. Pelo teclado, Espaço
inicia, setas escolhem coluna, Enter confirma e Escape cancela. Concluir exige resultado.
Atualizações visíveis são consultadas periodicamente; conflitos não repetem a escrita
com uma revisão nova. Um rascunho humano permanece intacto durante alterações da IA.

O Steve pode propor abrir uma tarefa conhecida ou alterar propriedades permitidas
com `work_open` / `work_update`. Aplicar sugestão usa o mesmo caminho de atualização
da tela. IDs, revisão, autorização e catálogo vêm do contexto verificado; descrição
e documento usam o editor da página. Este protocolo não fornece ferramentas autônomas
de alteração a toda sessão de agente.

Membros owner/operator podem alterar os registros compartilhados; viewer lê.
O responsável humano usa assignee_user_id e pode ser qualquer membro ativo da
organização. Minhas tarefas considera essa atribuição, com fallback ao criador no
legado. Agentes usam assignee_profile_id e o perfil exato do catálogo. Aprovações
de execução registram o membro que as emitiu; cancelamentos preservam a identidade
original do run. Compartilhar trabalho não concede acesso às conversas privadas de
outro membro. Alterações geram auditoria de autor, ação e revisão sem copiar transcrições.

A revisão do Notion usou o schema da base Tasks e suas views pelo conector. A tentativa
REA de observar a interface nativa encontrou indisponibilidade de acessibilidade/captura;
cliques e arraste no Notion não foram observados ao vivo. Nenhum dado do Notion foi alterado.

Testes adicionais: `scripts/check-work-inline-concurrency.mjs`,
`scripts/check-panel-assistant-work-actions.mjs`, `backend/test_shared_work.py` e
os testes Chromium `tests/work-property-interactions.browser.mjs`,
`tests/work-board-drag.browser.mjs`, `tests/work-property-picker.browser.mjs`.

## Responsáveis da organização

O seletor agrupa Pessoas e Agentes. Nomes de pessoas vêm da RPC
organization_work_members, consultada com o JWT do membro e paginada. A lista
retorna somente IDs, nomes de exibição e papel, sem e-mail completo. A atribuição
humana é validada novamente no servidor antes da mutação, incluindo repetição
com chave de idempotência. Uma lista enviada no corpo não é autoridade.

Transferir responsabilidade não transfere autoria, conversa, aprovações ou sessões
de agente. Execução ativa impede mudar responsável; executar uma tarefa exige
um agente escolhido. O catálogo e o alvo respeitam organização e binding.
