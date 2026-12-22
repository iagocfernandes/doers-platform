# Trabalho compartilhado pela organização

O titular autorizou explicitamente tarefas e projetos compartilhados entre os membros da organização, respeitando permissões. O gestor passa a reunir os registros de todos os membros dentro do mesmo vínculo operacional autorizado. Organização e vínculo continuam sendo fronteiras; perfis Hermes e provedores mantêm sua identidade completa.

A API verifica a sessão e a associação ativa em cada acesso. Owner/operator podem criar e editar trabalho, configurar os catálogos e aprovar/cancelar execuções; viewer pode consultar. As permissões vêm do cadastro autorizado, nunca de campos enviados pelo navegador ou de user_metadata. O broker privado recebe o ator autenticado do painel; não é uma API pública de autorização por UUID.

## Dados existentes e atribuição

Não há reescrita, remoção ou transferência de registros. A coluna actor existente continua sendo o criador e é publicada como creator_id. Metadados, documentos, relações entre tarefas, projetos e execuções antigas permanecem nos mesmos IDs. A mudança de leitura torna os registros antigos acessíveis aos membros autorizados desse espaço. Tarefas legadas sem agente permanecem atribuídas ao criador. O campo assignee_user_id permite atribuir uma pessoa ativa da organização; assignee_profile_id identifica um agente. Os campos são exclusivos, e a escolha limpa a atribuição anterior. A tabela aditiva office_work_assignees preserva a coluna actor do criador.

As novas tabelas e índices são aditivos. office_work_audit registra o solicitante, entidade, ação e revisão das novas alterações e aprovações, sem copiar texto da tarefa ou conversas. Alterações antigas não ganham autoria inventada. Idempotência continua separada por solicitante; conflitos de revisão não são repetidos com uma revisão diferente.

As cotas de criação passam a valer para a base compartilhada. Um legado combinado acima da cota continua legível e editável; paginação não para em 500 tarefas. Catálogos que já excedem o orçamento podem receber alterações que não aumentem o excesso. Catálogos são paginados por quantidade e orçamento de bytes. O snapshot inicial mantém os arrays e indica catalog_pagination; cada endpoint de coleção aceita limit/offset e devolve somente aquela coleção. O painel termina de carregar todas as páginas antes de usar o catálogo. A fronteira de 2 MB do protocolo privado continua existindo; não houve remoção de limites de mensagem.

## Conversas e execução

Compartilhar uma tarefa não compartilha suas conversas privadas de origem. Para outro membro, conversation_id/result_id privados e links/run IDs da conversa de execução são omitidos. O resultado explicitamente registrado na tarefa é compartilhado; mensagens, atividade, histórico e aprovações da conversa continuam sujeitos ao ator original. Alterar propriedades da tarefa preserva os links existentes sem exigir acesso à conversa original. Uma nova origem só pode ser anexada por quem possui aquela conversa.

Execuções existentes mantêm o ator que as aprovou e o perfil exato. Uma nova aprovação pertence ao solicitante autenticado, inclusive quando a tarefa foi criada por outro membro. Reagendar uma aprovação pendente preserva a anterior como superseded. Cancelamento autorizado por um colega registra esse colega na auditoria e usa a identidade original do run ao pedir a interrupção ao Hermes. Não troca sessões, chaves nativas nem o proprietário do histórico. Erros privados desconhecidos são apresentados genericamente aos outros membros.

A associação e o papel são verificados ao aprovar e de novo antes de o trabalho começar, quando a [reconferência de acesso](../operacao/reconferencia-de-acesso.md) está ligada na instalação. Se quem aprovou foi removido ou passou a visualizador, a execução não começa: a tarefa volta para "Aguardando" com o motivo visível, e outra pessoa autorizada pode aprová-la de novo. Devolver o acesso não reativa a aprovação antiga. Trabalho que já chegou ao agente não é interrompido pela revogação; use cancelar execução. Sem a reconferência ligada, a revogação não impede trabalho já aprovado.

## Validação e publicação

Os testes locais exercitam HTTP com Supabase Auth/catálogo simulados e SQLite real: owner/operator/viewer, associação revogada, isolamento de organização/vínculo, origens privadas, hierarquia, propriedade tipada, idempotência, legado acima da cota, 840 registros de catálogos legados lidos através do socket privado real (incluindo coleção acima de 2 MB) e recuperação/cancelamento com ator original.

Publicação exige painel e ponte Office coerentes, drenagem e verificação dos runs existentes, backup e procedimento de deploy autorizado. Nada nesta mudança publica código nem altera bancos de produção. Rollback de código preserva as tabelas, mas a versão antiga voltaria a filtrar por criador e ocultaria tarefas de outros membros da interface; os dados continuariam presentes.
