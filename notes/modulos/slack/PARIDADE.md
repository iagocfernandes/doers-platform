# Paridade de Comunicação

P0 define a experiência inicial, P1 fecha o uso diário e P2 cobre extensões. A marca, os ícones, as cores e a composição visual final são da Doers. As funções e as transições seguem as referências do [ledger](EVIDENCIAS.md).

O estado “Doers hoje” usa o ref inicial da implementação `codex/modulos-base@e0127a6` e registra o checkout consultado em [D11](EVIDENCIAS.md#d11). `[x]` requer aceite integral no ref avaliado e arquivo de evidência. `[~]` indica uma peça aproveitável com o aceite ainda aberto. `[ ]` indica que o fluxo permanece ausente na base. Sementes em outros refs aparecem como insumo identificado. As decisões de navegação e variante estão em [UX](UX.md#mapa-e-navegação).


## Navegação, workspace e barra lateral

- [x] S-001 · P0 · Navegação, workspace e barra lateral · Entrada Comunicação — Abre o módulo por link próprio e preserva a sessão e o agente selecionado ([D01](EVIDENCIAS.md#d01)) · Doers hoje: comprovado na fixture · Playwright do shell abre o link explícito após troca de organização e preserva o perfil Hermes ao sair e voltar pelo menu. [Resolução 01](revisoes/rodada-01.md#resolução)
- [x] S-002 · P0 · Navegação, workspace e barra lateral · Troca de organização — Ao trocar empresa, restaura a última tela autorizada dessa empresa e descarta dados e requisições pendentes da anterior ([D02](EVIDENCIAS.md#d02)) · Doers hoje: comprovado na fixture · jsdom verifica o cancelamento e valida conversa, raiz e âncora. Playwright verifica restauração, recarga e isolamento entre duas empresas que usam o mesmo ID de canal. [Resolução 01](revisoes/rodada-01.md#resolução)
- [x] S-003 · P0 · Navegação, workspace e barra lateral · Barra principal — Início, Diretas, Atividade e Mais são alcançáveis por mouse e teclado, com estado ativo identificável. A fazer ganha destino próprio em S-379 · Doers hoje: ausente · [Rodada 01](PROGRESSO.md#rodada-01--navegação). Playwright `flow` executa Início, Diretas, Atividade e Mais por controles nativos e comprova o estado ativo. Capturas de Início em 1440 e 390.
- [x] S-004 · P0 · Navegação, workspace e barra lateral · Início — Exibe seções de canais e diretas e mantém a conversa selecionada ao reabrir · Doers hoje: comprovado na fixture · Playwright a 1440 e 390 px confirma seleção após recarga e contexto de Início ao abrir uma direta. [Resolução 01](revisoes/rodada-01.md#resolução)
- [x] S-005 · P0 · Navegação, workspace e barra lateral · Busca persistente — Campo global permanece acessível em conversa, diretório, atividade e resultados · Doers hoje: ausente · [Rodada 01](PROGRESSO.md#rodada-01--navegação). Playwright `flow` encontra a busca em conversa, Atividade, Diretório e Resultados nas duas larguras. Capturas do localizador em 1440 e 390.
- [x] S-006 · P0 · Navegação, workspace e barra lateral · Navegação do histórico — Voltar e avançar restauram destino, âncora e painel sem recriar um rascunho · Doers hoje: comprovado na fixture · Playwright cobre histórico por atalhos e pelo menu, Voltar mobile, foco após Escape, âncora e rascunho multilinha após recarga. [Resolução 01](revisoes/rodada-01.md#resolução)
- [~] S-007 · P0 · Navegação, workspace e barra lateral · Atalho de criação — O menu global abre nova mensagem, criação de canal ou fluxo permitido · Doers hoje: prévia de composição comprovada na fixture · Playwright abre o editor de um destinatário elegível sem direta. A abertura idempotente e o envio para novo destinatário dependem da onda de DMs. S-032/S-033 cobrem criação de canal. [Resolução 01](revisoes/rodada-01.md#resolução)
- [x] S-008 · P0 · Navegação, workspace e barra lateral · Painéis independentes — Rolar histórico, navegação e thread não desloca os demais painéis · Doers hoje: ausente · [Rodada 01](PROGRESSO.md#rodada-01--navegação). Playwright mede as três colunas a 1440 e rola cada região sem alterar a posição das outras. A 390 exibe thread e conversa em pilha.
- [x] S-009 · P0 · Navegação, workspace e barra lateral · Selecionado e não lido — As duas condições ficam distinguíveis por pelo menos dois indícios além de cor · Doers hoje: ausente · [Rodada 01](PROGRESSO.md#rodada-01--navegação). Playwright e jsdom conferem `aria-current` e a indicação de não lida. As capturas de canal mostram marcador e ícone contornado na seleção, e peso, ponto e badge de menções na não lida.
- [ ] S-010 · P1 · Navegação, workspace e barra lateral · Favoritos — Favoritar ou desfavoritar uma conversa atualiza sua seção e preserva a escolha por ator · Doers hoje: ausente
- [ ] S-011 · P1 · Navegação, workspace e barra lateral · Recolher seção — Estado aberto ou fechado por seção sobrevive a uma recarga · Doers hoje: ausente
- [ ] S-012 · P1 · Navegação, workspace e barra lateral · Seção personalizada — Cria uma seção privada com nome e emoji opcional · Doers hoje: ausente
- [ ] S-013 · P1 · Navegação, workspace e barra lateral · Renomear seção — Atualiza título e emoji mantendo os destinos · Doers hoje: ausente
- [ ] S-014 · P1 · Navegação, workspace e barra lateral · Excluir seção — Move conversas para a seção padrão sem alterar associação a canais · Doers hoje: ausente
- [ ] S-015 · P1 · Navegação, workspace e barra lateral · Mover conversa de seção — Arrastar, menu contextual e teclado chegam ao mesmo resultado persistido · Doers hoje: ausente
- [ ] S-016 · P1 · Navegação, workspace e barra lateral · Ordenar seções — Posição mudada por arraste ou botões acessíveis é persistida · Doers hoje: ausente
- [ ] S-017 · P1 · Navegação, workspace e barra lateral · Ordenar conversas — Cada seção aceita ordem alfabética, recente ou prioritária com ordenação estável · Doers hoje: ausente
- [ ] S-018 · P1 · Navegação, workspace e barra lateral · Filtrar conversas — Filtra todas, ativas nos 30 dias anteriores ou não lidas. Em 30 dias exatos inclui a conversa. Preserva a conversa atual · Doers hoje: ausente
- [ ] S-019 · P1 · Navegação, workspace e barra lateral · Ocultar silenciadas — A preferência filtra a lista sem remover as conversas · Doers hoje: ausente
- [ ] S-020 · P1 · Navegação, workspace e barra lateral · Largura ajustável — Redimensiona por arraste e setas com limites e persistência · Doers hoje: ausente
- [ ] S-021 · P1 · Navegação, workspace e barra lateral · Filtrar seção — Busca por nome dentro da seção sem alterar os demais filtros · Doers hoje: ausente
- [ ] S-022 · P1 · Navegação, workspace e barra lateral · Configurar atalhos de navegação — Reordena itens da barra, restaura a ordem e recupera itens ocultos pelo menu Mais · Doers hoje: ausente
- [ ] S-023 · P1 · Navegação, workspace e barra lateral · Diretório — Diretórios dá acesso a Pessoas, Canais e Externos conforme provedor e capacidade. No nativo, Externos explica a fronteira da integração e não enumera outros tenants · Doers hoje: ausente
- [ ] S-024 · P2 · Navegação, workspace e barra lateral · Visão lado a lado — Em módulo largo, abre conversa e Canvas ou Lista em visão dividida, conserva o destino principal e visita o painel secundário pelo ciclo de regiões. Ao fechar, devolve foco ao acionador · Doers hoje: ausente
- [ ] S-025 · P2 · Navegação, workspace e barra lateral · Ocultar seletor de workspaces — Alterna entre coluna e menu sem mudar a organização ativa · Doers hoje: ausente
- [ ] S-026 · P2 · Navegação, workspace e barra lateral · Limpeza de canais inativos — Lista pouco acessados e permite silenciar ou sair em lote com prévia · Doers hoje: ausente
- [ ] S-027 · P2 · Navegação, workspace e barra lateral · Janela independente — Conversa, Atividade e A fazer podem abrir em janela do contêiner desktop quando suportado, ou em nova aba explícita no web. Revalida o acesso e mantém rascunho coerente · Doers hoje: ausente
- [ ] S-379 · P1 · Navegação, workspace e barra lateral · Destinos de itens pessoais — A fazer é um destino próprio. Início → Salvos abre e restaura a posição desse recorte. Mobile expõe ambos em Início · Doers hoje: ausente
- [ ] S-380 · P1 · Navegação, workspace e barra lateral · Biblioteca por tipo — Mais → Arquivos distingue arquivos, Canvases e Listas elegíveis. Tipos ainda sem serviço aparecem com estado de capacidade indisponível · Doers hoje: ausente
- [ ] S-381 · P2 · Navegação, workspace e barra lateral · Ferramentas e modelos — Mais → Ferramentas abre catálogo e permite prévia autorizada de modelos de canal quando habilitados · Doers hoje: ausente
- [ ] S-382 · P1 · Navegação, workspace e barra lateral · Compartilhar seção — Destinatário pode copiar ordem e conversas que já pode ler. Oculta nomes não autorizados e preserva as duas seções independentes · Doers hoje: ausente
- [ ] S-383 · P1 · Navegação, workspace e barra lateral · Modo Foco — No modo temporário, preserva status anterior, reduz badge e suprime avisos comuns. VIP elegível mantém a exceção e o relógio de expiração restaura a visualização · Doers hoje: ausente
- [ ] S-384 · P1 · Navegação, workspace e barra lateral · Acesso a Assistentes Doers — Desktop e mobile abrem seletor de perfis autorizados e retornam ao destino de origem. Ausência de perfil elegível tem estado vazio · Doers hoje: ausente

## Canais

- [~] S-028 · P0 · Canais · Identificação de visibilidade — Cabeçalho, busca e diretório distinguem canal público, privado e arquivado · Rodada 02 · Cabeçalho, Diretório e Resultados por URL exibem os estados. No localizador por clique ou ⌘/Ctrl+K, opções privadas e arquivadas aparecem com o mesmo # e sem os rótulos, e Enter abre diretamente o canal. [Revisão 02](revisoes/rodada-02.md).
- [~] S-029 · P0 · Canais · Listar canais — Mostra canais autorizados com paginação e preserva a seleção ativa ([D03](EVIDENCIAS.md#d03)) · Rodada 02 · `test_broker_tools_resolve_exact_profiles_through_socket_and_keep_read_revisions` comprova paginação e ACL no socket. A lateral usa o snapshot autorizado e ainda precisa consumir páginas.
- [~] S-030 · P0 · Canais · Abrir histórico do canal — Abre o canal certo em ordem cronológica e pagina sem misturar conversas ([D03](EVIDENCIAS.md#d03)) · Rodada 02 · `test_reads_members_chronology_and_acl_for_both_bindings_and_viewer` verifica páginas em ordem no HTTP, e Playwright abre o histórico persistido. Paginação pela UI segue pendente.
- [~] S-031 · P0 · Canais · Publicar no canal — Uma mensagem válida aparece uma única vez no canal escolhido e o erro mantém o texto ([D03](EVIDENCIAS.md#d03)) · Doers hoje: parcial
- [ ] S-032 · P0 · Canais · Criar canal público — Nome válido e único cria recurso navegável para membros da organização · Doers hoje: ausente
- [ ] S-033 · P0 · Canais · Criar canal privado — Somente criador e convidados adquirem acesso na criação · Doers hoje: ausente
- [ ] S-034 · P0 · Canais · Entrar em canal público — Membro autorizado se associa em um clique e vê o canal na lateral · Doers hoje: ausente
- [ ] S-035 · P0 · Canais · Sair de canal — Remove a associação e a inscrição sem apagar mensagens · Doers hoje: ausente
- [~] S-036 · P0 · Canais · Isolar canal privado — Sem vínculo, nome, corpo, contadores e anexos ficam ausentes em todos os caminhos · Rodada 02 · `test_reads_members_chronology_and_acl_for_both_bindings_and_viewer` verifica nome e histórico ausentes. `test_poll_discards_ineligible_event_and_advances_opaque_cursor_at_eight_seconds` verifica eventos. Anexos, busca de conteúdo e mudanças de ACL seguem pendentes.
- [ ] S-037 · P1 · Canais · Prévia de canal público — Histórico visível em leitura antes de entrar, conforme política aplicada · Doers hoje: ausente
- [ ] S-038 · P1 · Canais · Convidar membros — Inclui pessoas e perfis Hermes autorizados e mostra convite já existente · Doers hoje: ausente
- [ ] S-039 · P1 · Canais · Remover membro — Após remoção, perde leitura privada e assinatura em todas as abas · Doers hoje: ausente
- [ ] S-040 · P1 · Canais · Exibir membros — Lista paginada com busca, papel e ações segundo a capacidade do ator · Doers hoje: ausente
- [ ] S-041 · P1 · Canais · Editar tópico — Atualiza o texto curto do cabeçalho e registra a mudança · Doers hoje: ausente
- [ ] S-042 · P1 · Canais · Editar descrição — Exibe descrição persistida no detalhe e no diretório · Doers hoje: ausente
- [ ] S-043 · P1 · Canais · Renomear canal — Nome novo aparece sem romper links permanentes pelo ID · Doers hoje: ausente
- [ ] S-044 · P1 · Canais · Arquivar canal — Mantém histórico pesquisável por autorizado e desabilita novas publicações · Doers hoje: ausente
- [ ] S-045 · P1 · Canais · Desarquivar canal — Restaura envio e descoberta com associações intactas · Doers hoje: ausente
- [ ] S-046 · P1 · Canais · Permissão de publicação — Regras de envio e respostas são visíveis e o servidor as aplica · Doers hoje: ausente
- [ ] S-047 · P1 · Canais · Gerentes do canal — Promover ou remover gerente altera suas ações no recurso com histórico de auditoria · Doers hoje: ausente
- [ ] S-048 · P1 · Canais · Abas do canal — Mensagens, fixadas e recursos compartilham cabeçalho e têm URLs estáveis · Doers hoje: ausente
- [ ] S-049 · P1 · Canais · Links de referência — Adiciona, reordena, edita e remove marcadores com revisão e ACL · Doers hoje: ausente
- [ ] S-050 · P1 · Canais · Copiar link do canal — O permalink usa ID estável e é resolvido mediante autorização · Doers hoje: ausente
- [ ] S-051 · P1 · Canais · Silenciar canal — Silenciar canal altera avisos conforme a política e exibe estado na lateral. Opção temporária expira em S-389 · Doers hoje: ausente
- [ ] S-052 · P1 · Canais · Preferências do canal — Altera escopo dos avisos da conversa e persiste preferências. Seguir todas as threads e contar toda não lida são escolhas independentes em S-390–S-391 · Doers hoje: ausente
- [ ] S-053 · P1 · Canais · Localizar por data — Seletor leva à primeira mensagem da data ou informa o dia vazio · Doers hoje: ausente
- [ ] S-054 · P2 · Canais · Converter visibilidade — Confirma impacto, revê membros e invalida permissões e índices derivados · Doers hoje: ausente
- [ ] S-055 · P2 · Canais · Canal padrão — Novo membro elegível entra automaticamente no canal padrão configurado · Doers hoje: ausente
- [ ] S-056 · P2 · Canais · Modelos de canal — Cria estrutura a partir de um modelo Doers com prévia e validação de permissões · Doers hoje: ausente
- [ ] S-057 · P2 · Canais · Convite interempresa — Canais e convites externos usam Slack Connect no provedor verificado. Convite nativo entre tenants é recusado sem revelar a organização alvo · Doers hoje: ausente
- [ ] S-351 · P1 · Canais · Criar abas elegíveis — Associado com capacidade cria aba de link, arquivo, pasta ou objeto suportado e os membros autorizados veem a aba · Doers hoje: ausente
- [ ] S-352 · P1 · Canais · Reordenar abas — Reordenação validada pela revisão muda a ordem compartilhada e conserva a aba selecionada · Doers hoje: ausente
- [ ] S-353 · P1 · Canais · Ocultar aba pessoalmente — Ocultar e restaurar mudam somente o ator e o destino continua acessível por Mais · Doers hoje: ausente
- [ ] S-354 · P1 · Canais · Remover aba de arquivo — Confirma a retirada da referência e preserva o arquivo e as permissões existentes · Doers hoje: ausente
- [ ] S-355 · P1 · Canais · Organizar pastas — Participante pode criar e editar o conteúdo da pasta elegível conforme política própria, mesmo com edição de abas reservada a gerentes. Movimento ou remoção de referência preserva o arquivo · Doers hoje: ausente
- [ ] S-356 · P1 · Canais · Compartilhar objeto vinculado — Escolha explícita mantém acesso existente ou concede visualização aos participantes quando a origem autoriza · Doers hoje: ausente
- [ ] S-357 · P1 · Canais · Restringir edição de abas — Admin do canal pode reservar criação e ordem a gerentes, com readback e revisão · Doers hoje: ausente
- [ ] S-394 · P1 · Canais · Abas automáticas de fixadas, arquivos e workflows — Primeiro pin, arquivo pronto ou workflow publicado e vinculado habilita a aba agregada respectiva quando há capacidade, igualmente em canal e DM. Mensagens fica primeiro, ordem sobrevive recarga e ocultação é por ator · Doers hoje: ausente
- [ ] S-395 · P1 · Canais · Editar pasta sob política própria — Participante com permissão de conteúdo altera referências e pode renomear ou remover a pasta mesmo sem editar a barra. Revogar a permissão recusa essas ações e remover a pasta preserva os objetos · Doers hoje: ausente

## Mensagens diretas e em grupo

- [~] S-058 · P0 · Mensagens diretas e em grupo · Abrir ou criar direta — Abre sempre a mesma conversa para o mesmo par autorizado, inclusive pessoa e agente ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [ ] S-059 · P0 · Mensagens diretas e em grupo · Direta entre pessoas — Dois membros humanos enviam e recebem histórico compartilhado · Doers hoje: ausente
- [~] S-060 · P0 · Mensagens diretas e em grupo · Direta com agente — Mensagem humana confirmada em DM 1:1 inicia um office_run do Hermes destinatário e recebe uma única resposta desse perfil no mesmo destino mesmo após reentrega ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [~] S-061 · P0 · Mensagens diretas e em grupo · Criar direta em grupo — Um conjunto de participantes cria histórico comum acessível a todos os membros. O roster de #61 serve de insumo e o histórico legado fica sob posse do criador ([D04](EVIDENCIAS.md#d04)) · Doers hoje: parcial
- [~] S-062 · P0 · Mensagens diretas e em grupo · Privacidade da direta — Terceiro da mesma organização não encontra metadados, conteúdo ou anexo de uma direta ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [ ] S-063 · P1 · Mensagens diretas e em grupo · Direta consigo — Abre conversa privada estável para notas do próprio ator · Doers hoje: ausente
- [ ] S-064 · P1 · Mensagens diretas e em grupo · Lista de diretas — Exibe recentes, trecho, autor, horário e não lidas sem truncar nome acessível · Doers hoje: ausente
- [ ] S-065 · P1 · Mensagens diretas e em grupo · Busca nas diretas — Filtra por participante sem atravessar org ou acesso · Doers hoje: ausente
- [ ] S-066 · P1 · Mensagens diretas e em grupo · Adicionar pessoas a grupo — Apresenta consentimento sobre histórico visível e abre a conversa resultante de forma explícita · Doers hoje: ausente
- [ ] S-067 · P1 · Mensagens diretas e em grupo · Ocultar da lateral — Fecha a entrada pessoal e recupera a conversa na busca ou em nova atividade · Doers hoje: ausente
- [ ] S-068 · P1 · Mensagens diretas e em grupo · Silenciar direta — Guarda preferência individual sem alterar o histórico compartilhado · Doers hoje: ausente
- [ ] S-069 · P1 · Mensagens diretas e em grupo · Confirmar destinatário — Nova mensagem mostra os participantes antes do primeiro envio · Doers hoje: ausente
- [ ] S-070 · P1 · Mensagens diretas e em grupo · Detalhes da direta — Perfis e arquivos somente dos participantes são acessíveis pelo cabeçalho · Doers hoje: ausente
- [ ] S-071 · P2 · Mensagens diretas e em grupo · Criar canal a partir de grupo — Prévia de membros e histórico importado precede a conversão autorizada · Doers hoje: ausente
- [ ] S-072 · P2 · Mensagens diretas e em grupo · Limite do grupo — Ao exceder limite de participantes, explica como continuar em um canal · Doers hoje: ausente
- [ ] S-358 · P1 · Mensagens diretas e em grupo · Abas em DM — DM começa com Mensagens, ganha abas automáticas sob os mesmos gatilhos elegíveis e mantém gerenciamento compartilhado e ocultação pessoal · Doers hoje: ausente

## Composer e formatação

- [ ] S-073 · P0 · Composer e formatação · Enviar e quebrar linha — Enter envia por padrão e Shift+Enter quebra linha sem enviar durante IME · Doers hoje: ausente
- [~] S-074 · P0 · Composer e formatação · Rascunho por destino — Trocar conversa preserva texto e anexos pendentes na conversa original ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [~] S-075 · P0 · Composer e formatação · Crescimento do campo — Composer cresce até limite e depois rola mantendo ações e texto acionáveis ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [~] S-076 · P0 · Composer e formatação · Envio pendente e retry — Indicador imediato, retry com a mesma chave e texto preservado em falha ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [ ] S-077 · P0 · Composer e formatação · Conteúdo vazio — Bloqueia envio de espaço em branco sem anexos e aceita anexo pronto sem texto · Doers hoje: ausente
- [~] S-078 · P0 · Composer e formatação · Formatação segura — Renderiza estrutura validada e texto plano equivalente sem executar HTML ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [ ] S-079 · P1 · Composer e formatação · Alternar barra de formatação — Abre ou recolhe botões com foco mantido e preferência persistida · Doers hoje: ausente
- [ ] S-080 · P1 · Composer e formatação · Negrito, itálico e sublinhado — Round-trip mantém marcas e seleção no editor e na visualização · Doers hoje: ausente
- [ ] S-081 · P1 · Composer e formatação · Tachado — Trecho selecionado permanece tachado após editar e salvar · Doers hoje: ausente
- [ ] S-082 · P1 · Composer e formatação · Citações — Trechos em bloco ficam distinguíveis e preservam sua ordem · Doers hoje: ausente
- [ ] S-083 · P1 · Composer e formatação · Código inline — A marca conserva caracteres literais e fica legível na mensagem · Doers hoje: ausente
- [ ] S-084 · P1 · Composer e formatação · Bloco de código — Mantém quebras, indentação e rolagem horizontal localizada · Doers hoje: ausente
- [ ] S-085 · P1 · Composer e formatação · Listas — Enumeração e marcadores sobrevivem à edição e à cópia textual · Doers hoje: ausente
- [ ] S-086 · P1 · Composer e formatação · Link com rótulo — Permite rótulo e URL validada com edição e substituição · Doers hoje: ausente
- [ ] S-087 · P1 · Composer e formatação · Colagem previsível — Texto rico suportado é saneado e colagem simples preserva texto literal · Doers hoje: ausente
- [ ] S-088 · P1 · Composer e formatação · Preferência de Enter — Alterar para quebra de linha deixa envio disponível por botão e comando explícito · Doers hoje: ausente
- [ ] S-089 · P0 · Composer e formatação · Autocompletar menções — Sugere pessoas e Hermes associados. Setas, Enter e Escape resolvem opção ou fecham sugestões sem disparar envio · Doers hoje: ausente
- [ ] S-090 · P1 · Composer e formatação · Autocompletar emoji — Código com dois-pontos insere emoji pela lista com acessibilidade · Doers hoje: ausente
- [ ] S-091 · P1 · Composer e formatação · Autocompletar canal — Sugere destinos visíveis a partir de # e insere referência estável · Doers hoje: ausente
- [ ] S-092 · P1 · Composer e formatação · Gerenciar rascunhos — Lista, reabre, descarta e restaura foco no destino correspondente · Doers hoje: ausente
- [ ] S-093 · P1 · Composer e formatação · Rascunho em vários dispositivos — Concilia edição concorrente por revisão e oferece recuperar a versão local · Doers hoje: ausente
- [ ] S-094 · P2 · Composer e formatação · Compor em tela separada — A janela ou aba de composição retorna ao destino depois de enviar · Doers hoje: ausente
- [ ] S-095 · P2 · Composer e formatação · Modo de formatação por marcação — Preferência converte marcação suportada preservando texto literal em código · Doers hoje: ausente

<a id="mensagens-fixadas-e-mais-tarde"></a>

## Mensagens, fixadas e itens pessoais

- [~] S-096 · P0 · Mensagens, fixadas e itens pessoais · Linha de mensagem — Mostra autor, hora e corpo acessíveis. Agrupa mensagens adjacentes do mesmo autor até cinco minutos inclusive, limiar Doers, no mesmo dia e sem separador. Após o limite ou na mudança de dia, reabre o grupo inclusive com zoom ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [ ] S-097 · P0 · Mensagens, fixadas e itens pessoais · Menu de mensagem — Ações por hover, foco e teclado com o mesmo conjunto disponível por papel · Doers hoje: ausente
- [ ] S-098 · P0 · Mensagens, fixadas e itens pessoais · Editar a própria mensagem — Editor inline salva revisão esperada, informa edição e preserva texto em conflito · Doers hoje: ausente
- [ ] S-099 · P0 · Mensagens, fixadas e itens pessoais · Excluir a própria mensagem — Confirma, retira conteúdo das projeções e preserva referência e histórico conforme política · Doers hoje: ausente
- [ ] S-100 · P0 · Mensagens, fixadas e itens pessoais · Copiar link permanente — Link reabre mensagem e thread autorizadas na posição correta · Doers hoje: ausente
- [~] S-101 · P1 · Mensagens, fixadas e itens pessoais · Copiar texto — Copia o texto da mensagem de Comunicação sem incluir controles estranhos. Botão reaproveitável no chat privado em dist/office-actions-ui.js ([D05](EVIDENCIAS.md#d05)) · Doers hoje: parcial
- [ ] S-102 · P1 · Mensagens, fixadas e itens pessoais · Encaminhar mensagem — Seleciona destino, inclui comentário opcional e preserva origem com ACL aplicada · Doers hoje: ausente
- [ ] S-103 · P1 · Mensagens, fixadas e itens pessoais · Encaminhar com agendamento — Confirma hora, origem e destino. No disparo, revalida leitura e direito de encaminhar na origem e publicação no destino. Revogar qualquer lado bloqueia a entrega · Doers hoje: ausente
- [ ] S-104 · P1 · Mensagens, fixadas e itens pessoais · Fixar no destino — Fixar inclui a mensagem na aba de fixadas visível aos membros elegíveis · Doers hoje: ausente
- [ ] S-105 · P1 · Mensagens, fixadas e itens pessoais · Desafixar — Retira da lista com revisão sem alterar a mensagem · Doers hoje: ausente
- [~] S-106 · P1 · Mensagens, fixadas e itens pessoais · Adicionar a Salvos — Mensagem ou arquivo salvo aparece em Início → Salvos somente para o ator, com retorno autorizado à origem ([D06](EVIDENCIAS.md#d06)) · Doers hoje: parcial
- [ ] S-107 · P1 · Mensagens, fixadas e itens pessoais · Gerenciar A fazer — Destino A fazer mantém seleção própria. Concluir e reabrir não alteram Salvos até uma movimentação explícita · Doers hoje: ausente
- [ ] S-108 · P1 · Mensagens, fixadas e itens pessoais · Lembrete de item pessoal — Lembrete de A fazer ou mensagem despacha aviso pessoal no fuso escolhido e abre a origem autorizada · Doers hoje: ausente
- [ ] S-109 · P1 · Mensagens, fixadas e itens pessoais · Editar lembrete — Reagendar ou cancelar pela ação do item altera a revisão, o próximo disparo e o estado visível · Doers hoje: ausente
- [ ] S-110 · P1 · Mensagens, fixadas e itens pessoais · Enviar agendado — Confirma data civil, zona IANA e offset quando ambíguo. Hora inexistente falha com 422. Job atrasado até 24 h dispara uma vez e depois expira · Doers hoje: ausente
- [ ] S-111 · P1 · Mensagens, fixadas e itens pessoais · Gerenciar agendadas — Editar, reagendar, enviar agora e cancelar concorrem sem disparo duplicado · Doers hoje: ausente
- [ ] S-112 · P1 · Mensagens, fixadas e itens pessoais · Histórico de enviadas — Lista os envios do ator com link e contexto corretos · Doers hoje: ausente
- [ ] S-113 · P1 · Mensagens, fixadas e itens pessoais · Marcar mensagem como não lida — Define fronteira manual pessoal e mostra a marca na lateral. Abrir ou cruzar a fronteira não limpa a marca, que exige ação explícita de leitura · Doers hoje: ausente
- [ ] S-114 · P1 · Mensagens, fixadas e itens pessoais · Copiar ou abrir hora — Carimbo abre contexto ou permalink e expõe a data completa · Doers hoje: ausente
- [ ] S-115 · P1 · Mensagens, fixadas e itens pessoais · Separar dias — Usa data local para divisores e mantém âncora ao carregar anteriores · Doers hoje: ausente
- [ ] S-116 · P2 · Mensagens, fixadas e itens pessoais · Desfazer envio imediato — No desktop, até 15 s do envio, mesma conversa ativa, campo vazio e permissão de excluir, o comando confirma retirada lógica e devolve conteúdo ao rascunho · Doers hoje: ausente
- [ ] S-117 · P2 · Mensagens, fixadas e itens pessoais · Lembrete recorrente — Calendário respeita o fuso escolhido, inclusive mudança de offset · Doers hoje: ausente
- [ ] S-118 · P2 · Mensagens, fixadas e itens pessoais · Lembrete de canal — Somente autorizados agendam ou cancelam com rastro de autoria · Doers hoje: ausente
- [ ] S-359 · P1 · Mensagens, fixadas e itens pessoais · Criar item pessoal independente — Em A fazer, cria item por título independente de mensagem ou tarefa de Trabalho · Doers hoje: ausente
- [ ] S-360 · P1 · Mensagens, fixadas e itens pessoais · Mover entre A fazer e Salvos — Move entre A fazer e Salvos com mesmo ID, prazo, lembrete e ACL da fonte. Voltando a cada destino, recupera a seleção elegível e a posição próprias · Doers hoje: ausente
- [ ] S-361 · P1 · Mensagens, fixadas e itens pessoais · Filtrar itens pessoais — Combina prazo, status e lembrete em A fazer com ordem estável. Salvos conserva um filtro e uma seleção independentes · Doers hoje: ausente
- [ ] S-385 · P1 · Mensagens, fixadas e itens pessoais · Adicionar a A fazer de uma origem — Menu de mensagem ou arquivo cria item pessoal com referência autorizada. A adiciona quando a mensagem está focada · Doers hoje: ausente
- [ ] S-386 · P1 · Mensagens, fixadas e itens pessoais · Concluir item na Atividade — Ação sobre o lembrete mostra o item concluído em A fazer e concilia o alerta nos dois clientes · Doers hoje: ausente
- [ ] S-387 · P1 · Mensagens, fixadas e itens pessoais · Limpar A fazer em lote — Prévia captura os IDs e revisões pessoais. Limpa, conclui ou move apenas os escolhidos elegíveis e preserva itens alheios, novos ou alterados · Doers hoje: ausente

## Threads

- [~] S-119 · P0 · Threads · Abrir painel de thread — O painel mostra raiz, respostas e composer próprios sem perder o scroll do canal ([D03](EVIDENCIAS.md#d03)) · Doers hoje: parcial
- [~] S-120 · P0 · Threads · Iniciar thread — Responder à raiz de canal público, privado ou DM aparece na thread correta ([D03](EVIDENCIAS.md#d03)) · Doers hoje: parcial
- [~] S-121 · P0 · Threads · Responder à thread — Resposta a qualquer item referencia a mesma raiz e não cria subthread acidental ([D03](EVIDENCIAS.md#d03)) · Doers hoje: parcial
- [ ] S-122 · P0 · Threads · Contagem e avatares — A raiz exibe quantidade e participantes autorizados sem vazar atividade privada · Doers hoje: ausente
- [~] S-123 · P0 · Threads · Acesso herdado — Somente quem vê a raiz pode consultar ou responder à thread ([D03](EVIDENCIAS.md#d03)) · Doers hoje: parcial
- [ ] S-124 · P0 · Threads · Link profundo à resposta — Abre conversa e thread e foca a resposta indicada · Doers hoje: ausente
- [ ] S-125 · P1 · Threads · Publicar também no canal — A resposta aparece como referência no histórico principal com uma única autoria lógica · Doers hoje: ausente
- [ ] S-126 · P1 · Threads · Repassar após responder — Publica uma referência a reply existente com a revisão de reply e da conversa, sem inserir outra reply ou duplicar projeção · Doers hoje: ausente
- [ ] S-127 · P1 · Threads · Seguir ou deixar de seguir — Inscrição e notificações mudam para o ator sem alterar as de colegas · Doers hoje: ausente
- [ ] S-128 · P1 · Threads · Inscrição por participação — Padrão segue regras da Direta 1:1, autoria, resposta e menção · Doers hoje: ausente
- [ ] S-129 · P1 · Threads · Visão de threads — Lista seguidas com não lidas primeiro e acesso ao contexto da conversa · Doers hoje: ausente
- [ ] S-130 · P1 · Threads · Não lidas na thread — Marcador de leitura da thread é independente da linha do tempo principal · Doers hoje: ausente
- [ ] S-131 · P1 · Threads · Rascunho na thread — Isola cada raiz do composer principal e das demais threads · Doers hoje: ausente
- [ ] S-132 · P1 · Threads · Paginar respostas — Carrega próximas/anteriores preservando âncora com respostas concorrentes · Doers hoje: ausente
- [ ] S-133 · P1 · Threads · Raiz tombstonada — Enquanto permitido, a discussão remanescente continua localizável sem exibir texto removido · Doers hoje: ausente
- [ ] S-134 · P2 · Threads · Thread em janela própria — Abre a thread em janela desktop suportada ou nova aba explícita no web com origem, foco e autorização preservados. Atividade e A fazer seguem S-027 · Doers hoje: ausente
- [ ] S-135 · P2 · Threads · Resumo de thread — Usa só mensagens visíveis e liga afirmações às origens autorizadas · Doers hoje: ausente

## Reações e emojis

- [ ] S-136 · P0 · Reações e emojis · Reagir com emoji padrão — Seleciona emoji e confirma adição com atualização imediata de contador e estado · Doers hoje: ausente
- [ ] S-137 · P0 · Reações e emojis · Retirar própria reação — Retira apenas a reação do ator, com reconciliação sob corrida ou retry · Doers hoje: ausente
- [ ] S-138 · P1 · Reações e emojis · Ver autores de reação — Popover fornece nomes autorizados por emoji e contagem correspondente · Doers hoje: ausente
- [ ] S-139 · P1 · Reações e emojis · Ações rápidas de reação — Botões frequentes funcionam por clique, toque e teclado · Doers hoje: ausente
- [ ] S-140 · P1 · Reações e emojis · Picker de emoji — Busca por nome, navega categorias e lembra recentes sem cruzar atores · Doers hoje: ausente
- [ ] S-141 · P1 · Reações e emojis · Tom de pele — Aplica variante selecionada e guarda preferência · Doers hoje: ausente
- [ ] S-142 · P1 · Reações e emojis · Inserir emoji na mensagem — Emoji selecionado entra no cursor e não publica a mensagem · Doers hoje: ausente
- [ ] S-143 · P2 · Reações e emojis · Emoji personalizado — Envia imagem autorizada com nome único e alternativa textual · Doers hoje: ausente
- [ ] S-144 · P2 · Reações e emojis · Alias de emoji — Resolve alias para o mesmo ativo sem duplicar contagem · Doers hoje: ausente
- [ ] S-145 · P2 · Reações e emojis · Administrar emojis — Restringe criação e remoção administrativa e preserva significado histórico · Doers hoje: ausente

## Menções e grupos de usuários

- [~] S-146 · P0 · Menções e grupos de usuários · Mencionar pessoa — Menção estruturada resolve pessoa por ID e gera uma notificação elegível. Catálogo, seletor e token existem em Trabalho e a notificação está pendente ([D07](EVIDENCIAS.md#d07)) · Doers hoje: parcial
- [~] S-147 · P0 · Menções e grupos de usuários · Mencionar agente — Selecionar Hermes homônimo distingue vínculo e perfil. Postagem confirmada admite um run e publica uma única resposta do perfil na thread correta ([D07](EVIDENCIAS.md#d07)) · Doers hoje: parcial
- [ ] S-148 · P0 · Menções e grupos de usuários · Menção sem acesso — Evita revelar canal privado e oferece convite somente a ator autorizado · Doers hoje: ausente
- [ ] S-149 · P1 · Menções e grupos de usuários · Referenciar canal — Digitar #canal insere link visível conforme a ACL alvo e gera zero alerta · Doers hoje: ausente
- [ ] S-150 · P1 · Menções e grupos de usuários · Mencionar todos do canal — @channel em raiz alcança membros elegíveis, confirma o alcance com seis ou mais e deduplica menção pessoal sobreposta · Doers hoje: ausente
- [ ] S-151 · P1 · Menções e grupos de usuários · Mencionar ativos — @here em raiz alcança apenas membros com presença vigente, com pausa de alerta conforme DND · Doers hoje: ausente
- [ ] S-152 · P1 · Menções e grupos de usuários · Mencionar organização — @everyone opera no canal geral, conforme papel. Coletivas em thread ou DM geram zero fanout · Doers hoje: ausente
- [ ] S-153 · P1 · Menções e grupos de usuários · Grupo de usuários — Diretório e autocomplete encontram handle de grupo ativo · Doers hoje: ausente
- [ ] S-154 · P1 · Menções e grupos de usuários · Notificar grupo — Expande membros elegíveis uma vez por evento, com deduplicação para menções sobrepostas · Doers hoje: ausente
- [ ] S-155 · P2 · Menções e grupos de usuários · Gerenciar grupo — Cria, altera membros e desativa grupo com handle estável e auditoria · Doers hoje: ausente
- [ ] S-156 · P2 · Menções e grupos de usuários · Grupo associado a canais — Configura canais padrão do grupo sem conceder acesso privado implícito · Doers hoje: ausente

## Arquivos e prévias

- [~] S-157 · P0 · Arquivos e prévias · Anexar arquivo — Seleciona arquivo, mostra progresso e envia depois de confirmação ([D05](EVIDENCIAS.md#d05)) · Doers hoje: parcial
- [~] S-158 · P0 · Arquivos e prévias · Anexo autorizado — Upload, prévia e download exigem acesso atual à conversa e ao vínculo ([D05](EVIDENCIAS.md#d05)) · Doers hoje: parcial
- [~] S-159 · P1 · Arquivos e prévias · Arrastar ou colar arquivo — Editor indica destino, permite remover da fila e mantém o texto ([D05](EVIDENCIAS.md#d05)) · Doers hoje: parcial
- [ ] S-160 · P1 · Arquivos e prévias · Enviar vários arquivos — Cada arquivo mostra progresso, erro e retry próprios antes de confirmar · Doers hoje: ausente
- [~] S-161 · P1 · Arquivos e prévias · Prévia de imagem — Abre ampliada, fecha por Escape e devolve foco à origem ([D05](EVIDENCIAS.md#d05)) · Doers hoje: parcial
- [~] S-162 · P1 · Arquivos e prévias · Prévia de texto — Arquivos pequenos suportados abrem em painel sem interpretar código ([D05](EVIDENCIAS.md#d05)) · Doers hoje: parcial
- [ ] S-163 · P1 · Arquivos e prévias · Alternativa textual de imagem — Autor salva e altera descrição acessível · Doers hoje: ausente
- [~] S-164 · P1 · Arquivos e prévias · Baixar arquivo — Nome e MIME corretos e autorização reavaliada em cada link de download ([D05](EVIDENCIAS.md#d05)) · Doers hoje: parcial
- [ ] S-165 · P1 · Arquivos e prévias · Arquivos da conversa — Lista títulos, tipos e autores autorizados e abre a origem · Doers hoje: ausente
- [ ] S-166 · P1 · Arquivos e prévias · Busca por arquivos — Pesquisa e filtra arquivos autorizados por tipo, autoria e data · Doers hoje: ausente
- [ ] S-167 · P1 · Arquivos e prévias · Prévia de link — Exibe metadados saneados, opção de dispensar e estado sem prévia · Doers hoje: ausente
- [ ] S-168 · P1 · Arquivos e prévias · Ocultar prévia — Remove somente cartão do link com revisão e sem quebrar o texto original · Doers hoje: ausente
- [ ] S-169 · P1 · Arquivos e prévias · Biblioteca de arquivos — Agrupa enviados, compartilhados e recentes conforme permissão · Doers hoje: ausente
- [ ] S-170 · P2 · Arquivos e prévias · Snippet — Publica texto de código com tipo, título e opção de download · Doers hoje: ausente
- [~] S-171 · P2 · Arquivos e prévias · Clipes de áudio e vídeo — Grava, confirma, reproduz e fornece controles acessíveis e transcrição quando disponível ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [ ] S-172 · P2 · Arquivos e prévias · Excluir vínculo do arquivo — Retira o acesso pela conversa sem apagar outras referências legítimas · Doers hoje: ausente

## Busca com modificadores

- [ ] S-173 · P0 · Busca com modificadores · Busca de mensagens — Mostra resultados autorizados com trecho, conversa e autor, com estados de erro e vazio · Doers hoje: ausente
- [ ] S-174 · P0 · Busca com modificadores · Abrir resultado — Vai ao alvo exato, carrega contexto e mantém a consulta ao voltar · Doers hoje: ausente
- [ ] S-175 · P0 · Busca com modificadores · Buscar na conversa — Ctrl/⌘+F aplica escopo da conversa atual sem perder filtro ao refinar · Doers hoje: ausente
- [ ] S-176 · P0 · Busca com modificadores · Filtrar por conversa — in: aceita canal ou direta autorizados e sugere cada destino · Doers hoje: ausente
- [ ] S-177 · P0 · Busca com modificadores · Filtrar por autor — from: aceita pessoa ou agente por ID, inclusive nomes iguais · Doers hoje: ausente
- [ ] S-178 · P1 · Busca com modificadores · Frase exata — Aspas encontram sequência contígua e preservam espaços relevantes · Doers hoje: ausente
- [ ] S-179 · P1 · Busca com modificadores · Negação — Termo com hífen ou -in:/-from: exclui o conjunto correspondente · Doers hoje: ausente
- [ ] S-180 · P1 · Busca com modificadores · Busca por prefixo — Asterisco após três caracteres retorna os prefixos esperados · Doers hoje: ausente
- [ ] S-181 · P1 · Busca com modificadores · Filtros de data — before:, after:, on: e during: usam a data civil no fuso do ator. Mês e ano cobrem intervalo fechado-aberto · Doers hoje: ausente
- [ ] S-182 · P1 · Busca com modificadores · Conversas com participante — with: localiza diretas e threads elegíveis com a pessoa · Doers hoje: ausente
- [ ] S-183 · P1 · Busca com modificadores · Somente threads — is:thread retorna replies autorizadas. Raiz, broadcast duplicado e reply sem ACL ficam fora · Doers hoje: ausente
- [ ] S-184 · P1 · Busca com modificadores · Reação específica — has::emoji: e hasmy::emoji: distinguem qualquer reação da própria · Doers hoje: ausente
- [ ] S-185 · P1 · Busca com modificadores · Somente fixadas — has:pin restringe a itens fixados visíveis · Doers hoje: ausente
- [ ] S-186 · P1 · Busca com modificadores · Somente salvos — is:saved inclui apenas itens salvos pelo ator atual · Doers hoje: ausente
- [ ] S-187 · P1 · Busca com modificadores · Combinar filtros — Combina termos e filtros e explica sintaxe inválida sem busca divergente · Doers hoje: ausente
- [ ] S-188 · P1 · Busca com modificadores · Abas de resultados — Desktop oferece Mensagens, Arquivos, Pessoas e Canais. Mobile oferece os tipos compatíveis e conserva consulta ao trocar · Doers hoje: ausente
- [ ] S-189 · P1 · Busca com modificadores · Ordenar resultados — Alterna relevância e data com desempate estável · Doers hoje: ausente
- [ ] S-190 · P1 · Busca com modificadores · Consultas recentes — Abre e apaga histórico privado de consultas executadas por ator e organização. Troca de tenant não reaproveita histórico · Doers hoje: ausente
- [ ] S-191 · P1 · Busca com modificadores · Filtro por seção — in: aceita seção privada explícita por ID, expande os destinos ainda legíveis e usa somente seções do ator · Doers hoje: ausente
- [ ] S-192 · P2 · Busca com modificadores · Criador de canvas — creator: filtra documentos autorizados pelo criador · Doers hoje: ausente
- [ ] S-193 · P2 · Busca com modificadores · Excluir bots da busca — Filtro mantém tipos de autor coerentes por fonte e escopo · Doers hoje: ausente
- [ ] S-194 · P2 · Busca com modificadores · Busca semântica — Respostas respeitam ACL atual e citam itens navegáveis · Doers hoje: ausente
- [ ] S-362 · P2 · Busca com modificadores · Sugerir criador de Canvas — Autocomplete de creator: distingue dois homônimos por ID e filtra só Canvas autorizado · Doers hoje: ausente
- [ ] S-363 · P2 · Busca com modificadores · Tipos avançados de busca — Abas de Canvas e Listas aparecem quando habilitadas, e mobile inclui Workflows quando suportados, sem expor objetos revogados · Doers hoje: ausente
- [ ] S-400 · P2 · Busca com modificadores · Traduzir mensagem — Escolha pessoal de idioma alterna tradução e original no mesmo item, sem alterar autoria ou texto compartilhado · Doers hoje: ausente
- [ ] S-401 · P2 · Busca com modificadores · Resumir canal ou arquivo — Resumo autorizado de janela de canal ou arquivo mostra fontes permitidas e indisponibilidade por capacidade ou ACL · Doers hoje: ausente
- [ ] S-402 · P2 · Busca com modificadores · Obter resposta de IA com citação — Busca global e contexto de conversa ou arquivo devolvem citações revalidadas para o ator. Ignora fonte revogada e informa quando não há fonte elegível · Doers hoje: ausente

## Ctrl+K e navegação por teclado

- [ ] S-195 · P0 · Ctrl+K e navegação por teclado · Abrir localizador — Ctrl/⌘+K abre diálogo com foco no campo e consulta útil inicial · Doers hoje: ausente
- [ ] S-196 · P0 · Ctrl+K e navegação por teclado · Selecionar por setas — Setas mudam opção ativa, Enter abre e Escape restaura o foco · Doers hoje: ausente
- [ ] S-197 · P0 · Ctrl+K e navegação por teclado · Resultados do localizador — Sugere canais, diretas, pessoas e perfis autorizados sem exposição cruzada · Doers hoje: ausente
- [ ] S-198 · P0 · Ctrl+K e navegação por teclado · Foco entre regiões — No cliente desktop F6/Shift+F6, e no web a combinação de regiões definida na UX para o sistema, percorrem regiões visíveis incluindo visão dividida quando habilitada. Host que captura a tecla mantém o caminho pelo menu · Doers hoje: ausente
- [ ] S-199 · P0 · Ctrl+K e navegação por teclado · Uso integral sem mouse — Menu, envio, seleção e fechamento têm caminho completo pelo teclado · Doers hoje: ausente
- [ ] S-200 · P1 · Ctrl+K e navegação por teclado · Recentes no localizador — Campo vazio apresenta destinos autorizados recentemente usados · Doers hoje: ausente
- [ ] S-201 · P1 · Ctrl+K e navegação por teclado · Conversa anterior ou seguinte — Alt/Option+seta segue a ordem visível e ignora seções ocultas · Doers hoje: ausente
- [ ] S-202 · P1 · Ctrl+K e navegação por teclado · Próxima não lida — Alt/Option+Shift+seta segue somente destinos não lidos · Doers hoje: ausente
- [ ] S-203 · P1 · Ctrl+K e navegação por teclado · Ações com mensagem focada — Letras da tabela UX acionam a mensagem focada sem capturar o editor · Doers hoje: ausente
- [ ] S-204 · P0 · Ctrl+K e navegação por teclado · Contorno de foco — No percurso P0 por teclado o foco segue visível em tema claro, escuro e alto contraste em todas as regiões habilitadas · Doers hoje: ausente
- [ ] S-205 · P1 · Ctrl+K e navegação por teclado · Lista de atalhos — Ctrl/⌘+/ mostra combinações por ambiente e escopo · Doers hoje: ausente
- [ ] S-206 · P2 · Ctrl+K e navegação por teclado · Navegação por teclas de workspace — Usa posições das organizações autorizadas quando os atalhos estão disponíveis · Doers hoje: ausente

## Atividade e notificações

- [~] S-207 · P0 · Atividade e notificações · Feed de atividade — O destino Atividade abre feed autorizado com origem, hora, tipo e estado. Setas e Tab percorrem entradas, e o estado vazio informa quando as fontes P0 ainda não geraram eventos ([D06](EVIDENCIAS.md#d06)) · Doers hoje: parcial
- [ ] S-208 · P0 · Atividade e notificações · Contador de atividade — Conta DM recebida, convite nativo, menção pessoal e reply em thread acompanhada por autoria/participação. Deduplica por ator/mensagem, exclui eventos revogados e atualiza entre sessões · Doers hoje: ausente
- [~] S-209 · P0 · Atividade e notificações · Abrir evento no contexto — Abre contexto exato da mensagem, thread ou convite e marca a entrada quando autorizado. Voltar restaura seleção, foco e posição no feed ([D06](EVIDENCIAS.md#d06)) · Doers hoje: parcial
- [ ] S-210 · P1 · Atividade e notificações · Filtrar atividade — Filtra menções, respostas, reações, diretas e lembretes preservando seleção. Categoria disponível sem eventos tem estado vazio e filtro indisponível tem estado próprio · Doers hoje: ausente
- [ ] S-211 · P1 · Atividade e notificações · Visualizações salvas — Cria filtros pessoais nomeados e reabre com o mesmo escopo · Doers hoje: ausente
- [ ] S-212 · P1 · Atividade e notificações · Ler ou voltar a não lido — Alteração do feed atualiza os demais dispositivos do mesmo ator · Doers hoje: ausente
- [ ] S-213 · P1 · Atividade e notificações · Dispensar e desfazer — Remove item apenas do feed pessoal e oferece ação de desfazer · Doers hoje: ausente
- [ ] S-214 · P1 · Atividade e notificações · Responder da atividade — Composer contextual envia ao destino correto e reconcilia a notificação · Doers hoje: ausente
- [ ] S-215 · P1 · Atividade e notificações · Preferência global — Escolhe tudo, diretas e menções ou silêncio com confirmação dos efeitos · Doers hoje: ausente
- [ ] S-216 · P1 · Atividade e notificações · Exceção por canal — Sobrepõe preferência global no canal sem alterar outros · Doers hoje: ausente
- [ ] S-217 · P1 · Atividade e notificações · Não perturbe — Pausa banners por intervalo sem eliminar itens válidos do feed · Doers hoje: ausente
- [ ] S-218 · P1 · Atividade e notificações · Horário de notificações — Janela por dia e fuso é respeitada também com mudança de offset · Doers hoje: ausente
- [ ] S-219 · P1 · Atividade e notificações · Banner de desktop — Só dispara com permissão concedida e abre destino ainda autorizado · Doers hoje: ausente
- [ ] S-220 · P1 · Atividade e notificações · Configurar prévia e sons — Preferência individual oculta o conteúdo ou suprime som no banner · Doers hoje: ausente
- [ ] S-221 · P2 · Atividade e notificações · Push móvel — Aplica permissão, regra de atraso e token por dispositivo com revogação · Doers hoje: ausente
- [ ] S-222 · P2 · Atividade e notificações · Palavras-chave — Gera um único alerta por mensagem elegível e permite editar termos · Doers hoje: ausente
- [ ] S-223 · P2 · Atividade e notificações · Prioridade VIP — Exceção individual aplica regra explícita durante pausa · Doers hoje: ausente
- [ ] S-224 · P2 · Atividade e notificações · Resumo por e-mail — Enfileira apenas para opt-in e exclui conteúdo sem permissão atual · Doers hoje: ausente
- [ ] S-364 · P1 · Atividade e notificações · Filtrar não lidas e limpas — Em Atividade, cada filtro classifica o mesmo item de acordo com seu estado pessoal · Doers hoje: ausente
- [ ] S-365 · P1 · Atividade e notificações · Filtrar convites e apps — Exibe eventos nativos de convite e de apps instalados por tipo sem revelar instalação de terceiro · Doers hoje: ausente
- [ ] S-366 · P1 · Atividade e notificações · Filtrar VIP ou destino — VIP filtra autores selecionados, canal e seção filtram somente destinos legíveis · Doers hoje: ausente
- [ ] S-367 · P1 · Atividade e notificações · Filtrar threads seguidas e novas postagens — Reply de thread seguida e postagem de canal com preferência ativa têm tipos distintos · Doers hoje: ausente
- [ ] S-368 · P1 · Atividade e notificações · Alternar densidade de Atividade — Modo compacto e detalhado mantêm seleção, leitura e badge durante troca e reload · Doers hoje: ausente
- [ ] S-388 · P1 · Atividade e notificações · Triar notificações em lote — Seleciona visíveis por caixa ou teclado e marca lidas ou limpa só a seleção capturada. No mobile, swipe à esquerda ou ação explícita dispensa uma entrada · Doers hoje: ausente
- [ ] S-389 · P1 · Atividade e notificações · Silêncio temporário — Canal ou DM retém preferência pessoal até mute_until, aplica a expiração na hora prevista e volta à política anterior · Doers hoje: ausente
- [ ] S-390 · P1 · Atividade e notificações · Seguir todas as threads — Preferência de canal ou DM elegível inclui replies futuras em Atividade sem expandir ACL e sem reativar threads com exceção individual · Doers hoje: ausente
- [ ] S-391 · P1 · Atividade e notificações · Contar toda mensagem não lida — Opção por canal ou DM elegível altera somente a contagem do ator e exclui mensagens próprias e destinos revogados · Doers hoje: ausente
- [ ] S-392 · P1 · Atividade e notificações · Filtrar Atividade por ator — Pessoa, perfil Hermes e app filtram por identidade estável sem confundir homônimos · Doers hoje: ausente
- [ ] S-393 · P1 · Atividade e notificações · Escolher fontes do feed — Ajusta tipos elegíveis por preferência e conversa, mantém histórico e recalcula badge autorizado entre sessões · Doers hoje: ausente

## Presença, status e perfis

- [~] S-225 · P0 · Presença, status e perfis · Perfil na conversa — Abre nome, avatar, função e tipo de ator do autor correto ([D02](EVIDENCIAS.md#d02)) · Doers hoje: parcial
- [x] S-226 · P0 · Presença, status e perfis · Identidade visual de agente — Nome, avatar e função do perfil Hermes estão no catálogo autorizado da organização ([D02](EVIDENCIAS.md#d02)) · Doers hoje: existe
- [ ] S-227 · P1 · Presença, status e perfis · Presença ativo ou ausente — Sinal decorre de sessão recente ou escolha manual, com alternativa textual · Doers hoje: ausente
- [ ] S-228 · P1 · Presença, status e perfis · Status com emoji — Agrupa texto, emoji, duração, edição e limpeza · Doers hoje: ausente
- [ ] S-229 · P1 · Presença, status e perfis · Expiração de status — Outro dispositivo vê o estado limpo após o instante devido · Doers hoje: ausente
- [ ] S-230 · P1 · Presença, status e perfis · Fuso horário no perfil — Mostra hora local quando compartilhada pelo membro · Doers hoje: ausente
- [ ] S-231 · P1 · Presença, status e perfis · Editar perfil humano — Campos públicos são atualizados com autorização e propagados nas mensagens · Doers hoje: ausente
- [ ] S-232 · P1 · Presença, status e perfis · Buscar pessoas — Diretório filtra contas e agentes acessíveis na organização · Doers hoje: ausente
- [ ] S-233 · P1 · Presença, status e perfis · Ações no perfil — Abre DM e mostra opções autorizadas, incluindo perfil do agente · Doers hoje: ausente
- [ ] S-234 · P2 · Presença, status e perfis · Status associado a reunião — Estado temporário expira corretamente e respeita disponibilidade manual · Doers hoje: ausente
- [ ] S-235 · P2 · Presença, status e perfis · Horário de trabalho — Mostra disponibilidade declarada sem confundir com presença online · Doers hoje: ausente

## Huddles

- [~] S-236 · P2 · Huddles · Iniciar sessão em canal ou DM — Mostra sala vinculada à conversa e opções de entrada segundo ACL ([D08](EVIDENCIAS.md#d08)) · Doers hoje: parcial
- [ ] S-237 · P2 · Huddles · Entrar e sair — Aceite e ACL da sessão controlam pré-entrada. Última saída encerra sessão e o link deixa de permitir entrada · Doers hoje: ausente
- [ ] S-238 · P2 · Huddles · Pré-entrada — Prévia testa dispositivos e informa permissão e erro sem publicar mídia · Doers hoje: ausente
- [ ] S-239 · P2 · Huddles · Mudo, câmera e dispositivo — Alterna, testa e anuncia estados com teclado · Doers hoje: ausente
- [ ] S-240 · P2 · Huddles · Compartilhar tela — Escolhe fonte com consentimento e participante pode encerrar a própria transmissão · Doers hoje: ausente
- [ ] S-241 · P2 · Huddles · Convite e link — Link autorizado permite iniciar ou entrar. Link privado sem acesso oferece pedido de sessão sem revelar conversa ou histórico · Doers hoje: ausente
- [ ] S-242 · P2 · Huddles · Thread da sessão — Arquivos, thread e notas persistem com ACL da conversa. Convidado somente da sessão não os consulta · Doers hoje: ausente
- [ ] S-243 · P2 · Huddles · Janela e controles persistentes — É possível navegar enquanto os controles da sessão continuam acessíveis · Doers hoje: ausente
- [ ] S-244 · P2 · Huddles · Legendas e levantar a mão — Controles acessíveis distinguem participante, fala e estado · Doers hoje: ausente
- [~] S-245 · P2 · Huddles · Notas consentidas — Transcrição ou resumo obedece autorização de gravação e da conversa ([D08](EVIDENCIAS.md#d08)) · Doers hoje: parcial
- [ ] S-372 · P2 · Huddles · Convidar só para sessão — Aceite de convidado do mesmo tenant permite entrar sem mensagens ou notas, com grant inválido ao sair · Doers hoje: ausente

## Canvases e Listas

- [~] S-246 · P2 · Canvases e Listas · Canvas de conversa — Aba abre documento vinculado ao canal ou DM com ACL adequada ([D09](EVIDENCIAS.md#d09)) · Doers hoje: parcial
- [~] S-247 · P2 · Canvases e Listas · Canvas independente — Criar, abrir, editar e compartilhar exige capacidades próprias do documento ([D09](EVIDENCIAS.md#d09)) · Doers hoje: parcial
- [~] S-248 · P2 · Canvases e Listas · Edição rica de canvas — Blocos, links, mídia e checklist fazem round-trip sem execução de conteúdo ([D09](EVIDENCIAS.md#d09)) · Doers hoje: parcial
- [~] S-249 · P2 · Canvases e Listas · Comentário ancorado — Abre, responde, resolve e reabre discussão no trecho autorizado ([D09](EVIDENCIAS.md#d09)) · Doers hoje: parcial
- [ ] S-250 · P2 · Canvases e Listas · Índice e link para seção — Navega e copia permalink estável para bloco permitido · Doers hoje: ausente
- [ ] S-251 · P2 · Canvases e Listas · Versões e restauração — Reabre versão anterior mediante revisão e preserva conteúdo posterior · Doers hoje: ausente
- [~] S-252 · P2 · Canvases e Listas · Criar lista — Cria coleção com campos tipados, ACL e atalho da conversa ([D09](EVIDENCIAS.md#d09)) · Doers hoje: parcial
- [~] S-253 · P2 · Canvases e Listas · Adicionar e editar item — Membro autorizado altera item com revisão e histórico ([D09](EVIDENCIAS.md#d09)) · Doers hoje: parcial
- [~] S-254 · P2 · Canvases e Listas · Vistas de lista — Filtra, agrupa e ordena sem alterar os dados compartilhados ([D09](EVIDENCIAS.md#d09)) · Doers hoje: parcial
- [ ] S-255 · P2 · Canvases e Listas · Comentários de item — Thread acompanha o item e respeita seu acesso · Doers hoje: ausente
- [ ] S-256 · P2 · Canvases e Listas · Arquivar item — Some da vista padrão e pode ser restaurado · Doers hoje: ausente
- [ ] S-257 · P2 · Canvases e Listas · Compartilhar lista ou canvas — Leitura, comentário e edição podem ser concedidos e revogados separadamente · Doers hoje: ausente

## Workflows, apps e bots

- [~] S-258 · P1 · Workflows, apps e bots · Diretório de ferramentas — Agrupa rotinas e apps autorizados com estado de conexão ([D10](EVIDENCIAS.md#d10)) · Doers hoje: parcial
- [~] S-259 · P1 · Workflows, apps e bots · Identidade do bot — Mensagens mostram integração ou agente autor e origem verificável ([D10](EVIDENCIAS.md#d10)) · Doers hoje: parcial
- [ ] S-260 · P1 · Workflows, apps e bots · Comandos de app — Composer lista somente comandos permitidos e abre formulário compatível · Doers hoje: ausente
- [~] S-261 · P2 · Workflows, apps e bots · Solicitar instalação — Permissão administrativa é exigida para habilitar integração e escopos ([D10](EVIDENCIAS.md#d10)) · Doers hoje: parcial
- [~] S-262 · P2 · Workflows, apps e bots · Gatilho de workflow — Horário, evento de mensagem e execução manual disparam com rastro de autoria ([D10](EVIDENCIAS.md#d10)) · Doers hoje: parcial
- [ ] S-263 · P2 · Workflows, apps e bots · Editar e publicar workflow — Rascunho e versão publicada têm revisões independentes · Doers hoje: ausente
- [ ] S-264 · P2 · Workflows, apps e bots · Formulários de workflow — Valida entradas, mostra destino e registra execução · Doers hoje: ausente
- [ ] S-265 · P2 · Workflows, apps e bots · Passos interativos — Ação de botão é verificada no servidor, com limite de uso e expiração · Doers hoje: ausente
- [~] S-266 · P2 · Workflows, apps e bots · Gerenciar execuções — Mostra progresso, falha, cancelamento e reexecução autorizada ([D10](EVIDENCIAS.md#d10)) · Doers hoje: parcial
- [ ] S-267 · P2 · Workflows, apps e bots · Modelos de workflow — Clona apenas estrutura parametrizada e mostra revisão antes de publicar · Doers hoje: ausente
- [ ] S-268 · P2 · Workflows, apps e bots · Eventos para apps — Entrega idempotente com capacidades e revogação por instalação · Doers hoje: ausente
- [ ] S-269 · P2 · Workflows, apps e bots · Excluir app desativado da interação — Revogação invalida operação nova e preserva histórico · Doers hoje: ausente
- [ ] S-396 · P2 · Workflows, apps e bots · Gatilho por reação — Adicionar emoji elegível dispara uma vez por evento e versão do workflow, apenas quando contexto e destino são autorizados · Doers hoje: ausente
- [ ] S-397 · P2 · Workflows, apps e bots · Gatilho de entrada em canal — Nova associação efetiva produz um disparo idempotente. Retry, vínculo revogado e leitura sem associação não geram efeito · Doers hoje: ausente
- [ ] S-398 · P2 · Workflows, apps e bots · Gatilho por alteração de campo — Mudança elegível de campo em Lista autorizada usa ID e revisão do evento. Replicação e replay não repetem a execução · Doers hoje: ausente
- [ ] S-399 · P2 · Workflows, apps e bots · Invocar agente no workflow — Passo permite selecionar a tuple Hermes e mapeia somente contexto legível a destino autorizado. Retry converge para a execução existente · Doers hoje: ausente

## Agentes como membros

- [x] S-270 · P0 · Agentes como membros · Identidade persistente — Organização, UUID pai e perfil Hermes identificam atores sem fallback ([D02](EVIDENCIAS.md#d02)) · Rodada 02 · O transporte compara a projeção completa, incluindo autores e membros com vínculo e perfil, depois de reabrir a mesma partição sem reseed. O teste da autoridade rejeita perfil e vínculo divergentes. [Revisão 02](revisoes/rodada-02.md).
- [x] S-271 · P0 · Agentes como membros · Agente na lista de membros — Perfil associado aparece ao lado de humanos. PR #66 já resolve autoria por catálogo e a associação ao canal segue pendente ([D03](EVIDENCIAS.md#d03)) · Rodada 02 · Playwright abre Membros em desktop e mobile e distingue os perfis editoriais e operacionais de Ari. A API devolve tipo, vínculo e perfil. [Capturas](PROGRESSO.md#capturas-da-rodada-02).
- [ ] S-272 · P0 · Agentes como membros · Adicionar e remover agente — Gerente autorizado aplica associação a exatamente um perfil · Doers hoje: ausente
- [~] S-273 · P0 · Agentes como membros · Agente em DMs e grupos — Histórico compartilhado conserva autoria e destinatários de cada perfil ([D04](EVIDENCIAS.md#d04)) · Doers hoje: parcial
- [ ] S-274 · P0 · Agentes como membros · Receber menção — Uma entrada autorizada com link e contexto mínimo chega somente ao perfil citado. Notificação e entrega de evento ainda ausentes ([D07](EVIDENCIAS.md#d07)) · Doers hoje: ausente
- [~] S-275 · P0 · Agentes como membros · Enviar com autoria própria — UI mostra perfil autenticado e histórico distingue humano, Hermes e app ([D04](EVIDENCIAS.md#d04)) · Doers hoje: parcial
- [ ] S-276 · P1 · Agentes como membros · Perfil com capacidades — Distingue publicado, indisponível e revogado com ações reais · Doers hoje: ausente
- [ ] S-277 · P1 · Agentes como membros · Gerenciar reação de agente — Perfil pode adicionar ou remover a própria reação · Doers hoje: ausente
- [ ] S-278 · P1 · Agentes como membros · Notificação e leitura de agente — Cursor e alertas são do perfil e não alteram leitura do operador · Doers hoje: ausente
- [ ] S-279 · P1 · Agentes como membros · Delegação entre perfis no grupo — Exibe perfil delegante e executor no cartão de delegação do grupo legado. Fixture de #61 é semente restrita ao piloto ([D04](EVIDENCIAS.md#d04)) · Doers hoje: ausente
- [ ] S-280 · P1 · Agentes como membros · Revisão privada em canal legado — No fluxo marketing de #66, mensagem de revisão privada em canal legado é visível somente a quem enviou e a quem revisa. Fixture da semente comprova a regressão exigida ([D03](EVIDENCIAS.md#d03)) · Doers hoje: ausente
- [~] S-281 · P0 · Agentes como membros · Criar tarefa da mensagem — Botão Criar tarefa e operação de agente usam revisão da origem e intenção estável. Retornam o mesmo ID/link autorizado no retry para o provedor de tarefas escolhido ([D12](EVIDENCIAS.md#d12)) · Doers hoje: parcial

## Tempo real e indicadores

- [~] S-282 · P0 · Tempo real e indicadores · Novas mensagens sem recarga — Segunda sessão recebe a mudança autorizada e confirma um único item ([D06](EVIDENCIAS.md#d06)) · Doers hoje: parcial
- [ ] S-283 · P0 · Tempo real e indicadores · Ordenação e deduplicação — Mensagens recebidas fora de ordem convergem sem saltos de âncora · Doers hoje: ausente
- [~] S-284 · P0 · Tempo real e indicadores · Reconectar e recuperar — Retoma do cursor ou recarrega projeção se o intervalo expirou ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [ ] S-285 · P0 · Tempo real e indicadores · Contador de conversa — Contador distingue a marca manual e o total automático. Exclui mensagens próprias e revogadas e aplica a política de contagem dos destinos silenciados · Doers hoje: ausente
- [ ] S-286 · P0 · Tempo real e indicadores · Linha de não lidas — Exibe fronteira manual, quando presente, ou primeira não lida automática. Entrada, scroll e reconexão conservam a marca manual · Doers hoje: ausente
- [ ] S-287 · P1 · Tempo real e indicadores · Digitando — Indicador transitório por destino tem expiração e não sobrevive à saída · Doers hoje: ausente
- [ ] S-288 · P1 · Tempo real e indicadores · Fronteira sincronizada — Leitura automática avança apenas a fronteira automática. Ação explícita com revisão atual limpa a marca sincronizada. Corrida em outra aba não apaga uma marca manual mais nova · Doers hoje: ausente
- [ ] S-289 · P1 · Tempo real e indicadores · Tudo não lido — Visão agrupa não lidas por conversa autorizada e permite limpar individualmente · Doers hoje: ausente
- [ ] S-290 · P1 · Tempo real e indicadores · Limpar tudo — Aplica leitura em lote no limite conhecido e conserva mensagens mais novas · Doers hoje: ausente
- [ ] S-291 · P1 · Tempo real e indicadores · Nova mensagem fora da viewport — Contador oferece salto ao fim sem mover quem lê o histórico · Doers hoje: ausente
- [ ] S-292 · P1 · Tempo real e indicadores · Fila ao perder conectividade — Exibe estagnação, tenta reconexão e preserva o rascunho original · Doers hoje: ausente
- [ ] S-293 · P2 · Tempo real e indicadores · Diagnóstico de transporte — Operador autorizado vê atraso e reconexões sem conteúdo de mensagens · Doers hoje: ausente
- [ ] S-369 · P1 · Tempo real e indicadores · Ordenar e filtrar Não lidas — Ordena por atividade recente ou ordem lateral e filtra seção pessoal sem deslocar a seleção · Doers hoje: ausente
- [ ] S-370 · P1 · Tempo real e indicadores · Recolher grupos e atualizar — Grupo recolhe sem marcar leitura e atualização da fila conserva seleção ainda elegível · Doers hoje: ausente
- [ ] S-371 · P1 · Tempo real e indicadores · Desfazer leitura em lote — Desfaz lote na fronteira anterior até dez segundos inclusive, janela Doers. Aos dez segundos mais 1 ms, não restaura. Preserva eventos novos e revisões posteriores · Doers hoje: ausente

## Permissões e administração

- [~] S-294 · P0 · Permissões e administração · Limite de organização — Leitura, escrita, evento, preview e busca testam organização no servidor ([D02](EVIDENCIAS.md#d02)) · Rodada 02 · Partição validada no HTTP, handshake Unix e leituras do broker em `backend.test_communication_transport`. Anexos, preview, busca e mutações ainda precisam da prova própria.
- [~] S-295 · P0 · Permissões e administração · Viewer somente leitura — A UI indica bloqueio e chamadas de escrita são recusadas pelo servidor ([D02](EVIDENCIAS.md#d02)) · Rodada 02 · Playwright e jsdom comprovam modo somente leitura, sem ações de escrita. `backend.test_communication_transport` recusa POST. A superfície nativa permanece fechada para escrita até a 03B.
- [x] S-296 · P0 · Permissões e administração · Papel combinado com associação — Owner da organização não ganha acesso implícito a DM ou canal privado · Rodada 02 · `test_reads_members_chronology_and_acl_for_both_bindings_and_viewer` recusa histórico privado e roster de DM a um owner fora das associações.
- [~] S-297 · P0 · Permissões e administração · Backend valida cada ação — Caminho direto e troca de destino reavaliam política e ator · Rodada 02 · `backend.test_communication_transport` revalida membership antes do retorno, conversa em cada leitura e perfil no broker. As mutações seguem as próximas ondas.
- [~] S-298 · P0 · Permissões e administração · Auditoria de mutações — Operação, ator completo, alvo, revisão e resultado ficam auditáveis sem corpo ([D02](EVIDENCIAS.md#d02)) · Doers hoje: parcial
- [ ] S-299 · P1 · Permissões e administração · Gerenciar políticas de canal — Owner define criação, convite e postagem com efeitos explicáveis · Doers hoje: ausente
- [ ] S-300 · P0 · Permissões e administração · Remover acesso — Revogação de membro invalida evento e cursor aberto, recibo, preview, download e cache com associação anterior · Doers hoje: ausente
- [ ] S-301 · P1 · Permissões e administração · Convidado restrito — Membro convidado só consulta os canais específicos autorizados · Doers hoje: ausente
- [~] S-302 · P1 · Permissões e administração · App com escopos — Identidade técnica tem uma instalação revogável com permissões delimitadas ([D10](EVIDENCIAS.md#d10)) · Doers hoje: parcial
- [ ] S-303 · P1 · Permissões e administração · Relatar mensagem — Flag para análise autorizada sem ampliar visibilidade aos demais membros · Doers hoje: ausente
- [ ] S-304 · P2 · Permissões e administração · Retenção por política — Configuração preserva histórico nesta fase e permite simular elegibilidade · Doers hoje: ausente
- [ ] S-305 · P2 · Permissões e administração · Exportação controlada — Exporta somente o escopo permitido com auditoria e aprovação aplicável · Doers hoje: ausente
- [ ] S-306 · P2 · Permissões e administração · Visão de auditoria — Filtra eventos estruturados por intervalo, recurso, ator e ação · Doers hoje: ausente
- [ ] S-307 · P2 · Permissões e administração · Administrar conexão externa — Aceite, organização dona e desconexão são administrados no Slack Connect. Adapter expõe somente o que a conexão verificada autoriza e o nativo preserva isolamento · Doers hoje: ausente

## Mobile

- [~] S-308 · P0 · Mobile · Navegação móvel — A 390 px as telas principais abrem em pilha com voltar e rascunhos preservados ([D01](EVIDENCIAS.md#d01)) · Doers hoje: parcial
- [~] S-309 · P0 · Mobile · Composer e teclado virtual — Enviar e editar ficam visíveis com teclado, safe areas e mudança de orientação ([D05](EVIDENCIAS.md#d05)) · Doers hoje: parcial
- [ ] S-310 · P0 · Mobile · Thread em tela própria — Botão voltar devolve foco e posição à mensagem raiz · Doers hoje: ausente
- [ ] S-311 · P0 · Mobile · Menu por toque — Toque prolongado e botão explícito mostram as mesmas ações autorizadas · Doers hoje: ausente
- [ ] S-312 · P1 · Mobile · Navegação inferior — Atalhos principais e badges respeitam área segura sem tapar o composer · Doers hoje: ausente
- [ ] S-313 · P1 · Mobile · Catch-up — No mobile, swipe à direita ou botão marca o conjunto capturado da conversa. Swipe à esquerda avança sem escrever. Atualização sem salto na fila aberta e desfazer são escolhas Doers · Doers hoje: ausente
- [ ] S-314 · P1 · Mobile · Buscar e refinar no mobile — Filtros persistem entre lista, resultado e retorno · Doers hoje: ausente
- [ ] S-315 · P1 · Mobile · Acessibilidade móvel — Fluxo de envio, leitura e ação funciona com VoiceOver e TalkBack · Doers hoje: ausente
- [ ] S-316 · P1 · Mobile · Alvos de toque — Ações principais têm pelo menos 44 px e preservam a densidade de informação · Doers hoje: ausente
- [ ] S-317 · P1 · Mobile · Anexar do dispositivo — Cancelar picker nativo retorna ao composer intacto · Doers hoje: ausente
- [ ] S-318 · P2 · Mobile · Compartilhamento do sistema — Recebe ou compartilha arquivo conforme capacidade e confirma o destino · Doers hoje: ausente
- [ ] S-319 · P2 · Mobile · Retomar notificação — Deep link abre no tenant correto ou informa indisponibilidade sem revelar conteúdo · Doers hoje: ausente
- [ ] S-373 · P1 · Mobile · Apagar rascunhos em lote — Multisseleção confirma remoção apenas dos rascunhos escolhidos e preserva rascunhos com revisão alterada · Doers hoje: ausente

## Atalhos

- [ ] S-320 · P0 · Atalhos · Preferência de atuação do teclado — Atalhos de região conflitam de modo previsível com SO, navegador e IME · Doers hoje: ausente
- [ ] S-321 · P1 · Atalhos · Menu global em slash — Botão de atalhos e barra no composer abrem ações autorizadas, com busca, recentes e parâmetros. Navegação pelo menu funciona com IME e sem envio implícito · Doers hoje: ausente
- [ ] S-322 · P1 · Atalhos · Comandos de conversa — Explorar canais e arquivos, Pessoas, abrir diretas, navegar, silenciar ou sair usam capacidades equivalentes. /join é alias Doers, condicionado à associação elegível · Doers hoje: ausente
- [ ] S-323 · P1 · Atalhos · Comandos de edição de canal — Criar, arquivar, renomear, editar tópico e descrição exigem alvo explícito, revisão aplicável e política de canal · Doers hoje: ausente
- [ ] S-324 · P1 · Atalhos · Comandos de mensagem — Nova mensagem, envio para canal, lembretes e salvos funcionam com destino visível e validação · Doers hoje: ausente
- [ ] S-325 · P1 · Atalhos · Comandos de preferências — DND, status e notificações resolvem somente o ator corrente · Doers hoje: ausente
- [ ] S-326 · P2 · Atalhos · Comandos avançados — Huddle, snippet, downloads, workflow, tema, /expand e /collapse aparecem apenas quando a capacidade e o escopo admitem a ação · Doers hoje: ausente
- [ ] S-327 · P2 · Atalhos · Atalhos contextuais de apps — Escolher ação de mensagem transmite apenas referência autorizada ao app habilitado · Doers hoje: ausente

## Agentes nativos

- [ ] S-328 · P0 · Agentes nativos · Resolução do provedor — As cinco operações passam pelo registry guiado por organization_tool_preferences · Doers hoje: ausente
- [ ] S-329 · P0 · Agentes nativos · Sem fallback de integração — Configuração externa sem verificação devolve ProviderNotConnected e nenhum registro nativo · Doers hoje: ausente
- [~] S-330 · P0 · Agentes nativos · Listar canais para agente — doers_chat_list_channels devolve Page opaca, cursor e somente destinos legíveis · Rodada 02 · A chamada em processo com sessão e seleção de provedor sintéticas retorna página e cursor autorizados. Faltam registro no runtime Hermes, resolução pelo registry e precondições tipadas por destino. [Revisão 02](revisoes/rodada-02.md).
- [ ] S-331 · P0 · Agentes nativos · Ler conversa e thread por agente — doers_chat_read_messages pagina e valida canal mais thread para o perfil · Doers hoje: ausente
- [ ] S-332 · P0 · Agentes nativos · Enviar por API — doers_chat_post_message recebe destino, revisão lida e tokens de menção, passa pelo registry e retorna Message. POST de canal de #66 é insumo e aceita text, parent_id e chave ([D03](EVIDENCIAS.md#d03)) · Doers hoje: ausente
- [ ] S-333 · P0 · Agentes nativos · Reagir por API — doers_chat_react recebe revisões lidas da conversa e da mensagem, usa chave idempotente e adiciona uma única reação do perfil · Doers hoje: ausente
- [ ] S-334 · P0 · Agentes nativos · Buscar por API — doers_chat_search_messages aceita filtros da busca e respeita ACL do perfil · Doers hoje: ausente
- [~] S-335 · P0 · Agentes nativos · Revisão otimista nas mutações — Entrada real do agente leva revisões da leitura pelo registry ao adapter. Versão antiga dá 409, vigente grava uma vez e ausência de precondição verificável recusa sem efeito, no nativo e no fake externo ([D02](EVIDENCIAS.md#d02)) · Doers hoje: parcial
- [~] S-336 · P0 · Agentes nativos · Recibo idempotente — Repetir solicitação autorizada devolve o resultado original, e payload distinto com mesma chave falha ([D03](EVIDENCIAS.md#d03)) · Doers hoje: parcial
- [~] S-337 · P0 · Agentes nativos · Validação de ator Hermes — Identidade nova é verificada no broker e perfil inválido jamais recua para raiz ([D02](EVIDENCIAS.md#d02)) · Rodada 02 · O broker testa registro e home exatos e a partição rejeita perfil ausente. Falta conectar a validação à sessão do runtime Hermes e exercitar um perfil válido somente no outro vínculo. [Revisão 02](revisoes/rodada-02.md).
- [~] S-338 · P0 · Agentes nativos · Auditoria do ator Hermes — Escrita registra organização, vínculo, perfil, solicitação e resultado sem copiar texto ([D02](EVIDENCIAS.md#d02)) · Doers hoje: parcial
- [ ] S-339 · P0 · Agentes nativos · Revogação no replay — Recibo, busca e evento deixam de revelar dados quando o ator perde acesso · Doers hoje: ausente
- [ ] S-340 · P1 · Agentes nativos · Operar canais e diretas nativas — Agente autorizado cria, entra, sai, convida e arquiva pelo mesmo domínio da UI · Doers hoje: ausente
- [ ] S-341 · P1 · Agentes nativos · Editar, excluir e encaminhar por API — Cada ação exige a capacidade e a revisão do mesmo recurso usado na UI · Doers hoje: ausente
- [ ] S-342 · P1 · Agentes nativos · Fixar, salvar e lembrar por API — Escopos compartilhado e pessoal mantêm regras e revisões independentes · Doers hoje: ausente
- [ ] S-343 · P1 · Agentes nativos · Agendar por API — Valida fuso, horário, membro, revisão e idempotência com execução única · Doers hoje: ausente
- [ ] S-344 · P1 · Agentes nativos · Acompanhar threads e leitura por API — Seguir, marcar e retomar eventos alteram somente estados permitidos do perfil · Doers hoje: ausente
- [ ] S-345 · P1 · Agentes nativos · Operar anexos por API — Upload, metadados, leitura/download, prévia e compartilhamento usam a mesma ACL da UI. Agente perde acesso junto com o usuário revogado e ganha a revisão do anexo elegível · Doers hoje: ausente
- [ ] S-346 · P1 · Agentes nativos · Configurar perfil e navegação por API — Preferências individuais de status, seções, filtros e notificações usam revisão · Doers hoje: ausente
- [ ] S-347 · P1 · Agentes nativos · Paginação estável e limites — Página omitida usa limites do contrato e cursor de outro escopo recebe erro estruturado · Doers hoje: ausente
- [ ] S-348 · P1 · Agentes nativos · Erros estruturados — Permissão, falta de conexão, conflito e indisponibilidade são mapeados para tipos do contrato · Doers hoje: ausente
- [ ] S-349 · P1 · Agentes nativos · Paridade de capacidades — Cada leitura autorizada ou ação persistente da UI mapeia a operação estruturada, alvo, revisão, capacidade e prova de agente na própria onda · Doers hoje: ausente
- [ ] S-350 · P2 · Agentes nativos · Operações avançadas por API — Workflows, documentos, listas e metadados de huddles conservam ACL e identidade ao serem habilitados · Doers hoje: ausente
- [ ] S-374 · P0 · Agentes nativos · Comando nativo de Criar tarefa — Agente usa task.create_from_message no mesmo domínio da UI e recebe task_id a partir do provedor de tarefas verificado · Doers hoje: ausente
- [ ] S-375 · P0 · Agentes nativos · Executar Hermes apenas uma vez — Execute _enqueue e _finish reais em SQLite com Hermes falso na borda nativa. Reentrega e perda de recibo conservam um run e uma resposta. Conclusão tem zero efeitos implícitos de Trabalho · Doers hoje: ausente
- [~] S-376 · P0 · Agentes nativos · Aplicar gate de piloto — Gate retirado em espera ativa e job com lease invalida a geração e bloqueia saída atrasada. Hash mostra indisponibilidade e contexto HTTP dá 404. Restaurar gate lê novo snapshot do mesmo banco · Rodada 02 · `test_revocation_wakes_poll_blocks_leased_worker_and_reopens_same_database` confirma revogação na barreira SQLite, 404 no poll e no contexto, recusa de lease anterior e reabertura com snapshot novo. Playwright e jsdom confirmam limpeza e resposta tardia descartada. Worker e entrega reais de Hermes seguem 11B/11C.
- [~] S-377 · P0 · Agentes nativos · Escolher partição de Comunicação — Dois bindings da org compartilham timeline e recibos. Org alheia é isolada. Poll sem eventos retorna 200 antes do timeout e socket ausente retorna 503 · Rodada 02 · `backend.test_communication_transport` comprova dois bindings na mesma timeline, recusa de partição diferente, 200 vazio após 8 s e 503 sem socket. A prova de recibos compartilhados depende da 03A.
- [ ] S-378 · P0 · Agentes nativos · Distinguir indisponibilidade no registry — Externo sem verificação retorna ProviderNotConnected. Externo verificado sem operação ou precondição atômica retorna ProviderUnavailable. Ambos sem escrita, inclusive na Doers · Doers hoje: ausente
- [~] S-403 · P0 · Agentes nativos · Descobrir participantes por API — Ferramenta de leitura retorna roster paginado da conversa e revisão, distinguindo perfil Hermes de homônimo. Terceiro e cursor de outra ACL falham · Rodada 02 · A porta exercitada em teste pagina membros tipados. Ao mudar a associação, a revisão retornada pode ficar igual e o cursor antigo é aceito. A ferramenta ainda está fora do runtime Hermes. [Revisão 02](revisoes/rodada-02.md).
- [ ] S-404 · P1 · Agentes nativos · Publicar reply existente por API — Comando do agente publica referência com as revisões lidas de conversa, raiz e reply e não cria nova resposta · Doers hoje: ausente
- [ ] S-405 · P1 · Agentes nativos · Agendar encaminhamento por API — Agenda forward com origem e destino versionados pelo mesmo domínio da UI. Revogar origem após admissão impede a entrega · Doers hoje: ausente
