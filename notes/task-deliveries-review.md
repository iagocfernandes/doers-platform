# Entregas e revisão na própria tarefa

O resultado de uma execução concluída aparece em **Entregas**, antes do briefing,
com arquivos, prévia de PDF/imagens, download e histórico de versões. Comentários
sem menção apenas registram feedback. Selecionar um agente pelo `@` ou por
**Pedir ajustes a** agenda uma nova execução imediata na mesma tarefa. O novo
resultado vira outra versão; a conversa privada continua sendo apenas uma opção.

## Contrato e acesso

- Endpoints de listagem `work/{id}/deliveries`, `work/{id}/comments` e conteúdo
  `work/{id}/attachments/{attachment}/content` usam a organização e o binding.
- Owner/operator comentam e solicitam ajustes; viewer lê e baixa. Permissão de
  tarefa compartilhada concede somente a saída capturada, sem liberar histórico
  privado, entradas do usuário ou anexos de outros turnos.
- Publicação exige execução concluída comprovada e anexo outgoing attached do
  mesmo run, ator, conversa, perfil e binding. Entrega somente em arquivo é válida.
- Migração de startup recupera entregas antigas com proveniência comprovada sem
  reexecutá-las. GET não grava nem captura mídia. Propostas anteriores não viram
  entregas. Texto preserva até 32 mil caracteres com aviso quando excedido.
- Feedback, execução e vínculo à versão anterior são atômicos e têm revisão e
  idempotência. Ajustes recebem só o briefing e a entrega anterior autorizada.
  Não recebem a conversa privada original. Um agente por solicitação.

## Verificação

`backend/test_office_work_deliveries.py` cobre isolamento, proveniência legada,
arquivo sem texto, limites, GET sem mutação, rollback e replay. Os testes HTTP em
`backend/test_office_media_api.py` cobrem papéis e download compartilhado sem
ampliar acesso à conversa. `scripts/check-work-deliveries-dom.mjs` cobre rascunhos,
repetição estável, menções, paginação, cancelamento e validação MIME de prévia.

`tests/task-deliveries-review.browser.mjs` usa o shell real com API interceptada e
PDF sintético: desktop 1470px e celular 390px, owner/viewer, abrir PDF na tarefa e
solicitar revisão sem abrir chat. Não envia mensagem ou executa agente real.

A prévia PDF usa o visualizador nativo do navegador; onde não houver suporte, há
fallback para download. A prévia só aceita PDF ou imagem permitida cujo MIME do
conteúdo corresponda ao metadata. Texto de saída é escapado e mantém quebras de
linha. O polling existente atualiza a tarefa e as entregas a cada 15 segundos.

## Publicação

Exige painel e ponte Office coerentes, ausência de runs/execuções ativos,
backup SQLite e confirmação de que tarefas existentes permaneceram intactas.
Não requer reiniciar gateway, controles, provedores ou runtimes de outras
organizações. Arquivos e resultados reais ficam fora do Git.
