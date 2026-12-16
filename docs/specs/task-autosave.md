# Salvamento automático de tarefas

Título, propriedades e corpo da tarefa são salvos após uma pausa de 800ms. O
editor continua disponível durante a requisição. Texto, tabelas e referências a
PDFs usam o documento existente; não criam conversas nem executam agentes.

- Uma operação por tarefa fica em andamento. A resposta atualiza a base e revisão,
  preservando o texto digitado depois do snapshot. Esse texto segue no próximo
  PATCH. Salvo significa confirmação do servidor, não somente cache local.
- Rascunho, base e operação incerta ficam no navegador, separados por ator,
  organização e binding/perfil. O mesmo corpo e chave de idempotência são usados
  após falha ou reload, inclusive em POST de criação. Não duplicar tarefas.
- Conflitos de revisão ou divergência de replay preservam o rascunho e exigem
  escolha explícita antes de prosseguir. Nenhum loop sobrescreve edição remota.
- A fila não atravessa logout ou troca de espaço. A autenticação HTTP verifica
  também o contexto e ator depois de obter o token e antes de enviar a requisição.
- Um PDF em upload adia o salvamento do documento. Atribuir o primeiro ID à tarefa
  habilita os PDFs no mesmo editor. Tarefa nova exige título; conteúdo sem título
  fica como rascunho. Comentários/aprovação/execução aguardam o salvamento relevante.

Rascunhos pendentes aparecem na lista de tarefas para recuperação. A conexão
retomada e a reabertura online repetem automaticamente operações de transporte
incertas com a mesma chave; erros de permissão e conflitos não entram nesse retry.

O rodapé mostra salvando, salvo ou a pendência. O botão Salvar deixa de ser
necessário em tarefas; projetos, propriedades e visualizações mantêm sua gravação
explícita. Ctrl/Cmd+S adianta a fila sem abrir o diálogo de salvar do navegador.

O armazenamento local contém texto de rascunhos, sem tokens ou binários. É limitado
a 30 rascunhos/2MB por escopo. Se estiver indisponível, o salvamento online continua
com aviso explícito de que o rascunho não pode ser recuperado nesse dispositivo.
Uma operação pendente nesse caso mantém a proteção de saída do navegador.

## Verificação

`check-work-autosave-dom.mjs` cobre filas, POST perdido, escopo, papéis, erro de
armazenamento, replay alterado e PDFs em andamento. O browser sintético
`task-autosave.browser.mjs` usa shell e editor reais em 1470px e 390px: digitação
A/B durante requisição lenta, foco/editor preservados, resposta já aplicada mas
perdida, reload, conflito e troca de conta enquanto o token é obtido.

A publicação altera apenas frontend e testes/documentação. O hash de todos os
arquivos de backend/deploy precisa corresponder à versão ativa; o painel troca a
imagem sem reiniciar Office, gateway, controles, provedores ou agentes.
