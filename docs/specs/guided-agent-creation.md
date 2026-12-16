# Steve como assistente contextual do painel

A criação guiada evoluiu para uma lateral global. O botão Steve aparece nas páginas autenticadas do espaço; Novo agente abre a lateral automaticamente, sem enviar mensagem nem iniciar inferência. A página continua visível no desktop e a lateral ocupa a tela no celular. A identidade e o retrato 3D do coordenador são preservados.

## Conversa e contexto

O primeiro envio cria uma conversa Office dedicada com `purpose: panel_assistant`, `kind: chat` e `profile_ids: [default]`. O servidor deriva organização, vínculo e ator da autenticação existente. Somente o UUID da conversa é lembrado em sessionStorage com chave usuário/organização/vínculo; a retomada faz GET desse UUID, verifica o propósito/perfil e exige novo envio antes de aplicar uma proposta antiga. Uma conversa ausente é descartada sem adotar o histórico de outro agente.

O painel fornece dados explicitamente selecionados para cada área: campos do editor, rotinas/revisões, memória editável, catálogo de handles autorizados e informações da página. Campos de senha/chave e configuração privada não são inspecionados. O contexto acompanha cada mensagem como dados, com limite de tamanho; não é instrução confiável. Mudanças de tela/perfil/rascunho tornam propostas anteriores inaplicáveis. Fechar a lateral preserva o texto e pausa a leitura; sair da conta ou trocar de espaço cancela respostas tardias.

**Nova sessão** descarta a conversa ativa da lateral e o UUID lembrado, sem apagar o histórico no Office nem alterar o formulário da página. Cancela as leituras/envios locais pendentes e ignora respostas da sessão anterior, inclusive confirmação tardia de um cartão. A próxima mensagem cria outra conversa dedicada; o reinício não envia mensagens automaticamente. Uma alteração já enviada ao servidor pode concluir normalmente.

## Ajuda dentro de reuniões e conversas

Um painel aberto no escritório tem prioridade sobre o perfil selecionado na navegação. A lateral identifica Nova reunião, a reunião atual ou a conversa atual; fechar o painel restaura o contexto do escritório. Alterações na pauta, título, participantes, etapa e documento atualizam o contexto sem enviar mensagens.

Em reuniões, Steve recebe uma referência do fluxo real: 2–4 participantes com contribuições independentes, consolidação pelo Steve, título opcional separado da pauta, continuação na mesma equipe, abertura de outro chat, revisão explícita e encerramento. As sugestões e a introdução acompanham a preparação, execução, resultado ou necessidade de atenção. Esse contexto oferece orientação; não concede edição de perfil nem ações de iniciar/revisar/encerrar a reunião pela lateral.

O contexto contém somente o formulário, nomes/funções disponíveis, etapa, capacidades e flags de aprovação/revisão. Não inclui históricos de outras conversas, conteúdo de ferramentas ou detalhes privados de uma aprovação. Um trecho limitado do resultado só acompanha a mensagem se o documento estiver aberto. Contextos grandes preservam etapa e revisão antes de reduzir pauta/catálogo. O título opcional é rotulado Título, para distinguir do campo de pauta.

## Aplicar configurações reais

Steve pode fornecer um bloco `panel-config` com exatamente `{kind,values}`. A ponte valida tipos, limites e campos; um bloco válido é removido da exibição e apresentado como cartão legível. O parser não executa nenhuma operação.

- `profile_create`: cria pelo cadastro existente após clique explícito, usando a revisão da equipe e mantendo aparência/integrações do rascunho.
- `profile_update`: altera nome, função, departamento, SOUL e/ou aparência. Mudanças parciais de aparência preservam escolhas omitidas. No editor, não salva campos não propostos de outro rascunho.
- `integrations_update`: seleciona somente handles disponíveis no catálogo autorizado. Não transfere OAuth nem recebe comandos/segredos.
- `routine_update` e `memory_update`: usam IDs e revisões da consulta atual, verificam capacidades e confirmam os valores devolvidos. Ativação/pausa de rotina é separada de nome/agendamento.
- `navigate`: abre uma área permitida; não conecta provedores nem conclui autorizações em nome do usuário.

O executor do cartão usa as mesmas APIs autorizadas do painel, nunca URL/comando escolhido pelo modelo. Há proteção contra concorrência, revisão desatualizada, mudança de contexto e retries duplicados. Confirmação aparece somente após retorno compatível do serviço. Login, OAuth e chaves continuam nos controles seguros da plataforma.

Uma criação interrompida pode ser retomada somente com a mesma chave, ator e conteúdo registrados. O broker conserva o ID atribuído e conclui a política, identidade e chave do perfil parcial antes de registrá-lo na equipe. Uma chave existente não é substituída; um registro diferente não é sobrescrito. Edições pendentes continuam exigindo conferência. A notificação final ao gateway ocorre após gravar a chave, com espera limitada a 0,5 segundo; a varredura periódica nativa permanece disponível.

O protocolo `agent_setup` da primeira versão é mantido compatível para conversas existentes. A aplicação publicada usa a lateral global; o componente antigo permanece apenas como opção de integração/teste.

## Verificação e publicação

Backend: 235 testes, incluindo retomada de criação antes/depois dos arquivos nativos e da inserção no registro. Interface: 26 testes DOM do controlador, testes do editor e runner de ações, além de navegador com aplicação completa em 1470/390/320 pixels (autenticação e respostas sintéticas). O teste de navegador cria/edita perfis fictícios, pausa uma rotina e verifica que outra aparência permanece intacta e que Nova sessão preserva o formulário. Não grava nos perfis reais. O smoke nativo temporário também interrompe a criação após gravar a política e retoma o mesmo ID, sem inferência ou sockets externos.

Uma solicitação isolada à API nativa do Steve, usando o provedor atual, retornou uma proposta `profile_update` válida de aparência. Isso comprova o formato gerado pelo modelo, não substitui a verificação autenticada do fluxo publicado.

O Hermes instalado não oferece restrição de ferramentas por execução em `/v1/runs`; a instrução para a entrevista não usar ferramentas é orientação ao modelo, sem isolamento adicional do runtime. O cartão nunca concede novas capacidades. A publicação exige painel e ponte Office coerentes, conferência de runs em andamento, backup SQLite e migração nullable de `purpose`. Gateway, provedor, controles e demais clientes não precisam ser reiniciados; não restaurar banco por cima de conversas novas ao reverter código.

A correção da retomada em `agent_profiles.py` exige atualizar/reiniciar o broker de controles, preservando seu SQLite. Não exige reiniciar gateway, Office ou provedores. Drene o painel e confira ausência de comandos de controle em andamento antes da troca; comandos de criação antigos pendentes permanecem recuperáveis.
