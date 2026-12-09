# Paridade do Espaço de trabalho

O checklist parte do checkout local Doers em `b2ee2bf`. Os branches candidatos à integração aparecem no [ledger](EVIDENCIAS.md#estado-da-doers). `[x]` indica que o critério delimitado tem implementação identificada no checkout, `[~]` indica cobertura incompleta e `[ ]` indica que a busca no checkout não confirmou a função. O ledger identifica fontes documentais por seção. As marcas revistas na implementação citam testes executados e capturas. O restante conserva o levantamento de código do ledger. Consulte o [histórico de rodadas](PROGRESSO.md) para distinguir as provas executadas. IDs novos são anexados à área correspondente e os IDs existentes seguem estáveis entre as rodadas.

## Navegação e barra lateral

Referências no [ledger](EVIDENCIAS.md) · `D01`, `D14`, `D24`

- [x] N-001 · P0 · Navegação e barra lateral · Entrada pelo app — Abrir Espaço de trabalho na navegação Doers e restaurar o último destino autorizado após reload · Rodada 01, correção — `workspace-round-one.browser.mjs` comprova recarga de destino salvo e retorno à raiz quando a página fica indisponível, com atualização da rota e da preferência em 1440 e 390 px.
- [~] N-002 · P0 · Navegação e barra lateral · Barra lateral persistente — Alternar documento, base e inbox com seleção, ordem e scroll da árvore preservados · Rodada 01 — `tests/workspace-round-one.browser.mjs` preserva a árvore, a seleção e a posição no ciclo documento → base → documento. Caixa de entrada pendente.
- [x] N-003 · P0 · Navegação e barra lateral · Árvore de páginas — Expandir e recolher pais com contagem só de filhos autorizados e estado persistido por usuário · Rodada 01, correção — `workspace-navigation.dom.test.mjs` e `workspace-round-one.browser.mjs` exibem e contam as filhas de páginas livres e de registros autorizados, com expansão persistida. A herança de permissões por página segue N-250.
- [x] N-004 · P0 · Navegação e barra lateral · Trilha de ancestrais — Abrir o pai pelo breadcrumb e voltar para o documento sem editar seu conteúdo · Rodada 01 — `tests/workspace-pages.browser.mjs` comprova retorno pelo breadcrumb e reabertura.
- [x] N-005 · P0 · Navegação e barra lateral · Ação de criar na árvore — Criar página sob o nó acionado, abrir título editável e voltar sem entrada duplicada · Rodada 01, correção — O `+` abre uma filha Sem título com foco para editar. DOM e Playwright verificam a revisão da coleção, a recuperação de conflito e a repetição com a mesma chave após perda da confirmação.
- [x] N-006 · P0 · Navegação e barra lateral · Lateral redimensionável — `workspace-round-two.browser.mjs` mede 248 px iniciais, limites de 208–352 px, passos de 16/32 px, arraste e restauração após recarga. `workspace-navigation.dom.test.mjs` verifica isolamento por ator, organização, vínculo e perfil.
- [x] N-007 · P0 · Navegação e barra lateral · Recolher e reabrir lateral — `workspace-round-two.browser.mjs` alterna por botão e Mod+barra invertida, mantendo seleção, scroll e foco no último link. O teste DOM verifica o retorno de foco pelo botão.
- [x] N-008 · P0 · Navegação e barra lateral · Histórico de navegação — `workspace-round-two.browser.mjs` usa Voltar e Avançar em páginas e views, recupera scroll vertical do documento e horizontal da tabela e do quadro. `workspace-database-navigation.dom.test.mjs` verifica fallback de view fora do catálogo da base.
- [~] N-009 · P1 · Navegação e barra lateral · Seletor de organização — Trocar entre organizações autorizadas sem misturar rotas, cache ou favoritos e restaurar preferências de cada uma. O seletor valida a organização e recarrega o catálogo, faltam favoritos e restauração por organização (evidência `dist/live.js` e `backend/app.py`) · Doers hoje: parcial
- [ ] N-010 · P0 · Navegação e barra lateral · Favoritos — Favoritar e desfavoritar página, ordenar atalhos e atualizar em duas sessões do mesmo ator · Doers hoje: ausente
- [ ] N-011 · P1 · Navegação e barra lateral · Recentes — Reabrir os últimos documentos autorizados, ordenados por visita própria · Doers hoje: ausente
- [ ] N-012 · P1 · Navegação e barra lateral · Compartilhadas e Privadas — Exibir seções conforme visibilidade real, sem emitir metadados de páginas alheias · Doers hoje: ausente
- [ ] N-013 · P1 · Navegação e barra lateral · Menu contextual na árvore — Teclado e ponteiro acessam renomear, copiar link, mover e enviar à lixeira conforme capacidade · Doers hoje: ausente
- [ ] N-014 · P1 · Navegação e barra lateral · Mover por arraste na árvore — Destacar destino e rejeitar ciclo e destino sem acesso antes de confirmar · Doers hoje: ausente
- [ ] N-015 · P1 · Navegação e barra lateral · Área inicial — Mostrar recentes, favoritos e atalhos com retorno à página anterior. O destino Minhas tarefas abre a agregação de N-365 · Doers hoje: ausente
- [x] N-016 · P1 · Navegação e barra lateral · Abrir em nova aba — `workspace-round-two.browser.mjs` abre pela árvore com Mod+clique e por Ações da página → Abrir em nova aba. A aba de origem mantém URL, seleção e scroll. A nova aba resolve o mesmo escopo após login próprio.
- [ ] N-017 · P2 · Navegação e barra lateral · Personalizar navegação — Reordenar e ocultar seções pessoais, limitar raízes visíveis e persistir o limite com reload isolado por seção e ator · Doers hoje: ausente
- [ ] N-018 · P2 · Navegação e barra lateral · Alternar abas em desktop — Ctrl+Tab e Ctrl+Shift+Tab avançam/retrocedem em host desktop compatível. Reabrir a última fechada e manter histórico por aba. Na web, usar ações de aba do navegador · Doers hoje: ausente
- [ ] N-019 · P2 · Navegação e barra lateral · Biblioteca e painel Mais — Depois do limite configurado, abrir Mais da própria seção com filtro, paginação ACL e retorno de foco ao acionador · Doers hoje: ausente
- [ ] N-020 · P2 · Navegação e barra lateral · Abas personalizadas da lateral — Criar, renomear e remover aba pessoal, fixar view ou atalho autorizado sem mudar origem. Limitar a seis abas, três views fixadas, 25 atalhos e 25 seções por aba. Manter a última aba · Doers hoje: ausente
- [ ] N-021 · P2 · Navegação e barra lateral · Predefinição de navegação — Publicar ordenação inicial como owner ou agente delegado. Quem herda recebe nova ordem, quem personalizou mantém a sua e restaurar volta a seguir o padrão publicado · Doers hoje: ausente
- [ ] N-369 · P1 · Navegação e barra lateral · Views na árvore — Expandir uma base revela views autorizadas. Seleção, deep link com ID da view e breadcrumb persistem em reload e ao voltar · Doers hoje: ausente
- [ ] N-417 · P2 · Navegação e barra lateral · Catálogo de predefinições laterais — Administrador cria, renomeia, reordena e arquiva presets padrão ou opcionais com revisão. Membro adiciona opcional e restaura versão publicada, sem perder preferências de terceiros · Doers hoje: ausente

## Páginas

Referências no [ledger](EVIDENCIAS.md) · `D02`, `D03`, `D20`, `D21`

- [x] N-022 · P0 · Páginas · Página livre — Criar página sem registro de tarefa e reabrir corpo persistido · Rodada 01 — `tests/workspace-round-one.browser.mjs` e `backend/test_office_workspace_pages.py` comprovam página livre com corpo persistido.
- [x] N-023 · P0 · Páginas · Subpágina — Criar filha com pai válido e navegar pela mesma árvore · Rodada 01, correção — `workspace-round-one.browser.mjs` cria filha de registro e reabre pela árvore após recarregar. `workspace-pages.browser.mjs` cobre o fluxo de páginas livres.
- [x] N-024 · P0 · Páginas · Registro como página — Abrir linha com título, propriedades e corpo editável que persiste ao reabrir · Rodada 01 — `tests/workspace-linked-records.browser.mjs` comprova edição compartilhada do registro em página completa.
- [x] N-025 · P0 · Páginas · Renomear página — Editar título no lugar e atualizar breadcrumb após confirmação · Rodada 01 — `tests/workspace-round-one.browser.mjs` comprova edição, salvamento no SQLite e atualização do breadcrumb.
- [~] N-026 · P0 · Páginas · Mover página — Mover subárvore autorizada dentro do mesmo binding com prévia de visibilidade, ID estável e prevenção de ciclos. A tentativa entre bindings segue N-390 (evidência `backend/office_workspace_pages.py`) · Doers hoje: parcial
- [~] N-027 · P0 · Páginas · Autosave — Digitar, receber confirmação e manter rascunho através de navegação, reload e resposta perdida · Rodada 01 — `tests/workspace-round-one.browser.mjs` comprova título e corpo após reload. A recuperação de resposta perdida da edição segue na onda 09.
- [~] N-028 · P0 · Páginas · Link estável de página — `workspace-round-two.browser.mjs` comprova endereço canônico de página e registro e recarga de URL legada por ID. `workspace-round-one.browser.mjs` reabre outro perfil e organização e recusa perfil indisponível. `test_explicit_navigation_profile_links_free_pages_and_records_in_the_authorized_binding` e a matriz de ferramentas em `test_office_workspace_pages.py` verificam os links da API e do Hermes. Endereços para blocos seguem N-104.
- [ ] N-029 · P1 · Páginas · Duplicar página — Copiar subárvore com IDs novos, remapeando links internos e mantendo permissões explícitas fora da cópia · Doers hoje: ausente
- [~] N-030 · P1 · Páginas · Página vazia — Focar título/corpo e oferecer criação de base ou uso de template só enquanto vazia · Rodada 01 — `tests/workspace-round-one.browser.mjs` comprova foco no título após criar e entrada no corpo por Enter. Templates e criação de base a partir do corpo vazio pendentes.
- [ ] N-031 · P1 · Páginas · Bloqueio de edição — Impedir mudanças enquanto bloqueada, mantendo leitura e ação autorizada de desbloqueio · Doers hoje: ausente
- [ ] N-032 · P1 · Páginas · Conversão página e bloco — Transformar bloco elegível em página e preservar corpo, posição e referência · Doers hoje: ausente
- [ ] N-033 · P1 · Páginas · Mover página para base — Converter em registro com mapeamento ou aviso de propriedade incompatível · Doers hoje: ausente
- [ ] N-034 · P2 · Páginas · Wiki e verificação — Exibir o responsável e a vigência do selo na página acessível sem ampliar grants. Selo expirado ou revogado desaparece · Doers hoje: ausente
- [ ] N-390 · P1 · Páginas · Proteger movimento entre bindings — Mover entre bindings devolve erro antes de gravar. Deep link legado, relações e histórico sobrevivem ao movimento no binding original. Retry após revogação de qualquer escopo não expõe recibo ou destino · Doers hoje: ausente
- [ ] N-401 · P2 · Páginas · Apresentar página — Desktop/web abrem pelo menu, atalho ou bloco e exibem abertura com título/ícone e três seções separadas por divisores. Setas navegam e Escape restaura foco e scroll · Doers hoje: ausente
- [ ] N-402 · P2 · Páginas · Converter página em wiki — Converter e desfazer uma página independente com Início, Todas e Minhas, mantendo IDs, ACL, conteúdo e links em duas sessões · Doers hoje: ausente
- [ ] N-403 · P2 · Páginas · Gerir responsáveis de wiki — Atribuir e trocar responsável humano/Hermes com revisão. Minhas muda para o principal correto e dono anterior perde a capacidade que vinha só da propriedade · Doers hoje: ausente
- [ ] N-404 · P2 · Páginas · Verificar e revogar — Verificar com prazo ou permanentemente, remover selo, avisar o responsável uma vez ao vencer e refletir vigência em busca e menções sob ACL · Doers hoje: ausente
- [ ] N-405 · P2 · Páginas · Verificar fora de wiki — Configurar responsável de página avulsa ou propriedades Verificação/Proprietário de base comum. Painel autorizado filtra por título, responsável e área · Doers hoje: ausente

## Editor e blocos

Referências no [ledger](EVIDENCIAS.md) · `D02`, `D04`, `D16`, `W11`, `D19`, `D23`, `W13`

- [x] N-035 · P0 · Editor e blocos · Parágrafo — Digitar texto em bloco e recuperar após gravar · Rodada 01 — `tests/workspace-round-one.browser.mjs` comprova o parágrafo reaberto após salvar.
- [x] N-036 · P0 · Editor e blocos · Título H1 — Inserir H1 no menu e preservar semântica na leitura (evidência `src/task-page-blocks.js`) · Doers hoje: existe
- [x] N-037 · P0 · Editor e blocos · Título H2 — Inserir H2 no menu e preservar semântica na leitura (evidência `src/task-page-blocks.js`) · Doers hoje: existe
- [x] N-038 · P0 · Editor e blocos · Título H3 — Inserir H3 no menu e preservar semântica na leitura (evidência `src/task-page-blocks.js`) · Doers hoje: existe
- [x] N-039 · P0 · Editor e blocos · Lista com marcadores — Suportar lista aninhada em documento e restaurar ordem (evidência `src/task-page-editor.js`) · Doers hoje: existe
- [x] N-040 · P0 · Editor e blocos · Lista numerada — Renderizar ordem após inserir e remover itens (evidência `src/task-page-editor.js`) · Doers hoje: existe
- [x] N-041 · P0 · Editor e blocos · Lista de tarefas — Marcar item, aninhar e persistir checked (evidência `src/task-page-editor.js`) · Doers hoje: existe
- [x] N-042 · P0 · Editor e blocos · Lista recolhível — Alternar abertura com teclado e renderizar filhos (evidência `src/workspace-sections.js`) · Doers hoje: existe
- [~] N-043 · P1 · Editor e blocos · Títulos recolhíveis — Inserir H1/H2/H3 recolhível pelo menu e manter heading semântico com conteúdo filho (evidência `src/workspace-sections.js`) · Doers hoje: parcial
- [x] N-044 · P0 · Editor e blocos · Citação — Inserir e reabrir citação com conteúdo textual (evidência `src/task-page-blocks.js`) · Doers hoje: existe
- [x] N-045 · P0 · Editor e blocos · Divisor — Inserir separador sem texto e preservar entre blocos (evidência `src/task-page-blocks.js`) · Doers hoje: existe
- [ ] N-046 · P1 · Editor e blocos · Destaque em bloco — Escolher ícone e cor para um destaque que aceita blocos filhos · Doers hoje: ausente
- [x] N-047 · P0 · Editor e blocos · Tabela simples — Editar células de uma tabela de documento sem criar banco de dados (evidência `src/task-page-editor.js`) · Doers hoje: existe
- [~] N-048 · P1 · Editor e blocos · Ações de tabela simples — Inserir e remover linha/coluna, alternar cabeçalhos e equilibrar larguras (evidência `src/task-page-editor.js`) · Doers hoje: parcial
- [ ] N-049 · P1 · Editor e blocos · Código em bloco — Selecionar linguagem, preservar whitespace, oferecer cópia e quebra de linha opcional · Doers hoje: ausente
- [ ] N-050 · P1 · Editor e blocos · Equação em bloco — Renderizar TeX com fallback textual e erro local em expressão inválida · Doers hoje: ausente
- [ ] N-051 · P1 · Editor e blocos · Colunas — Criar grupos por arraste, redimensionar e empilhar na ordem de leitura em tela estreita · Doers hoje: ausente
- [ ] N-052 · P1 · Editor e blocos · Sumário em bloco — Atualizar links de títulos após reordenação e navegar à âncora estável · Doers hoje: ausente
- [ ] N-053 · P2 · Editor e blocos · Breadcrumb em bloco — Refletir caminho derivado na posição escolhida do corpo · Doers hoje: ausente
- [~] N-054 · P0 · Editor e blocos · Página filha embutida — Inserir/criar subpágina pelo corpo e mover o vínculo com a hierarquia consistente (evidência `src/workspace-page-link.js`) · Doers hoje: parcial
- [x] N-055 · P0 · Editor e blocos · Link para página como bloco — Inserir referência de página selecionada e abrir destino por ID (evidência `src/workspace-page-link.js`) · Doers hoje: existe
- [x] N-056 · P0 · Editor e blocos · Base vinculada — Inserir view existente com linhas consultadas na fonte, sem clonar registros (evidência `src/task-page-blocks.js`) · Doers hoje: existe
- [~] N-057 · P1 · Editor e blocos · Banco novo em bloco — Criar nova fonte diretamente do menu / e iniciar com uma aba editável (evidência `dist/workspace-pages.js`) · Doers hoje: parcial
- [ ] N-058 · P2 · Editor e blocos · Bloco sincronizado — Duplicata referencia origem, edição aparece nos locais autorizados e desvincular cria cópia · Doers hoje: ausente
- [ ] N-059 · P1 · Editor e blocos · Imagem em bloco — Inserir URL autorizada ou upload e editar legenda e texto alternativo · Doers hoje: ausente
- [ ] N-060 · P1 · Editor e blocos · Vídeo em bloco — Reproduzir upload ou embed autorizado com fallback de link · Doers hoje: ausente
- [ ] N-061 · P1 · Editor e blocos · Áudio em bloco — Reproduzir upload ou embed autorizado com controles e fallback · Doers hoje: ausente
- [~] N-062 · P1 · Editor e blocos · Arquivo em bloco — Inserir/anexar arquivo genérico com nome, tamanho, progresso e download autorizado (evidência `src/task-page-editor.js`) · Doers hoje: parcial
- [x] N-063 · P1 · Editor e blocos · PDF nativo de tarefa — Prévia e download autorizados de PDF da própria tarefa (evidência `src/task-page-editor.js`) · Doers hoje: existe
- [ ] N-064 · P1 · Editor e blocos · Bookmark — Exibir prévia segura, URL de destino e estado sem metadados · Doers hoje: ausente
- [ ] N-065 · P1 · Editor e blocos · Embed genérico — Mostrar sandbox e permissionamento de host ou link quando não houver suporte · Doers hoje: ausente
- [ ] N-066 · P2 · Editor e blocos · Prévia de domínio — Mostrar cartão ou menção para URL em provedor suportado mediante autorização da integração · Doers hoje: ausente
- [ ] N-067 · P2 · Editor e blocos · Blocos integrados — Exibir PDF remoto, maps, Gist e serviços de mídia/design por adaptadores com fallback · Doers hoje: ausente
- [ ] N-068 · P2 · Editor e blocos · Artefato de reunião — Inserir nota de reunião no editor e abrir resumo, transcrição ou mídia conforme a ACL de cada variante. O índice inclui apenas notas autorizadas · Doers hoje: ausente
- [ ] N-069 · P2 · Editor e blocos · Conteúdo desconhecido — Renderizar placeholder acessível para tipo desconhecido ou experimental, preservar payload opaco sob ACL na importação e reexportar sem executar conteúdo · Doers hoje: ausente
- [x] N-070 · P0 · Editor e blocos · Inserção por barra — Digitar barra no parágrafo, filtrar e escolher bloco com setas e Enter · Rodada 01, correção — `workspace-block-tools.browser.mjs` comprova aliases dos blocos disponíveis, incluindo `/h1`–`/h3` e `/#`–`/###`, com setas e Enter.
- [x] N-071 · P0 · Editor e blocos · Gutter de bloco — Inserir por mais na margem e acessar ações pelo handle · Rodada 01, correção — `workspace-block-tools.browser.mjs` aciona `+` e a alça no último de 50 parágrafos em 390 px. Abrir as ações preserva a rolagem.
- [x] N-072 · P0 · Editor e blocos · Duplicar bloco — Duplicar pelo menu e conferir IDs novos sem tocar a fonte (evidência `src/task-page-blocks.js`) · Doers hoje: existe
- [~] N-073 · P0 · Editor e blocos · Mover e reordenar bloco — Arrastar dentro de página e entre pais/colunas, com o mesmo resultado pelo teclado (evidência `src/task-page-blocks.js`) · Doers hoje: parcial
- [~] N-074 · P0 · Editor e blocos · Excluir bloco — Remover seleção, oferecer undo local e manter âncoras órfãs tratáveis (evidência `src/task-page-blocks.js`) · Doers hoje: parcial
- [ ] N-075 · P1 · Editor e blocos · Converter bloco — Abrir menu de conversão e manter texto, vínculos e filhos quando compatíveis · Doers hoje: ausente
- [ ] N-076 · P1 · Editor e blocos · Seleção múltipla — Estender intervalo por teclado e aplicar ação em lote com um undo · Doers hoje: ausente
- [ ] N-077 · P1 · Editor e blocos · Mover bloco entre páginas — Confirmar destino e preservar ID, permissão e âncora autorizada · Doers hoje: ausente
- [~] N-078 · P1 · Editor e blocos · Clipboard estruturado — Colagem HTML já preserva texto e filtra nós fora do esquema. Normalizar Markdown e provar roundtrip de blocos com referências, IDs remapeados e âncoras válidas (evidência `tests/task-page-editor.browser.mjs`) · Doers hoje: parcial
- [~] N-079 · P2 · Editor e blocos · Navegação entre views em bloco — Inserir bloco com várias views, alternar aba mantendo contexto e abrir a fonte (evidência `src/workspace-sections.js`) · Doers hoje: parcial
- [ ] N-080 · P2 · Editor e blocos · Contêiner de coluna importado — Preservar sequência, larguras relativas e filhos de column_list/column incluindo fallback linear · Doers hoje: ausente
- [ ] N-081 · P2 · Editor e blocos · Resposta de formulário embutida — Inserir formulário vinculado e encaminhar resposta ao esquema vigente da fonte · Doers hoje: ausente
- [ ] N-379 · P2 · Editor e blocos · Bloco de IA — Configurar instrução, gerar em fonte autorizada, revisar e confirmar resultado persistido com autor e revisão. Retry não duplica geração ou saída · Doers hoje: ausente
- [ ] N-380 · P2 · Editor e blocos · Blocos experimentais importados — Preservar desenho e payloads experimentais desconhecidos na importação com fallback legível e reexportação. Abas nativas e modo de apresentação têm critérios próprios · Doers hoje: ausente
- [ ] N-398 · P2 · Editor e blocos · Criar abas de conteúdo — Inserir por /tabs, abrir a primeira aba e editar blocos livres distintos por aba. Setas, Home/End e Enter permitem troca com foco previsível · Doers hoje: ausente
- [ ] N-399 · P2 · Editor e blocos · Gerir abas de conteúdo — Criar, renomear, editar ícone, reordenar, copiar link e remover com confirmação recuperável. Conteúdo e âncoras das demais abas mantêm IDs por UI e agente · Doers hoje: ausente
- [ ] N-400 · P2 · Editor e blocos · Roundtrip de abas — Importar duas abas com blocos e links cruzados, resolver âncora na aba certa, exportar e reimportar preservando mapeamento e conteúdo · Doers hoje: ausente
- [ ] N-406 · P2 · Editor e blocos · Arquivar nota de reunião em base — Vincular ou mover nota para base autorizada preservando referência, metadados habilitados e ACL individual de resumo, transcrição e mídia · Doers hoje: ausente
- [ ] N-407 · P2 · Editor e blocos · Capturar nota de reunião — Com serviço falso, exigir consentimento registrado, iniciar, pausar/retomar, finalizar e mostrar processamento, resultado parcial ou falha. Agente usa a mesma capacidade · Doers hoje: ausente

## Texto e formatação

Referências no [ledger](EVIDENCIAS.md) · `D02`, `D04`, `D17`

- [x] N-082 · P0 · Texto e formatação · Negrito — Alternar marca em seleção e manter após reabrir (evidência `src/task-page-editor.js`) · Doers hoje: existe
- [x] N-083 · P0 · Texto e formatação · Itálico — Alternar marca em seleção e manter após reabrir (evidência `src/task-page-editor.js`) · Doers hoje: existe
- [ ] N-084 · P1 · Texto e formatação · Sublinhado — Alternar marca em texto sem interferir em hyperlink · Doers hoje: ausente
- [x] N-085 · P1 · Texto e formatação · Tachado — Alternar marca em seleção e manter após reabrir (evidência `src/task-page-editor.js`) · Doers hoje: existe
- [x] N-086 · P1 · Texto e formatação · Código inline — Alternar marca inline e manter legível dentro da seleção (evidência `src/task-page-editor.js`) · Doers hoje: existe
- [ ] N-087 · P1 · Texto e formatação · Cor de texto — Aplicar cor semântica com contraste válido e opção padrão · Doers hoje: ausente
- [ ] N-088 · P1 · Texto e formatação · Cor de fundo — Aplicar destaque no texto selecionado e alterar sem perder marcas · Doers hoje: ausente
- [ ] N-089 · P1 · Texto e formatação · Equação inline — Inserir TeX na linha com visualização e identificação acessível · Doers hoje: ausente
- [x] N-090 · P0 · Texto e formatação · Quebra suave — Shift+Enter mantém a quebra dentro do bloco (evidência `src/task-page-editor.js`) · Doers hoje: existe
- [~] N-091 · P0 · Texto e formatação · Toolbar de seleção — Oferecer formatação, link, cor e comentário sem perder seleção nem foco (evidência `src/task-page-editor.js`) · Doers hoje: parcial
- [~] N-092 · P1 · Texto e formatação · Undo e redo — Desfazer e refazer a edição local distinguindo mutações confirmadas e alterações remotas (evidência `src/task-page-editor.js`) · Doers hoje: parcial
- [~] N-093 · P1 · Texto e formatação · Regras Markdown — Converter todos os prefixos e delimitadores documentados com IME e undo previsíveis (evidência `src/task-page-editor.js`) · Doers hoje: parcial
- [ ] N-094 · P2 · Texto e formatação · RTL e idiomas — Escrever e selecionar texto bidirecional sem inverter a árvore ou corromper âncoras · Doers hoje: ausente
- [ ] N-095 · P2 · Texto e formatação · Contagem de palavras e caracteres — Mostrar contagem da página e da seleção, inclusive blocos inteiros, por segmentação Unicode de palavras e clusters de grafemas, contando espaços nos caracteres e omitindo decoração do editor · Doers hoje: ausente

## Menções e links

Referências no [ledger](EVIDENCIAS.md) · `D02`, `D04`, `D10`

- [~] N-096 · P0 · Menções e links · Mencionar pessoa — Selecionar pessoa no editor e comentário, persistir ID e entregar aviso quando permitido (evidência `dist/work-comment-mentions.js`) · Doers hoje: parcial
- [~] N-097 · P0 · Menções e links · Mencionar agente — Selecionar UUID pai e perfil no editor e comentário, sem executar trabalho por menção (evidência `dist/work-comment-mentions.js`) · Doers hoje: parcial
- [ ] N-098 · P1 · Menções e links · Menção inline de página — Digitar @ ou [[ e resolver o título atual por ID em uma referência no texto · Doers hoje: ausente
- [ ] N-099 · P1 · Menções e links · Menção de data — Interpretar data absoluta/relativa e permitir ajuste com fuso explícito · Doers hoje: ausente
- [ ] N-100 · P1 · Menções e links · Lembrete inline — Confirmar data/hora e receber evento na Caixa de entrada · Doers hoje: ausente
- [ ] N-101 · P0 · Menções e links · Hyperlink em seleção — Inserir e editar URL segura pelo teclado com texto selecionado (o editor desativa Link em `src/task-page-editor.js`) · Doers hoje: ausente
- [ ] N-102 · P1 · Menções e links · Colagem de URL — Oferecer link simples, menção, bookmark ou prévia quando elegível · Doers hoje: ausente
- [ ] N-103 · P1 · Menções e links · Backlinks — Mostrar origem autorizada e atualizar referências quando o título mudar · Doers hoje: ausente
- [ ] N-104 · P1 · Menções e links · Link de bloco — Copiar URL em menu e abrir com rolagem, realce e foco no bloco · Doers hoje: ausente
- [ ] N-105 · P2 · Menções e links · Link quebrado/restrito — Preservar referência opaca com estado neutro e sem expor título protegido · Doers hoje: ausente

## Bancos de dados

Referências no [ledger](EVIDENCIAS.md) · `D03`, `D06`, `D14`

- [x] N-106 · P0 · Bancos de dados · Base independente — Criar dois bancos com catálogos e linhas isolados (evidência `backend/test_office_workspace_databases.py`) · Doers hoje: existe
- [~] N-107 · P0 · Bancos de dados · Base como página completa — Abrir base em página no shell com título, abas, ações e permissões próprias (evidência `tests/workspace-full-database-shell.browser.mjs`) · Doers hoje: parcial
- [x] N-108 · P0 · Bancos de dados · Registro com propriedades e documento — Alterar campos tipados sem sobrescrever corpo e vice-versa · Rodada 01 — `backend/test_office_workspace_databases.py` e `tests/workspace-linked-records.browser.mjs` comprovam edição independente e persistência de corpo e propriedades.
- [x] N-109 · P0 · Bancos de dados · View salva — Criar configuração de view com nome e reabrir a mesma configuração (evidência `backend/test_office_workspace_databases.py`) · Doers hoje: existe
- [x] N-110 · P0 · Bancos de dados · View de base vinculada — Consultar e abrir os mesmos registros a partir de outra página (evidência `tests/workspace-linked-records.browser.mjs`) · Doers hoje: existe
- [~] N-111 · P1 · Bancos de dados · Renomear e reordenar abas — Renomear já faz PATCH com revisão. Reordenar por arraste/menu, manter aba selecionada por ID ao recarregar e preservar link (evidência `dist/workspace-databases.js`) · Doers hoje: parcial
- [ ] N-112 · P1 · Bancos de dados · Duplicar view — Copiar configuração com ID novo, mantendo a mesma fonte · Doers hoje: ausente
- [ ] N-113 · P1 · Bancos de dados · Duplicar base — Escolher só estrutura ou estrutura e dados, preservando coerência de relações · Doers hoje: ausente
- [ ] N-114 · P1 · Bancos de dados · Vincular fonte existente — Adicionar fonte disponível em outra base e conferir alteração na origem · Doers hoje: ausente
- [ ] N-115 · P2 · Bancos de dados · Múltiplas fontes — Mesmo contêiner oferece views de fontes distintas, cada qual com esquema e ACL próprios · Doers hoje: ausente
- [ ] N-116 · P1 · Bancos de dados · Bloquear esquema — Editor de linhas pode editar registros enquanto alteração de colunas/views fica bloqueada · Doers hoje: ausente
- [ ] N-117 · P1 · Bancos de dados · Conversão inline e página inteira — Converter apresentação sem trocar identidade da fonte ou quebrar links · Doers hoje: ausente
- [~] N-118 · P0 · Bancos de dados · Abrir em peek lateral — Tabela, quadro, lista e linha do tempo abrem registro na lateral por padrão quando há espaço. Base continua interativa e fechar devolve foco e scroll à linha · Rodada 01, correção — `workspace-round-one.browser.mjs` e `workspace-record-peek.dom.test.mjs` comprovam acionador próprio, acesso à última coluna no scroll local, larguras iniciais de 180/112 px e retorno de foco e scroll. Quadro, lista, linha do tempo e edição na prévia seguem nas ondas respectivas.
- [ ] N-119 · P0 · Bancos de dados · Abrir em peek central — Galeria e calendário abrem no centro por padrão. Navegar a vizinhos autorizados e fechar sem perder filtros. Tabela estreita usa o mesmo fallback conforme a UX · Doers hoje: ausente
- [~] N-120 · P1 · Bancos de dados · Abrir em tela inteira — Escolher lateral, central ou completo por view e manter após reload. Expandir da prévia mantém rota estável e retorno à view com scroll (evidência `dist/workspace-pages.js`) · Doers hoje: parcial
- [ ] N-121 · P1 · Bancos de dados · Seleção de registros — Selecionar vários e editar propriedade ou mover à lixeira com confirmação por resultado · Doers hoje: ausente
- [ ] N-122 · P1 · Bancos de dados · Pesquisa da base — Buscar por título e propriedades relevantes sem vazar linhas restritas · Doers hoje: ausente
- [ ] N-123 · P2 · Bancos de dados · Layout de página de registro — Configurar painel/seções, pin de propriedades e abas em todos os itens da fonte · Doers hoje: ausente
- [ ] N-364 · P1 · Bancos de dados · Converter em base de tarefas — Mapear status, Pessoa e Data por ID, criar colunas faltantes com confirmação e desfazer conversão preservando linhas, valores e histórico · Doers hoje: ausente
- [ ] N-365 · P1 · Bancos de dados · Minhas tarefas entre bases — Em duas bases convertidas, listar apenas registros autorizados atribuídos ao ator ativo e deduplicar montagens. Outro perfil Hermes do mesmo vínculo recebe lista própria · Doers hoje: ausente
- [ ] N-366 · P1 · Bancos de dados · Editar tarefa na fonte — Abrir item da lista consolidada, mudar estado ou prazo com revisão da origem e verificar atualização na base e no gestor nativo com o mesmo ID · Doers hoje: ausente
- [ ] N-367 · P2 · Bancos de dados · Criar e iniciar sprint — Criar sprint com início e fim, atribuir itens do backlog e iniciar mantendo histórico e ID de cada tarefa · Doers hoje: ausente
- [ ] N-368 · P2 · Bancos de dados · Concluir sprint — Escolher próximo sprint, backlog ou sprint atual para incompletas e conservar as concluídas no original. Reaplicar o comando não duplica movimentações · Doers hoje: ausente
- [ ] N-370 · P1 · Bancos de dados · Copiar link da view — Copiar URL com ID da base e view. Abrir em nova sessão autorizada resolve a mesma configuração · Doers hoje: ausente
- [ ] N-371 · P1 · Bancos de dados · Excluir view — Excluir aba ativa abre próxima à direita ou anterior. Última aba recebe substituição padrão quando houver fonte acessível. Linhas e fonte permanecem · Doers hoje: ausente
- [ ] N-372 · P2 · Bancos de dados · Criar fonte no contêiner — Adicionar fonte local com ID e esquema próprios e tabela inicial no contêiner existente, sem mexer nos registros de outras fontes · Doers hoje: ausente
- [ ] N-373 · P2 · Bancos de dados · Desvincular fonte — Remover vínculo e suas views locais de forma reversível. Fonte, registros e demais montagens seguem acessíveis sob a ACL própria · Doers hoje: ausente
- [ ] N-374 · P2 · Bancos de dados · Mover fonte original — Mover a outro contêiner ou a uma página com novo contêiner. Escolher mover views próprias ou convertê-las em vinculadas, preservando IDs, ACL e montagens externas · Doers hoje: ausente
- [ ] N-375 · P2 · Bancos de dados · Arquivar fonte original — Marcar fonte como arquivada, invalidar consultas de todas as montagens e restaurar em local autorizado com o mesmo ID e ACL vigente · Doers hoje: ausente
- [ ] N-411 · P1 · Bancos de dados · Apresentação pessoal das abas — Texto, ícone ou ambos persistem por ator e base. Segundo ator mantém sua escolha e ícones sempre têm nome acessível · Doers hoje: ausente

## Propriedades

Referências no [ledger](EVIDENCIAS.md) · `D03`, `D05`

- [x] N-124 · P0 · Propriedades · Título — Propriedade principal obrigatória do registro, editável e persistente (evidência `backend/office_workspace_databases.py`) · Doers hoje: existe
- [~] N-125 · P0 · Propriedades · Texto rico — Preservar marcas, links e quebras no valor da célula (evidência `backend/office_workspace_databases.py`) · Doers hoje: parcial
- [x] N-126 · P0 · Propriedades · Número — Aceitar número válido e distinguir valor vazio de zero (evidência `backend/test_office_workspace_databases.py`) · Doers hoje: existe
- [ ] N-127 · P1 · Propriedades · Exibição de número — Formatar moeda, percentual, barra e anel sem mudar valor persistido · Doers hoje: ausente
- [x] N-128 · P0 · Propriedades · Seleção simples — Escolher opção cadastrada com identificador e salvar valor único (evidência `backend/test_office_workspace_databases.py`) · Doers hoje: existe
- [x] N-129 · P0 · Propriedades · Seleção múltipla — Persistir lista de opções válidas sem duplicatas (evidência `backend/office_workspace_databases.py`) · Doers hoje: existe
- [~] N-130 · P0 · Propriedades · Status — Configurar opções em três grupos semânticos e mover pelo quadro (evidência `backend/office_work.py`) · Doers hoje: parcial
- [~] N-131 · P0 · Propriedades · Data — Aceitar data simples, intervalo, hora, fuso e lembrete (evidência `backend/office_workspace_databases.py`) · Doers hoje: parcial
- [~] N-132 · P0 · Propriedades · Pessoa ou grupo — Selecionar pessoas e grupos de forma múltipla e incluir agente Hermes autorizado (evidência `backend/office_work.py`) · Doers hoje: parcial
- [~] N-133 · P1 · Propriedades · Arquivos e mídia — Adicionar vários arquivos de uma célula com ACL própria e remoção reversível (evidência `backend/office_work_files.py`) · Doers hoje: parcial
- [~] N-134 · P0 · Propriedades · Checkbox — Alternar booleano na célula da tabela genérica e persistir falso. Controle presente no formulário e no picker de tarefa, célula genérica só formata texto (evidência `dist/workspace-databases.js` e `dist/work-property-picker.js`) · Doers hoje: parcial
- [x] N-135 · P1 · Propriedades · URL — Validar HTTP(S) e reabrir valor salvo (evidência `backend/office_workspace_databases.py`) · Doers hoje: existe
- [x] N-136 · P1 · Propriedades · E-mail — Validar formato e reabrir valor salvo (evidência `backend/office_workspace_databases.py`) · Doers hoje: existe
- [x] N-137 · P1 · Propriedades · Telefone — Armazenar e reabrir campo tipado (evidência `backend/office_workspace_databases.py`) · Doers hoje: existe
- [~] N-138 · P1 · Propriedades · Relação — Configurar cardinalidade e alvo com opção de reciprocidade (evidência `backend/office_workspace_databases.py`) · Doers hoje: parcial
- [ ] N-139 · P2 · Propriedades · Rollup — Configurar relação, propriedade e agregação com resultado reativo · Doers hoje: ausente
- [ ] N-140 · P2 · Propriedades · Fórmula — Validar expressão, mostrar tipo/erro e recalcular após alteração das dependências · Doers hoje: ausente
- [x] N-141 · P1 · Propriedades · Criado em — Exibir timestamp imutável do registro e permitir usá-lo como campo de data (evidência `backend/office_workspace_databases.py`) · Doers hoje: existe
- [x] N-142 · P1 · Propriedades · Última edição — Atualizar timestamp confirmado após alteração de registro (evidência `backend/office_workspace_databases.py`) · Doers hoje: existe
- [ ] N-143 · P1 · Propriedades · Criado por — Mostrar usuário ou perfil autor confiável em propriedade calculada · Doers hoje: ausente
- [ ] N-144 · P1 · Propriedades · Última edição por — Refletir o ator exato da última mutação de conteúdo · Doers hoje: ausente
- [ ] N-145 · P2 · Propriedades · Botão — Configurar ação em coluna e executá-la com permissão por destino · Doers hoje: ausente
- [ ] N-146 · P2 · Propriedades · Identificador único — Atribuir número crescente por fonte, com prefixo configurável · Doers hoje: ausente
- [ ] N-147 · P2 · Propriedades · Lugar — Buscar endereço, fixar coordenadas opcionalmente e alimentar visualização de mapa · Doers hoje: ausente
- [~] N-148 · P1 · Propriedades · Gerir esquema — Adicionar, duplicar, renomear, ocultar, restaurar e converter tipo com preview de impacto (evidência `backend/office_workspace_databases.py`) · Doers hoje: parcial
- [ ] N-149 · P1 · Propriedades · Opções de etiqueta — Renomear, colorir, mesclar e reordenar mantendo ID nos registros · Doers hoje: ausente
- [ ] N-150 · P1 · Propriedades · Descrição da propriedade — Mostrar explicação no cabeçalho e no formulário editável · Doers hoje: ausente
- [ ] N-151 · P2 · Propriedades · Preenchimento por agente — Sugerir valor com autoria e aplicar pelo mesmo contrato de mutação · Doers hoje: ausente

## Visualizações

Referências no [ledger](EVIDENCIAS.md) · `D06`, `D03`

- [x] N-152 · P0 · Visualizações · Tabela — Exibir registros em linhas e propriedades escolhidas em colunas · Rodada 01 — `tests/workspace-round-one.browser.mjs` e `tests/workspace-pages.browser.mjs` comprovam registros, propriedades, filtros e densidade da tabela.
- [~] N-153 · P0 · Visualizações · Edição inline na tabela — Editar os tipos suportados no grid genérico e preservar foco após salvar/falhar (evidência `dist/work-ui.js`) · Doers hoje: parcial
- [~] N-154 · P1 · Visualizações · Ordem e largura das colunas — Arrastar cabeçalho, redimensionar, persistir layout e possuir controle acessível (evidência `dist/work-view-config.js`) · Doers hoje: parcial
- [ ] N-155 · P1 · Visualizações · Congelar coluna — Manter colunas fixadas durante scroll horizontal sem esconder a célula focada · Doers hoje: ausente
- [ ] N-156 · P1 · Visualizações · Navegação de célula — Setas deslocam seleção, Enter edita, Escape cancela e Tab segue próxima célula · Doers hoje: ausente
- [ ] N-157 · P1 · Visualizações · Colar matriz e preencher — Colar TSV e preencher direita/baixo em modo preview com validação por célula · Doers hoje: ausente
- [ ] N-158 · P1 · Visualizações · Rodapé de cálculo — Calcular total, contagem e função compatível sobre o conjunto filtrado · Doers hoje: ausente
- [x] N-159 · P0 · Visualizações · Quadro — Mostrar cartões agrupados e abrir a página do cartão (evidência `dist/workspace-databases.js`) · Doers hoje: existe
- [~] N-160 · P0 · Visualizações · Arrastar cartão — Mover entre grupos com revisão otimista e alternativa por teclado em base genérica (evidência `tests/work-board-drag.browser.mjs`) · Doers hoje: parcial
- [ ] N-161 · P1 · Visualizações · Configurar cartão de quadro — Escolher tamanho, capa, campos visíveis, quebra e grupos vazios · Doers hoje: ausente
- [x] N-162 · P0 · Visualizações · Lista — Exibir registros em lista de visualização vinculada e abrir página (evidência `src/task-page-blocks.js`) · Doers hoje: existe
- [ ] N-163 · P1 · Visualizações · Lista agrupada — Mostrar cabeçalhos e campos visíveis por grupo mantendo ordem e densidade · Doers hoje: ausente
- [x] N-164 · P0 · Visualizações · Calendário — Mostrar registros pela propriedade de data e navegar pelos meses (evidência `dist/workspace-calendar.js`) · Doers hoje: existe
- [ ] N-165 · P1 · Visualizações · Calendário semanal — Alternar mês/semana e manter data de referência · Doers hoje: ausente
- [ ] N-166 · P1 · Visualizações · Arrastar evento — Alterar data no calendário genérico com teclado, mantendo hora e duração (a view de leitura está em `dist/workspace-calendar.js`) · Doers hoje: ausente
- [x] N-167 · P1 · Visualizações · Linha do tempo — Renderizar registros da fonte por intervalo e abrir página do evento (evidência `dist/workspace-timeline.js`) · Doers hoje: existe
- [ ] N-168 · P1 · Visualizações · Zoom de linha do tempo — Mudar escala e ir para hoje preservando item em foco · Doers hoje: ausente
- [ ] N-169 · P1 · Visualizações · Redimensionar intervalo — Alterar início/fim por arraste ou campos, respeitando dependências configuradas · Doers hoje: ausente
- [x] N-170 · P1 · Visualizações · Galeria — Exibir cartões com título e abrir registro a partir da view (evidência `dist/workspace-databases.js`) · Doers hoje: existe
- [ ] N-171 · P1 · Visualizações · Galeria com prévia — Escolher capa, conteúdo ou arquivo, ajuste de imagem e tamanho do cartão · Doers hoje: ausente
- [ ] N-172 · P2 · Visualizações · Gráfico de barras — Agrupar e calcular medida com legenda, orientação e estados vazios · Doers hoje: ausente
- [ ] N-173 · P2 · Visualizações · Gráfico de linha — Ordenar eixo temporal e mostrar ponto/tooltip acessíveis · Doers hoje: ausente
- [ ] N-174 · P2 · Visualizações · Gráfico de rosca — Visualizar proporções com tabela equivalente e ação de detalhamento · Doers hoje: ausente
- [ ] N-175 · P2 · Visualizações · Métrica numérica — Renderizar agregação única com unidade e acesso aos dados autorizados · Doers hoje: ausente
- [ ] N-176 · P2 · Visualizações · Formulário — Configurar perguntas e obrigatoriedade, validar envio e criar registro · Doers hoje: ausente
- [ ] N-177 · P2 · Visualizações · Mapa — Posicionar registros autorizados por propriedade Lugar com lista equivalente · Doers hoje: ausente
- [ ] N-178 · P2 · Visualizações · Dashboard — Organizar widgets e views, aplicar filtros próprios e preservar layout responsivo · Doers hoje: ausente
- [ ] N-179 · P2 · Visualizações · Detalhar gráfico — Abrir registros por segmento, respeitar agrupamento, permitir retorno com filtros originais · Doers hoje: ausente
- [ ] N-180 · P2 · Visualizações · Formulário com lógica — Mostrar perguntas condicionais e checar validação no servidor com fixture de ramificação · Doers hoje: ausente
- [ ] N-181 · P2 · Visualizações · Ações de dashboard — Alternar leitura/edição, expandir widget e editar filtro compartilhado com revisão · Doers hoje: ausente
- [ ] N-182 · P2 · Visualizações · Feed — Exibir páginas em sequência com prévia de conteúdo, propriedades e filtros da fonte · Doers hoje: ausente
- [ ] N-385 · P2 · Visualizações · Distribuir e fechar formulário — Alternar organização, link público e fechado. Anônimo público cria uma linha sem ler a base. Fechar rejeita novos envios mesmo em formulário aberto antes · Doers hoje: ausente
- [ ] N-386 · P2 · Visualizações · Acesso à própria resposta — Após envio identificado na organização, aplicar o papel da submissão à linha própria. Dois respondentes não veem a linha alheia e submissão anônima não cria grant pessoal · Doers hoje: ausente
- [ ] N-387 · P2 · Visualizações · Formulário na fonte original — Na montagem vinculada, mostrar atalho autorizado à origem. Criar e configurar formulário só no contêiner proprietário · Doers hoje: ausente
- [ ] N-412 · P2 · Visualizações · Séries agrupadas e empilhadas — Alternar agrupado/empilhado na barra e conferir agregados, legenda, tabela e drilldown no mesmo escopo autorizado · Doers hoje: ausente
- [ ] N-413 · P2 · Visualizações · Exportar imagem de gráfico — Copiar PNG ou baixar PNG/SVG em host compatível e validar dois atores com conjuntos autorizados distintos. Android mantém leitura e drilldown · Doers hoje: ausente
- [ ] N-414 · P2 · Visualizações · Confirmação e botão de formulário — Editar texto/cor do botão e título/corpo da confirmação, pré-visualizar e mostrar confirmação apenas depois do commit · Doers hoje: ausente
- [ ] N-415 · P2 · Visualizações · Receber cópia da submissão — Gestor autorizado opta por cópia por e-mail. Transporte fake e retry após commit provam uma linha, um recibo e um envio · Doers hoje: ausente

## Filtros/ordenação/agrupamento

Referências no [ledger](EVIDENCIAS.md) · `D06`

- [x] N-183 · P0 · Filtros/ordenação/agrupamento · Filtro simples — Aplicar equals, not_equals ou contains em campo compatível e reabrir a view (evidência `backend/work_view.py`) · Doers hoje: existe
- [~] N-184 · P0 · Filtros/ordenação/agrupamento · Operadores tipados — Oferecer vazio, intervalos, comparações e contém todos conforme o tipo (evidência `backend/work_view.py`) · Doers hoje: parcial
- [ ] N-185 · P1 · Filtros/ordenação/agrupamento · Filtro composto — Executar AST AND/OR de até três níveis de grupos incluindo raiz em todas as views/API. Rejeitar o quarto nível sem mutar a regra · Doers hoje: ausente
- [ ] N-186 · P1 · Filtros/ordenação/agrupamento · Filtro de data relativa — Resolver hoje, semana, mês e intervalos passados/futuros com fuso do ator · Doers hoje: ausente
- [~] N-187 · P1 · Filtros/ordenação/agrupamento · Filtro pessoal — Resolver Minha atribuição contra ator da view sem persistir UUID fixo na configuração (evidência `backend/work_view.py`) · Doers hoje: parcial
- [x] N-188 · P0 · Filtros/ordenação/agrupamento · Ordenação múltipla — Aplicar campos em sequência com direção e empate estável (evidência `backend/work_view.py`) · Doers hoje: existe
- [~] N-189 · P0 · Filtros/ordenação/agrupamento · Agrupamento — Agrupar por propriedades compatíveis além do status com ordenação e rótulo de vazio (evidência `dist/workspace-databases.js`) · Doers hoje: parcial
- [ ] N-190 · P1 · Filtros/ordenação/agrupamento · Subagrupamento — Agrupar cartões em colunas e subgrupos independentes · Doers hoje: ausente
- [ ] N-191 · P1 · Filtros/ordenação/agrupamento · Ocultar e recolher grupo — Persistir configuração compartilhada ou preferência pessoal conforme ação · Doers hoje: ausente
- [ ] N-192 · P1 · Filtros/ordenação/agrupamento · Filtro pessoal ou para todos — Mudar localmente, salvar para todos com permissão ou reverter à versão publicada · Doers hoje: ausente
- [~] N-193 · P1 · Filtros/ordenação/agrupamento · Campos visíveis — Controlar visibilidade por view ao abrir a mesma linha em layout diferente (evidência `dist/work-view-config.js`) · Doers hoje: parcial
- [ ] N-194 · P2 · Filtros/ordenação/agrupamento · Cores condicionais — Avaliar regras ordenadas por view e preservar avisos acessíveis sem depender de cor · Doers hoje: ausente
- [ ] N-410 · P1 · Filtros/ordenação/agrupamento · Ordenação pessoal ou para todos — Dois atores obtêm ordens distintas. Publicação com revisão atualiza o padrão, preserva override alheio e reset usa a ordem publicada · Doers hoje: ausente

## Subitens e dependências

Referências no [ledger](EVIDENCIAS.md) · `D07`

- [~] N-195 · P0 · Subitens e dependências · Subtarefa — Criar filha e gerenciar hierarquia também em bases genéricas (evidência `backend/office_work.py`) · Doers hoje: parcial
- [ ] N-196 · P1 · Subitens e dependências · Mostrar subitens — Alternar indentação, lista plana e ocultação conforme layout · Doers hoje: ausente
- [ ] N-197 · P1 · Subitens e dependências · Reparentear subitem — Mover filho entre pais, rejeitar ciclos e manter a página do item · Doers hoje: ausente
- [ ] N-198 · P1 · Subitens e dependências · Dependência predecessora — Registrar bloqueador e bloqueado com integridade de escopo e sem ciclos · Doers hoje: ausente
- [ ] N-199 · P1 · Subitens e dependências · Dependência no cronograma — Exibir conexão e mover datas segundo gesto e política configurada · Doers hoje: ausente
- [ ] N-200 · P2 · Subitens e dependências · Reprogramação — Oferecer preservar intervalo, ajustar só sobreposição ou manter datas antes de confirmar propagação · Doers hoje: ausente

## Relações/rollups/fórmulas

Referências no [ledger](EVIDENCIAS.md) · `D07`, `D18`

- [x] N-201 · P0 · Relações/rollups/fórmulas · Relação unidirecional — Vincular registros válidos de uma base autorizada e exibir títulos (evidência `backend/test_office_workspace_databases.py`) · Doers hoje: existe
- [ ] N-202 · P1 · Relações/rollups/fórmulas · Relação bidirecional — Alterar qualquer lado e atualizar o inverso na mesma transação · Doers hoje: ausente
- [ ] N-203 · P1 · Relações/rollups/fórmulas · Cardinalidade — Alternar único/múltiplo e validar excesso antes de converter · Doers hoje: ausente
- [~] N-204 · P1 · Relações/rollups/fórmulas · Relação na própria base — Vincular registros da mesma fonte sem atravessar escopo e tratar autorreferência conforme regra (evidência `backend/office_workspace_databases.py`) · Doers hoje: parcial
- [ ] N-205 · P1 · Relações/rollups/fórmulas · Rollup por relação — Mostrar originais ou únicos e recalcular por revisão de valor, vínculo ou ACL. Ocultar todo resultado dependente de acesso revogado sem contar alvos ocultos · Doers hoje: ausente
- [ ] N-206 · P2 · Relações/rollups/fórmulas · Agregações do rollup — Validar saídas de contagem, percentuais, mediana e faixa de datas com nulos, zero e falsos na matriz de MODELO.md · Doers hoje: ausente
- [ ] N-207 · P2 · Relações/rollups/fórmulas · Linguagem de fórmulas — Avaliar AST tipada de literais, aritmética e condições com precedência, curto-circuito e diagnósticos conforme MODELO.md · Doers hoje: ausente
- [ ] N-208 · P2 · Relações/rollups/fórmulas · Editor de fórmula — Completar função e propriedade autorizada, mostrar assinatura e diagnóstico com intervalo na expressão e prever resultado sem mudança até salvar · Doers hoje: ausente
- [ ] N-209 · P2 · Relações/rollups/fórmulas · Profundidade e ciclos de cálculo — Aceitar cadeia computada de 15 camadas, rejeitar 16, ciclos e rollup de rollup, invalidando apenas projeções dependentes · Doers hoje: ausente
- [ ] N-395 · P2 · Relações/rollups/fórmulas · Listas, relações e variáveis em fórmulas — Validar filter/current, let/lets, Pessoa e índice vazio. Revogar a linha Feito ou seu Status dá UNAVAILABLE para o ator afetado, inclusive por agente. Remover vínculo com ACL intacta preserva 2 e altera Count all de 3 para 2 · Doers hoje: ausente
- [ ] N-396 · P2 · Relações/rollups/fórmulas · Funções temporais em fórmulas — Testar parsing, fuso, duração, intervalo, relógio fixo e formatação de data com valores tipados e faltantes · Doers hoje: ausente

## Templates e botões

Referências no [ledger](EVIDENCIAS.md) · `D08`

- [ ] N-210 · P1 · Templates e botões · Template de banco — Criar registro com propriedades e blocos do template usando IDs novos · Doers hoje: ausente
- [ ] N-211 · P1 · Templates e botões · Template padrão — Definir default por fonte ou view e escolher vazio no menu de criação · Doers hoje: ausente
- [ ] N-212 · P2 · Templates e botões · Template recorrente — Criar ocorrência conforme fuso/calendário sem duplicar após atrasos e retries · Doers hoje: ausente
- [ ] N-213 · P1 · Templates e botões · Template de página — Criar página a partir de modelo autorizado e preservar referências válidas · Doers hoje: ausente
- [ ] N-214 · P1 · Templates e botões · Botão em bloco — Configurar rótulo, ação de inserir blocos e confirmação opcional · Doers hoje: ausente
- [ ] N-215 · P2 · Templates e botões · Botão em propriedade — Executar ação sobre registro atual e exibir resultado ou erro · Doers hoje: ausente
- [ ] N-216 · P2 · Templates e botões · Sequência de ações — Editar propriedade, criar página/linha, abrir destino e notificar em ordem auditável · Doers hoje: ausente
- [ ] N-217 · P2 · Templates e botões · Variáveis do botão — Resolver ator, item e data com teste de avaliação sem execução · Doers hoje: ausente

## Automações

Referências no [ledger](EVIDENCIAS.md) · `D08`

- [ ] N-218 · P1 · Automações · Gatilho de criação — Criar diretamente ou por botão dispara regra uma vez após commit. Criação por regra ou template recorrente produz zero disparos · Doers hoje: ausente
- [ ] N-219 · P1 · Automações · Gatilho de propriedade — Comparar valor anterior e confirmado e disparar por mudança real e operador tipado. Salvamento sem alteração gera zero disparos · Doers hoje: ausente
- [ ] N-220 · P2 · Automações · Gatilho periódico — Executar uma vez por instante/fuso com início e fim configuráveis. Editor e API rejeitam recorrência combinada com outro gatilho ou com Editar propriedade · Doers hoje: ausente
- [ ] N-221 · P1 · Automações · Condição de gatilho — Qualquer dispara uma vez por evento. Todos agrega mudanças na mesma linha e versão de regra em até 3 s inclusivos mesmo com revisões de linha distintas. Trocar versão ou repetir evento não reaproveita condição · Doers hoje: ausente
- [ ] N-222 · P2 · Automações · Origem e trilha de automações — Suprimir eventos originados de automação e template recorrente, inclusive cadeias acíclicas. Registrar versão, origem, causa e motivo sem revelar alvos restritos · Doers hoje: ausente
- [ ] N-223 · P1 · Automações · Editor de automação — Criar, editar, pausar, retomar e testar regra com prévia dos alvos · Doers hoje: ausente
- [ ] N-224 · P1 · Automações · Histórico de execuções — Listar motivo, estado, ator e efeitos sem divulgar conteúdo restrito · Doers hoje: ausente
- [ ] N-225 · P2 · Automações · Retry por efeito — Repetir falha transitória sem repetir efeitos já confirmados · Doers hoje: ausente
- [ ] N-226 · P2 · Automações · Webhook de ação — Usar conexão fake em teste e preservar deduplicação e autorização por destino · Doers hoje: ausente

## Comentários, discussões e Caixa de entrada

Referências no [ledger](EVIDENCIAS.md) · `D10`, `D15`, `D17`

- [~] N-227 · P0 · Comentários, discussões e Caixa de entrada · Comentário da página — Compor, salvar e reabrir discussão também em páginas livres e registros genéricos (evidência `dist/work-deliveries.js`) · Doers hoje: parcial
- [ ] N-228 · P0 · Comentários, discussões e Caixa de entrada · Comentário em bloco — Ancorar discussão a bloco, mostrar indicador e abrir thread · Doers hoje: ausente
- [ ] N-229 · P1 · Comentários, discussões e Caixa de entrada · Comentário em seleção — Guardar intervalo e contexto e reancorar após edição sem saltar para texto indevido · Doers hoje: ausente
- [ ] N-230 · P1 · Comentários, discussões e Caixa de entrada · Thread com respostas — Responder, resolver, reabrir e filtrar discussões resolvidas · Doers hoje: ausente
- [ ] N-231 · P1 · Comentários, discussões e Caixa de entrada · Editar comentário — Autor autorizado edita ou arquiva mensagem com revisão e indicação de edição · Doers hoje: ausente
- [~] N-232 · P1 · Comentários, discussões e Caixa de entrada · Menção em comentário — Identidade resolvida e entrega na inbox para destinatário habilitado (evidência `backend/test_work_comment_mentions.py`) · Doers hoje: parcial
- [ ] N-233 · P2 · Comentários, discussões e Caixa de entrada · Reação a comentário — Adicionar e remover reação sem alterar corpo nem duplicar reação · Doers hoje: ausente
- [ ] N-234 · P1 · Comentários, discussões e Caixa de entrada · Atividade de edição — Exibir autor e instante das alterações autorizadas preservando identidade do agente e separando edições de visualizações · Doers hoje: ausente
- [ ] N-235 · P0 · Comentários, discussões e Caixa de entrada · Inbox — Listar avisos por ator e navegar para a âncora autorizada · Doers hoje: ausente
- [ ] N-236 · P1 · Comentários, discussões e Caixa de entrada · Estados da inbox — Marcar lido/não lido, arquivar e restaurar sem afetar outra pessoa · Doers hoje: ausente
- [ ] N-237 · P1 · Comentários, discussões e Caixa de entrada · Filtros de inbox — Filtrar por não lidos, menções e origem em organização autorizada · Doers hoje: ausente
- [ ] N-238 · P1 · Comentários, discussões e Caixa de entrada · Link para discussão — Abrir thread diretamente ou mostrar estado seguro de acesso removido · Doers hoje: ausente
- [ ] N-239 · P1 · Comentários, discussões e Caixa de entrada · Ações em lote na inbox — Marcar todas como lidas ou arquivar entradas lidas sem afetar outro ator · Doers hoje: ausente
- [ ] N-240 · P1 · Comentários, discussões e Caixa de entrada · Agrupar avisos por origem — Recolher atualização por página/thread mantendo indicador de não lidos · Doers hoje: ausente
- [ ] N-376 · P1 · Comentários, discussões e Caixa de entrada · Propor edição de texto — Comentarista entra em modo Sugestão em página inteira e propõe inserção ou remoção em bloco suportado. Texto publicado continua igual e superfícies incompatíveis explicam bloqueio · Doers hoje: ausente
- [ ] N-377 · P1 · Comentários, discussões e Caixa de entrada · Aceitar ou rejeitar sugestão — Editor autorizado decide com revisão do documento e proposta. Aceite aplica uma vez. Rejeição mantém corpo e autoria consultável · Doers hoje: ausente
- [ ] N-378 · P1 · Comentários, discussões e Caixa de entrada · Discutir sugestão — Responder na thread da proposta, emitir aviso único e permitir agente autenticado propor, responder e decidir sob mesmas capacidades · Doers hoje: ausente
- [ ] N-391 · P2 · Comentários, discussões e Caixa de entrada · Analytics de página — Owner da página ou editor autorizado vê visualizações totais e únicas no período de até 90 dias, com dedupe e ACL testados · Doers hoje: ausente
- [ ] N-392 · P2 · Comentários, discussões e Caixa de entrada · Privacidade de visualização — Omitir novas visualizações por preferência global do ator ou por página. Alterações de documento seguem auditáveis, analytics alheia não é exposta · Doers hoje: ausente

## Busca e Ctrl+K

Referências no [ledger](EVIDENCIAS.md) · `D01`, `D04`

- [ ] N-241 · P0 · Busca e Ctrl+K · Busca rápida — Ctrl/⌘+K abre diálogo global com foco no shell fora de bloco ou campo. Seta escolhe, Enter abre e Escape devolve foco. Editor e grade seguem N-300 · Doers hoje: ausente
- [ ] N-242 · P0 · Busca e Ctrl+K · Busca em títulos — Localizar página e registro autorizados ignorando caixa e acento · Doers hoje: ausente
- [ ] N-243 · P1 · Busca e Ctrl+K · Busca no corpo — Indexar texto e retornar trecho autorizado com navegação para bloco · Doers hoje: ausente
- [ ] N-244 · P1 · Busca e Ctrl+K · Pesquisa na página — Buscar, realçar e navegar entre ocorrências sem mudar conteúdo · Doers hoje: ausente
- [ ] N-245 · P1 · Busca e Ctrl+K · Filtros de busca — Restringir por área, autor, data e tipo sem modificar resultados de outros atores · Doers hoje: ausente
- [ ] N-246 · P1 · Busca e Ctrl+K · Ordenação de resultados — Escolher relevância ou edição recente e exibir motivo do match · Doers hoje: ausente
- [ ] N-247 · P1 · Busca e Ctrl+K · Resultados recentes — Exibir destinos recentes ao abrir caixa vazia e removê-los após revogação · Doers hoje: ausente
- [ ] N-248 · P2 · Busca e Ctrl+K · Busca semântica — Exibir proveniência e ACL de cada trecho de resultado sem revelar conteúdo invisível · Doers hoje: ausente

## Compartilhamento e permissões

Referências no [ledger](EVIDENCIAS.md) · `D09`

- [~] N-249 · P0 · Compartilhamento e permissões · Papéis no servidor — Autorizar por capacidade e recurso, além de owner/operator/viewer da organização (evidência `backend/app.py`) · Doers hoje: parcial
- [ ] N-250 · P0 · Compartilhamento e permissões · Herança de página — Aplicar permissões de ancestral e exceções explícitas sem vazamento de caminho · Doers hoje: ausente
- [ ] N-251 · P0 · Compartilhamento e permissões · Acesso privado — Criar página visível só ao dono e concedidos, inclusive na busca e nas relações · Doers hoje: ausente
- [ ] N-252 · P0 · Compartilhamento e permissões · Compartilhar página — Abrir diálogo, listar acesso efetivo e conceder a membro autorizado · Doers hoje: ausente
- [ ] N-253 · P1 · Compartilhamento e permissões · Perfis de compartilhamento — Distinguir controle total, edição, edição de conteúdo, comentário e leitura · Doers hoje: ausente
- [ ] N-254 · P1 · Compartilhamento e permissões · Solicitar acesso — Ator pode solicitar acesso a recurso conhecido sem receber seu conteúdo · Doers hoje: ausente
- [ ] N-255 · P1 · Compartilhamento e permissões · Convidado — Escopo limitado a páginas concedidas e arquivos ou subpáginas autorizados · Doers hoje: ausente
- [ ] N-256 · P1 · Compartilhamento e permissões · Grupo — Conceder a grupo organizacional e recomputar acesso após mudança de membros · Doers hoje: ausente
- [ ] N-257 · P1 · Compartilhamento e permissões · Revogação imediata — Cortar GET, busca, eventos, anexos e replay que conteriam dados revogados · Doers hoje: ausente
- [ ] N-258 · P1 · Compartilhamento e permissões · Permissão de registros — Na fonte original, listar, criar, alterar e apagar regra Pessoa/Criado por com revisão. Provar níveis, maior grant, linha direta sem base, montagem autorizada e revogação ao reatribuir · Doers hoje: ausente
- [ ] N-259 · P2 · Compartilhamento e permissões · Link público de leitura — Publicação explícita com URL opaca revogável, versão e política por organização · Doers hoje: ausente
- [ ] N-260 · P2 · Compartilhamento e permissões · Controle de publicação — Despublicar, definir indexação, duplicação e inclusão de filhas conforme política · Doers hoje: ausente
- [ ] N-261 · P2 · Compartilhamento e permissões · Auditoria de concessões — Owner consulta mudanças por ator, recurso, revisão e data sem payload privado · Doers hoje: ausente
- [ ] N-262 · P2 · Compartilhamento e permissões · ACL de propriedade nas superfícies derivadas — Revogar linha ou valor requerido invalida cache por ator. Fórmulas e agregados afetados ficam indisponíveis na UI e API do agente. View dependente, export, busca, gráfico e eventos não revelam metadado, valor ou contagem restritos · Doers hoje: ausente
- [ ] N-263 · P2 · Compartilhamento e permissões · Expiração de link público — Configurar expiração quando a política permitir e revogar automaticamente o grant de leitura · Doers hoje: ausente
- [ ] N-381 · P2 · Compartilhamento e permissões · Visibilidade da definição — Distinguir herdar, ocultar e revelar apenas definição. Leitor sem valor recebe metadados somente com permissão explícita · Doers hoje: ausente
- [ ] N-382 · P2 · Compartilhamento e permissões · Leitura de valores por linha — Combinar exceções aplicáveis pelo nível mais amplo dentro do teto da linha. Regra Pessoa concede valor somente nas linhas atribuídas ao ator exato · Doers hoje: ausente
- [ ] N-383 · P2 · Compartilhamento e permissões · Edição de valores e de esquema — Com autorização efetiva, editor de valores altera célula sem editar definição. Editor de propriedade pode alterar esquema e valores nos limites da fonte · Doers hoje: ausente
- [ ] N-384 · P2 · Compartilhamento e permissões · Administrar e simular ACL de propriedade — Administrar e simular na origem. Rejeitar coluna inelegível, wiki, 21ª regra, fonte não editável ou montagem vinculada. Mobile aplica regras sem editar. Conflito conserva ACL · Doers hoje: ausente

## Teamspaces

Referências no [ledger](EVIDENCIAS.md) · `D01`, `D09`

- [ ] N-264 · P0 · Teamspaces · Área colaborativa — Criar área com árvore própria e membros dentro da organização · Doers hoje: ausente
- [ ] N-265 · P1 · Teamspaces · Área padrão — Tornar área padrão da organização e incluir quem for elegível · Doers hoje: ausente
- [ ] N-266 · P1 · Teamspaces · Área aberta — Listar e permitir que membro elegível ingresse · Doers hoje: ausente
- [ ] N-267 · P1 · Teamspaces · Área fechada — Listar metadados mínimos e exigir convite/aceite conforme configuração · Doers hoje: ausente
- [ ] N-268 · P1 · Teamspaces · Área privada — Ocultar área e conteúdo de atores sem autorização · Doers hoje: ausente
- [ ] N-269 · P1 · Teamspaces · Papéis do teamspace — Separar administração da área, associação e papéis de página · Doers hoje: ausente
- [ ] N-270 · P1 · Teamspaces · Administrar membros — Adicionar/remover pessoa, grupo ou agente autorizado com auditoria · Doers hoje: ausente
- [ ] N-271 · P2 · Teamspaces · Arquivar teamspace — Ocultar da navegação e restaurar conteúdo e vínculo com permissões revisadas · Doers hoje: ausente

## Histórico, lixeira e restauração

Referências no [ledger](EVIDENCIAS.md) · `D11`

- [ ] N-272 · P0 · Histórico, lixeira e restauração · Lixeira de páginas — Mover página e filhos para lixeira com evento, mantendo identidade e recuperabilidade · Doers hoje: ausente
- [ ] N-273 · P0 · Histórico, lixeira e restauração · Restaurar página — Restaurar pai original ou destino autorizado quando indisponível · Doers hoje: ausente
- [ ] N-274 · P1 · Histórico, lixeira e restauração · Ver histórico de página — Listar revisões de documento e metadados com autor e timestamp · Doers hoje: ausente
- [ ] N-275 · P1 · Histórico, lixeira e restauração · Prévia de revisão — Ler versão sem alterar página e mostrar diferenças pertinentes · Doers hoje: ausente
- [ ] N-276 · P1 · Histórico, lixeira e restauração · Restaurar revisão — Criar revisão nova com conteúdo histórico e trilha preservada. Restaurar depois de revogar grant usa ACL vigente e mantém o ator revogado sem acesso · Doers hoje: ausente
- [ ] N-277 · P1 · Histórico, lixeira e restauração · Lixeira de registros — Arquivar/restaurar linha sem perder propriedades, relações e anexo · Doers hoje: ausente
- [ ] N-278 · P1 · Histórico, lixeira e restauração · Lixeira de propriedades — Restaurar definição e seus valores sem remapear IDs existentes · Doers hoje: ausente
- [ ] N-279 · P2 · Histórico, lixeira e restauração · Retenção configurada — Exibir janela de retenção aplicada e preservar arquivo regulado conforme política Doers · Doers hoje: ausente
- [ ] N-280 · P2 · Histórico, lixeira e restauração · Auditoria de restauração — Reconciliar ACL de destino e confirmar autor, revisão e ação · Doers hoje: ausente

## Importar/exportar

Referências no [ledger](EVIDENCIAS.md) · `D11`

- [ ] N-281 · P1 · Importar/exportar · Importar Markdown e texto — Converter arquivos em páginas com relatório por bloco incompatível · Doers hoje: ausente
- [ ] N-282 · P1 · Importar/exportar · Importar CSV — Pré-visualizar encoding e cabeçalhos, mapear tipos e deduplicar em retry · Doers hoje: ausente
- [ ] N-283 · P2 · Importar/exportar · Mesclar CSV — Aplicar mapeamento explícito em base alvo e preservar registros anteriores · Doers hoje: ausente
- [ ] N-284 · P1 · Importar/exportar · Importar HTML — Sanitizar marcação e conservar links internos, headings e tabelas elegíveis · Doers hoje: ausente
- [ ] N-285 · P1 · Importar/exportar · Importar workspace Notion — Ingerir pacote sintético com árvore, registros, anexos e relatório verificável sem login. Ausente em R00 b2ee2bf. R01 5f41baa contém o candidato dist/workspace-plan-import.js, condicionado à integração · Doers hoje: ausente
- [ ] N-286 · P2 · Importar/exportar · Importar formatos adicionais — Tratar DOCX, PDF e exportações de ferramentas com adaptadores e relatório de perdas · Doers hoje: ausente
- [ ] N-287 · P1 · Importar/exportar · Exportar Markdown/CSV — Recriar árvore legível e CSV de propriedades com links para arquivos autorizados · Doers hoje: ausente
- [ ] N-288 · P2 · Importar/exportar · Exportar PDF — Produzir paginação legível, incluir conteúdo selecionado e omitir chrome de edição · Doers hoje: ausente
- [ ] N-289 · P2 · Importar/exportar · Exportar HTML/ZIP — Emitir páginas relacionadas, assets emitidos por referência e percurso autorizado · Doers hoje: ausente
- [ ] N-290 · P2 · Importar/exportar · Exportar área/organização — Processar job com progresso, download com expiração e auditoria · Doers hoje: ausente

## Personalização da página

Referências no [ledger](EVIDENCIAS.md) · `D02`, `D03`

- [~] N-291 · P0 · Personalização da página · Ícone de página — Escolher emoji ou ícone próprio, limpar e renderizar na árvore e no título (evidência `backend/office_workspace_pages.py`) · Doers hoje: parcial
- [~] N-292 · P1 · Personalização da página · Capa — Adicionar, reposicionar e remover capa própria com fallback e sem asset da referência (evidência `backend/office_workspace_pages.py`) · Doers hoje: parcial
- [ ] N-293 · P1 · Personalização da página · Fonte da página — Alternar estilos normal, serifado e mono usando fontes do sistema · Doers hoje: ausente
- [ ] N-294 · P1 · Personalização da página · Texto pequeno — Aplicar densidade por página com zoom e legibilidade preservados · Doers hoje: ausente
- [ ] N-295 · P1 · Personalização da página · Largura inteira — Alternar entre coluna de leitura e conteúdo largo sem reorganizar dados · Doers hoje: ausente
- [~] N-296 · P1 · Personalização da página · Tema claro/escuro/sistema — Há tema escuro pela preferência do sistema. Adicionar seletor individual claro/escuro/sistema com persistência e validar contraste em página, menus e bases (evidência `dist/work-ui.css`, `dist/workspace-pages.css` e `dist/workspace-databases.css`) · Doers hoje: parcial
- [ ] N-297 · P1 · Personalização da página · Controle de backlinks — Escolher exibição expandida, compacta ou oculta por página · Doers hoje: ausente
- [ ] N-298 · P1 · Personalização da página · Sumário flutuante — Saltar para títulos e acompanhar a seção atual sem capturar o foco · Doers hoje: ausente
- [ ] N-299 · P2 · Personalização da página · Cabeçalho e propriedades — Fixar campos prioritários e controlar posições e visibilidade no layout da base · Doers hoje: ausente

## Atalhos

Referências no [ledger](EVIDENCIAS.md) · `D04`, `D01`, `A05`

- [ ] N-300 · P0 · Atalhos · Escopo de atalhos — Provar Mod+K em macOS e Windows no shell, caret sem seleção, seleção, grid sem/com edição, peek e durante IME conforme matriz UX · Doers hoje: ausente
- [~] N-301 · P0 · Atalhos · Menu de blocos por teclado — Acionar barra, setas, Enter e Escape com retorno de foco verificável (evidência `src/task-page-blocks.js`) · Doers hoje: parcial
- [x] N-302 · P0 · Atalhos · Novo e copiar link — `workspace-round-one.browser.mjs` cria pelo `+`. `workspace-round-two.browser.mjs` copia o link canônico de página livre e registro. No navegador, criação e cópia usam controles da interface e Mod+N/Mod+L seguem o host.
- [x] N-303 · P1 · Atalhos · Atalhos de navegação — `workspace-round-two.browser.mjs` usa Mod+[ e Mod+] para Voltar e Avançar e Mod+Shift+U para subir. Playwright e `workspace-navigation.dom.test.mjs` verificam que campo de texto conserva a entrada.
- [~] N-304 · P1 · Atalhos · Atalhos de formatação — Implementar tabela de UX e testar colisões por plataforma (evidência `src/task-page-editor.js`) · Doers hoje: parcial
- [ ] N-305 · P1 · Atalhos · Atalhos de seleção e movimentação — Selecionar bloco/intervalo, duplicar, mover e alternar ação do bloco · Doers hoje: ausente
- [ ] N-306 · P2 · Atalhos · Consulta a atalhos — Abrir ajuda pesquisável com combinações traduzidas e específicas da plataforma · Doers hoje: ausente
- [ ] N-393 · P2 · Atalhos · Atalhos específicos do desktop — Validar fechar aba/janela, duplicar URL, colar texto puro, reset de zoom e última aba no host aplicável e manter convenções do navegador · Doers hoje: ausente
- [ ] N-394 · P1 · Atalhos · Precedência de preenchimento no grid — Mod+R preenche à direita só com grid apto e seleção válida, Mod+D preenche abaixo. Em editor ou fora do grid Mod+R permanece com o host · Doers hoje: ausente
- [ ] N-416 · P2 · Atalhos · Busca de qualquer aplicativo no desktop — Host compatível permite habilitar e remapear atalho padrão Shift+Mod+K e oferece Busca no menu. Web mantém ação interna de busca · Doers hoje: ausente

## Mobile

Referências no [ledger](EVIDENCIAS.md) · `D12`

- [x] N-307 · P0 · Mobile · Navegação compacta — `workspace-round-two.browser.mjs` abre a árvore por toque em 390 px. Voltar do navegador fecha o painel e devolve foco ao acionador. Escolher outra página fecha o painel e deixa a página de origem disponível em Voltar. Captura `navegacao-aberta-390.png`.
- [~] N-308 · P0 · Mobile · Editor com teclado virtual — Editar e abrir comandos sem encobrir seleção, respeitando viewport visual e IME (evidência `dist/workspace-pages.js`) · Doers hoje: parcial
- [ ] N-309 · P1 · Mobile · Barra contextual de toque — Mostrar controles de formatação e inserção acima do teclado virtual · Doers hoje: ausente
- [~] N-310 · P1 · Mobile · Views adaptadas — Visualizar calendário, quadro e tabela por scroll local sem overflow da página (evidência `dist/workspace-pages.css`) · Doers hoje: parcial
- [ ] N-311 · P1 · Mobile · Comentários no toque — Abrir e enviar thread com compositor, teclado e rolagem independentes · Doers hoje: ausente
- [ ] N-312 · P1 · Mobile · Menus e alvos de toque — Acessar por toque ou teclado todas as ações dependentes de hover no desktop · Doers hoje: ausente
- [ ] N-313 · P1 · Mobile · Safe areas e orientação — Manter título e ações utilizáveis a 390 px, paisagem e 200% de zoom · Doers hoje: ausente
- [ ] N-314 · P2 · Mobile · Abrir links e compartilhar — Resolver deep link e compartilhar URL autorizada pelo menu do sistema quando suportado · Doers hoje: ausente
- [ ] N-315 · P2 · Mobile · Menu de criação móvel — Criar página, nota e registro de destino autorizado com gesto ou ação visível · Doers hoje: ausente

## Notificações

Referências no [ledger](EVIDENCIAS.md) · `D10`, `D12`

- [ ] N-316 · P0 · Notificações · Notificação de menção — Criar evento interno único por destinatário autorizado e link de origem · Doers hoje: ausente
- [ ] N-317 · P1 · Notificações · Preferências por canal — Configurar in-app, e-mail e push com efeitos falsos nas fixtures · Doers hoje: ausente
- [ ] N-318 · P1 · Notificações · Seguir página — Escolher receber atividade da página e cancelar sem alterar acesso · Doers hoje: ausente
- [ ] N-319 · P1 · Notificações · Notificação de atribuição — Entregar evento ao membro ou perfil exato no ato de atribuir · Doers hoje: ausente
- [ ] N-320 · P1 · Notificações · Lembrete de data — Programar uma ocorrência, editar/cancelar e reagendar sem duplicação · Doers hoje: ausente
- [ ] N-321 · P2 · Notificações · Silenciamento temporário — Respeitar janela e fuso do destinatário sem perder a entrada consultável · Doers hoje: ausente
- [ ] N-322 · P2 · Notificações · Badge de não lidos — Atualizar contagem após confirmação de leitura e aplicar revogação imediatamente · Doers hoje: ausente
- [ ] N-323 · P2 · Notificações · Frequência por página — Escolher atualizações, comentários ou respostas e menções e preservar configuração pessoal · Doers hoje: ausente

## Desempenho e offline

Referências no [ledger](EVIDENCIAS.md) · `D12`

- [~] N-324 · P0 · Desempenho e offline · Paginação real de árvore e bases — Carregar até o fim sem teto silencioso e cursores estáveis sob edição (evidência `backend/office_workspace_pages.py` e `backend/office_workspace_databases.py`) · Doers hoje: parcial
- [ ] N-325 · P0 · Desempenho e offline · Renderização incremental — Percorrer 1.000 linhas sem truncamento, manter foco e scroll em atualização remota e respeitar o limite de DOM e latência da fixture UX · Doers hoje: ausente
- [~] N-326 · P0 · Desempenho e offline · Salvamento em rede instável — Exibir sincronizando/erro, repetir chave congelada e recuperar rascunho sem duplicatas (evidência `dist/work-autosave.js`) · Doers hoje: parcial
- [ ] N-327 · P1 · Desempenho e offline · Atualização multiusuário — Refletir mutações confirmadas sem clobber de edição local e reconectar a partir de cursor · Doers hoje: ausente
- [ ] N-328 · P1 · Desempenho e offline · Presença — Mostrar presença separada por pessoa/perfil com expiração e escopo · Doers hoje: ausente
- [ ] N-329 · P2 · Desempenho e offline · Edição colaborativa fina — Dois commits concorrentes em blocos distintos preservam ambos os textos. Texto no mesmo bloco ou estrutura alterada retorna conflito explícito. Repetir no replay offline · Doers hoje: ausente
- [ ] N-330 · P2 · Desempenho e offline · Selecionar páginas offline — Nos apps Doers compatíveis, baixar manualmente página por dispositivo, mostrar progresso e erro, repetir e remover pacote sem apagar o original. Browser exibe alternativa online · Doers hoje: ausente
- [ ] N-331 · P2 · Desempenho e offline · Ler offline — Abrir snapshot local de ator ativo e escopo explícito, sinalizar atualização pendente e estado indisponível para recurso fora do pacote · Doers hoje: ausente
- [ ] N-332 · P2 · Desempenho e offline · Fila de edição offline — Criar filha de pai baixado e editar blocos essenciais localmente. Revalidar ACL e revisão antes do replay, preservar chave e explicitar conflito ou revogação · Doers hoje: ausente
- [ ] N-333 · P2 · Desempenho e offline · Limpar cache — Revogar acesso, trocar organização ou sair invalidando partições locais, inclusive anexos · Doers hoje: ausente
- [ ] N-334 · P2 · Desempenho e offline · Orçamento de performance — Medir tecla→paint, abertura fria/quente e consulta de base em fixtures sintéticas e exigir p95 e limites de DOM definidos em UX.md · Doers hoje: ausente
- [ ] N-388 · P2 · Desempenho e offline · Escopo do pacote offline — Baixar pai e 50 linhas autorizadas da primeira view, sem baixar filha ou linha 51 até seleção explícita. Anexo exige inclusão autorizada individual · Doers hoje: ausente
- [ ] N-389 · P2 · Desempenho e offline · Controles offline — Operar cache por dispositivo, editar apenas tipos suportados e bloquear compartilhamento, permissões, formulários, embeds, automação e IA enquanto offline · Doers hoje: ausente
- [ ] N-408 · P2 · Desempenho e offline · Gerenciar downloads offline — Pesquisar, abrir e remover pacote no dispositivo. Identificar origem manual/automática e isolar de outro aparelho ou ator · Doers hoje: ausente
- [ ] N-409 · P2 · Desempenho e offline · Download automático opt-in — Baixar recentes/favoritos conforme política Doers. Desligar cancela pendentes e retira apenas pacotes exclusivamente automáticos, preservando manuais · Doers hoje: ausente

## Agentes nativos

Referências no [ledger](EVIDENCIAS.md) · `C01`

- [~] N-335 · P0 · Agentes nativos · Identidade com perfil — Verificar organização, vínculo pai e perfil Hermes e rejeitar perfil inexistente, sem fallback · Rodada 01 — `test_verified_workspace_tools_share_human_commands_and_persist_profile_author` comprova sessão Office, perfis distintos, sessão encerrada, perfil ausente e revogação no recorte de páginas.
- [x] N-336 · P0 · Agentes nativos · Agente atribuível na tarefa — Atribuir ao perfil exato autorizado e preservar identidade distinta de criador (evidência `backend/office_work.py`) · Doers hoje: existe
- [x] N-337 · P0 · Agentes nativos · Agente mencionável no comentário — Selecionar UUID pai e perfil de outro agente autorizado e persistir par exato (evidência `backend/test_work_comment_mentions.py`) · Doers hoje: existe
- [ ] N-338 · P0 · Agentes nativos · Listar projetos por agente — doers_tasks_list_projects resolve preferências e pagina somente alvos autorizados · Doers hoje: ausente
- [ ] N-339 · P0 · Agentes nativos · Listar tarefas por agente — doers_tasks_list_tasks aplica projeto, consulta, filtros e cursor ao provedor selecionado · Doers hoje: ausente
- [ ] N-340 · P0 · Agentes nativos · Ler tarefa por agente — doers_tasks_get_task retorna revisão, URL e referência opaca sob ACL · Doers hoje: ausente
- [~] N-341 · P0 · Agentes nativos · Criar tarefa por agente — doers_tasks_create_task admite chamada autenticada estruturada e replay sem duplicar (evidência `backend/office_work.py`) · Doers hoje: parcial
- [~] N-342 · P0 · Agentes nativos · Atualizar tarefa por agente — doers_tasks_update_task usa expected_revision e replay sem repetir efeitos (evidência `backend/office_work_proposals.py`) · Doers hoje: parcial
- [~] N-343 · P0 · Agentes nativos · Comentar tarefa por agente — Via registry, validar revisão explícita de get_task, ausente, vencida e retry após commit com autoria de perfil. Office já valida precondição e dedupe (evidência `backend/office_work_deliveries.py`) · Doers hoje: parcial
- [ ] N-344 · P0 · Agentes nativos · Adaptador nativo — TaskProvider mapeia erros tipados e preserva ctx integral até Office · Doers hoje: ausente
- [ ] N-345 · P0 · Agentes nativos · Provedor verificado — Registry retorna ProviderNotConnected e orientação se provedor externo não está verificado · Doers hoje: ausente
- [ ] N-346 · P0 · Agentes nativos · Listar e pesquisar páginas — Consultar árvore/FTS do ator com cursores e referência opaca para agente · Doers hoje: ausente
- [~] N-347 · P0 · Agentes nativos · Criar e mover página — Agente usa os mesmos comandos de usuário com revisões de alvos e auditoria · Rodada 01 — `test_verified_workspace_tools_share_human_commands_and_persist_profile_author` comprova criação pela operação compartilhada, revisão do pai e auditoria. Movimento por agente pendente.
- [~] N-348 · P0 · Agentes nativos · Ler e alterar blocos — Agente consulta e aplica lote atômico a qualquer documento autorizado · Rodada 01, correção — A suíte Python confirma leitura e lote atômico em páginas livres e no documento de registros, com revisão, idempotência e auditoria por vínculo e perfil. As ferramentas de base e propriedades seguem N-349–351.
- [ ] N-349 · P0 · Agentes nativos · Consultar base e views — Agente recebe esquema, seleção tipada e paginação sem dados restritos · Doers hoje: ausente
- [ ] N-350 · P0 · Agentes nativos · Alterar esquema e registros — Agente usa revisões da fonte e registro nas operações necessárias e recebe erros estruturados · Doers hoje: ausente
- [ ] N-351 · P1 · Agentes nativos · Gerir views e filtros — Via agente criar, renomear, reordenar, duplicar, copiar link, atualizar e excluir view com revisões de alvo, ACL de fonte e fallback da view ativa · Doers hoje: ausente
- [ ] N-352 · P1 · Agentes nativos · Operar ACL e teamspace — Via agente listar, conceder e revogar acesso de recurso, administrar área e membro sob capacidades próprias. Fechamento requer as duas famílias do MODELO.md · Doers hoje: ausente
- [ ] N-353 · P1 · Agentes nativos · Gerir discussões e inbox — Via agente iniciar discussão, responder, editar, resolver e reabrir, ler avisos e atualizar leitura/arquivo com autor completo e ACL de âncora e recurso · Doers hoje: ausente
- [ ] N-354 · P1 · Agentes nativos · Lixeira e restauração — Agente arquiva ou restaura recurso autorizado com revisão e auditoria · Doers hoje: ausente
- [ ] N-355 · P1 · Agentes nativos · Ativar template e botão — Agente confirma efeitos autorizados com mesma detecção de duplicata · Doers hoje: ausente
- [ ] N-356 · P1 · Agentes nativos · Configurar automação — Operação com revisão de regra, capacidades de destino e trilha causal · Doers hoje: ausente
- [ ] N-357 · P1 · Agentes nativos · Transferir ou exportar conteúdo — Ator agente cria job permitido, consulta estado e recebe resultado autorizado · Doers hoje: ausente
- [ ] N-358 · P1 · Agentes nativos · Preferências e navegação pessoal — Agente pode gerir favoritos, salvos, avisos e preferências do próprio ator · Doers hoje: ausente
- [ ] N-359 · P1 · Agentes nativos · Anexos e aparência — Agente usa operações auditadas de upload, prévia e metadados sem caminhos privados · Doers hoje: ausente
- [~] N-360 · P0 · Agentes nativos · Idempotência e revisão — Timeout seguido de replay preserva uma mutação e versão obsoleta falha em toda superfície · Rodada 01 — `tests/workspace-round-one.browser.mjs` e `test_verified_workspace_tools_share_human_commands_and_persist_profile_author` comprovam replay e conflito no recorte da criação/edição nativa de páginas.
- [~] N-361 · P0 · Agentes nativos · Auditoria com ator completo — Cada mutação registra organização, vínculo, perfil, operação e revisão sem corpo ou segredo · Rodada 01 — `test_verified_workspace_tools_share_human_commands_and_persist_profile_author` comprova auditoria com organização, vínculo, solicitante, perfil, operação e revisão nas escritas de página livre.
- [ ] N-362 · P0 · Agentes nativos · Paridade de operações — Conferir cada ação persistida da UI na matriz do MODELO.md ao fechar a onda, usando a mesma operação, capacidades, revisão e idempotência por ator · Doers hoje: ausente
- [ ] N-363 · P1 · Agentes nativos · Eventos para agentes — Cursor autenticado entrega eventos autorizados e conserva a identidade de origem · Doers hoje: ausente
- [ ] N-397 · P1 · Agentes nativos · Ler e restaurar versões por agente — Listar versões, abrir prévia autocontida e restaurar com revisões atuais e ACL vigente via mesmas operações da página humana · Doers hoje: ausente
