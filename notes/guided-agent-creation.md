# Steve como assistente contextual do painel

A criação guiada evoluiu para uma lateral global. O botão Steve aparece nas páginas autenticadas do espaço; Novo agente abre a lateral automaticamente, sem enviar mensagem nem iniciar inferência. A página continua visível no desktop e a lateral ocupa a tela no celular. A identidade e o retrato 3D do coordenador são preservados.

## Conversa e contexto

O primeiro envio cria uma conversa Office dedicada com `purpose: panel_assistant`, `kind: chat` e `profile_ids: [default]`. O servidor deriva organização, vínculo e ator da autenticação existente. Somente o UUID da conversa é lembrado em sessionStorage com chave usuário/organização/vínculo; a retomada faz GET desse UUID, verifica o propósito/perfil e exige novo envio antes de aplicar uma proposta antiga. Uma conversa ausente é descartada sem adotar o histórico de outro agente.

O painel fornece dados explicitamente selecionados para cada área: campos do editor, rotinas/revisões, memória editável, catálogo de handles autorizados e informações da página. Campos de senha/chave e configuração privada não são inspecionados. O contexto acompanha cada mensagem como dados, com limite de tamanho; não é instrução confiável. Mudanças de tela/perfil/rascunho tornam propostas anteriores inaplicáveis. Fechar a lateral preserva o texto e pausa a leitura; sair da conta ou trocar de espaço cancela respostas tardias.

## Aplicar configurações reais

Steve pode fornecer um bloco `panel-config` com exatamente `{kind,values}`. A ponte valida tipos, limites e campos; um bloco válido é removido da exibição e apresentado como cartão legível. O parser não executa nenhuma operação.

- `profile_create`: cria pelo cadastro existente após clique explícito, usando a revisão da equipe e mantendo aparência/integrações do rascunho.
- `profile_update`: altera nome, função, departamento, SOUL e/ou aparência. Mudanças parciais de aparência preservam escolhas omitidas. No editor, não salva campos não propostos de outro rascunho.
- `integrations_update`: seleciona somente handles disponíveis no catálogo autorizado. Não transfere OAuth nem recebe comandos/segredos.
- `routine_update` e `memory_update`: usam IDs e revisões da consulta atual, verificam capacidades e confirmam os valores devolvidos. Ativação/pausa de rotina é separada de nome/agendamento.
- `navigate`: abre uma área permitida; não conecta provedores nem conclui autorizações em nome do usuário.

O executor do cartão usa as mesmas APIs autorizadas do painel, nunca URL/comando escolhido pelo modelo. Há proteção contra concorrência, revisão desatualizada, mudança de contexto e retries duplicados. Confirmação aparece somente após retorno compatível do serviço. Login, OAuth e chaves continuam nos controles seguros da plataforma.

O protocolo `agent_setup` da primeira versão é mantido compatível para conversas existentes. A aplicação publicada usa a lateral global; o componente antigo permanece apenas como opção de integração/teste.

## Verificação e publicação

Backend: 227 testes, incluindo propósito, parser, migração legada, ownership, idempotência, reinício, respostas inválidas e campos extras. Interface: testes DOM do editor/controlador, runner de ações e navegador com aplicação completa em 1470/390/320 pixels (autenticação e respostas sintéticas). O teste de navegador cria/edita perfis fictícios, pausa uma rotina e verifica que outra aparência permanece intacta. Não grava nos perfis reais.

Uma solicitação isolada à API nativa do Steve, usando o provedor atual, retornou uma proposta `profile_update` válida de aparência. Isso comprova o formato gerado pelo modelo, não substitui a verificação autenticada do fluxo publicado.

O Hermes instalado não oferece restrição de ferramentas por execução em `/v1/runs`; a instrução para a entrevista não usar ferramentas é orientação ao modelo, sem isolamento adicional do runtime. O cartão nunca concede novas capacidades. A publicação exige painel e ponte Office coerentes, conferência de runs em andamento, backup SQLite e migração nullable de `purpose`. Gateway, provedor, controles e demais clientes não precisam ser reiniciados; não restaurar banco por cima de conversas novas ao reverter código.
