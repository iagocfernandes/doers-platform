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

## Persistência e fronteiras

- SQLite existente, com tabelas adicionais para metadados, catálogo e execuções.
  As colunas/linhas antigas de tarefas e históricos são preservadas.
- Projetos, tarefas, propriedades e views são privados por organização, vínculo
  operacional e usuário. Não foi introduzido compartilhamento implícito da base.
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
compartilhamento entre usuários e conversão em lote de um plano de reunião.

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
