# UX do Espaço de trabalho Doers

As medidas na coluna **Doers** são critérios iniciais de implementação. A marca, os componentes e os estados visuais seguem a linguagem Doers. A geometria de leitura, a hierarquia de navegação e a interação com blocos e views se apoiam nas evidências públicas. Use fontes do sistema e os ícones próprios elegíveis de `dist/ui.js`. Se um glifo existente vier de fonte proprietária ou sem licença demonstrável, desenhe substituto próprio antes de usar. Registre origem e licença dos glifos novos na nota da implementação. [Ledger](EVIDENCIAS.md)

## Mapa de navegação

| Ponto de entrada | Destino e retorno |
| --- | --- |
| App Doers → Espaço de trabalho | Abre último recurso autorizado, ou a raiz do módulo. A lateral pertence ao módulo e o seletor de organização pertence à Doers |
| Lateral → Início | Recentes, Favoritos, áreas da equipe, Compartilhadas e Privadas. Acesso a Minhas tarefas, Biblioteca e Lixeira. Busca, Caixa de entrada e Nova ficam em posições estáveis |
| Grupo da árvore → Página ou Base | Link abre rota canônica, seta expande filhos ou views autorizadas da base. A view selecionada fica marcada na árvore e na faixa de abas. `+` cria no destino, `⋯` opera sobre recurso. Clique secundário abre mesmas ações. Pai visível na trilha de navegação |
| Início → Minhas tarefas | Lista consolidada por pessoa ou perfil ativo, com prazo, status e fonte. A linha abre a origem. Editar na lista confirma na mesma origem. Estado vazio distingue bases ainda não convertidas e ausência de atribuições |
| Nova página → Título e corpo | Nome em foco. `/` insere no cursor. Atalho equivalente aparece no menu. Um registro novo pode partir do template padrão ou de uma escolha explícita |
| Base → Aba → Registro | View é URL endereçável. A linha abre no modo da aba (lateral, centro ou completo). Escape fecha o peek e restaura célula, cursor e scroll |
| Seção da árvore → Mais | Abre lista paginada da seção. A referência documenta 5 até todas. A Doers escolhe limite inicial 8 e opções 5, 8, 15 ou todas, persistidas por ator e seção no menu Mais. A expansão inline de filhos e views preserva posição. Escape ou Voltar retorna foco a Mais |
| Busca → Resultado | Navega até página, view ou bloco autorizado. Preserva pesquisa ao voltar no mesmo contexto. URL persistente usa ID, com título descritivo opcional |
| Caixa de entrada → Evento | Abre página, propriedade ou thread indicada. Painel pode permanecer aberto. Links indisponíveis preservam aviso sem detalhes da origem revogada |
| Página → Compartilhar, histórico, lixeira | Ações no cabeçalho. Modais têm pilha de Escape. Restaurar abre página em destino permitido e mantém link antigo quando a ID é a mesma |
| Configurações → Predefinições de navegação | Gestor publica padrão e administra presets em desktop/web. Personalização própria conserva seu estado. Restaurar reaplica padrão. Abas opcionais entram pelo seletor da lateral |
| Página → Abas, wiki e apresentação | Abas ficam junto do trecho que contêm. Abrir âncora seleciona a aba. Wiki inclui Início, Todas e Minhas. Apresentar abre tela de leitura e volta ao mesmo bloco/menu |
| Página → Notas de reunião | Inserir no editor e abrir resumo, transcrição ou mídia conforme ACL. Índice abre a nota, com ação de arquivar em base e rota para origem |
| Configurações → Offline | Em app instalado, pesquisar e abrir downloads, identificar origem, remover cópia do aparelho e ajustar downloads automáticos |
| Library → Coleções | Recentes, favoritos, áreas, compartilhadas e privadas. Pesquisa e ações múltiplas respeitam ACL. Exibir uma lista vazia quando a coleção está acessível e sem registros |

Na referência pública, Início é uma aba da lateral, Caixa de entrada é atalho fixo no alto e o seletor de workspace fica no rodapé. O Help mostra variações de aba e composição personalizável. Na Doers o cabeçalho global e o seletor existente conservam a linguagem do app. Rotas propostas sob o módulo `/workspace`, `/workspace/pages/:id#block-:id`, `/workspace/bases/:id?view=:id&item=:id`, `/workspace/inbox`, `/workspace/library` e `/workspace/trash` são interface Doers. Use o roteador do app para compatibilizar deep links legados. [D01](EVIDENCIAS.md#documentação-pública)

## Composição de telas

Todas as medidas em CSS px a 100%, com unidades relativas para texto. Desktop de homologação 1440×900. Lista e toolbar têm foco visível mesmo com menus próximos ao limite da viewport.

| Tela ou região | Doers | Interação |
| --- | --- | --- |
| Shell | Cabeçalho local de 48 px dentro da área do módulo. Lateral inicial 248 px, limites 208–352 px, divisória visível de 1 px e região de ação maior. Scroll próprio em árvore e conteúdo | Lateral bloqueada no desktop e por cima do conteúdo se estreita. Arrastar e usar setas sobre separador focável, com mínimo/máximo anunciados |
| Árvore | Linhas de 30 px, padding 8 px, recuo 14 px por nível, ícones 16 px, área de ação visível no foco. Dividir por espaço vertical de 12 px | Expandir/clicar em controles distintos. Ordenação explícita, atalho para criar, opção de mover com teclado |
| Página | Coluna de leitura de até 704 px, margem horizontal mínima de 48 px no desktop. Sem capa, título começa 56 px abaixo da barra, ou 72 px quando há ícone. No mobile, 32 px sem ícone. Título 38/44 px, 700. Título de bloco H1 30/38, H2 24/32, H3 19/26. Corpo 16/24, peso 400. Área de rodapé de 80 px | Scroll único para corpo e metadados. Ações de inserção aparecem ao hover/foco e via teclado. Largura inteira usa margem local de 48 px e preserva alinhamento do título |
| Página com capa | Capa 208 px desktop, 128 px mobile. Ícone próprio 56 px desktop, 48 px mobile e controle de reposição no foco. Propriedade simples 32 px por linha, rótulo até 144 px e quebra em telas pequenas | Posição da capa é preferência do documento. Arraste com alternativa por botão/setas. Valores vazios mostram ação quando editáveis |
| Editor | Gutter com zona de 38 px, 4 px entre blocos de texto e agrupamento semântico. Menu contextual de 304 px, limitado localmente a 284–328 px se houver espaço e ao viewport no mobile, altura máxima 320 px, opção de 32 px. Toolbar de seleção 36 px | Menu junto ao caret ou acionador, muda de lado conforme espaço. Setas movem item ativo, Enter aplica, Escape restaura seleção. Reaproveitar editor para tarefa, registro e página |
| Base em página | Cabeçalho de 96 px sem descrição, mais 24 px quando há descrição. Faixa de controles de 40 px, uma linha no desktop e quebra em duas quando necessário. Tabela usa área larga com overflow local | Alternar abas mantém mesmas linhas e ID de origem. Novo registro e propriedades ficam perto da view. Colunas densas são redimensionáveis |
| Base embutida | Mesma semântica com título 20/28 px e controles em duas linhas se necessário. Margem vertical de 16 px em relação aos blocos | Mantém edição autorizada na fonte. Abas e filtros editáveis conforme capacidade. Uma origem indisponível não quebra a página |
| Tabela | Cabeçalho 32 px, linhas de 34 px, inicial 180 px para título e 112 px para demais células, mínimos 112/72 px. Grid e borda de foco visíveis | Células com setas/Tab, edição em Enter, Esc cancela. Multi-seleção não sequestra seleção de texto em campos. Leitura/edição distinguíveis por ícone e foco |
| Quadro | Colunas de 256 px, gap 12 px, cabeçalho 36 px, cartões 44 px mínimos e padding 10 px. Overflow horizontal local | Arrastar com indicação de origem/destino e autoscroll. Teclado usa modo mover e anuncia grupo. Não perder cartão em falha |
| Lista | Linhas de 36 px. Ícone/título primeiro, propriedades visíveis em colunas flexíveis. Grupos têm rótulo e contagem autorizada | Teclado mantém posição ao atualizar. Ações de grupo/registro acessíveis por menu da linha |
| Calendário | Cabeçalho de 40 px. Sete colunas de largura igual, altura mínima 96 px por dia no desktop. Eventos de 26 px | Navegar mês/semana, Hoje, abrir item, criar no dia. Vários itens usam expansão acessível no espaço da célula |
| Linha do tempo | Trilho 224 px, régua 40 px, linhas de 38 px. Régua e rótulos fixos no scroll do intervalo | Escala e Hoje preservam foco. Alteração de intervalo por alça ou campos. Mostrar efeitos antes de ajustar dependentes |
| Feed | Coluna de até 740 px, cards com resumo e campos visíveis, lacuna vertical de 12 px | Rolar incrementalmente, abrir registro e navegar de volta sem perder a posição |
| Galeria | Grid responsivo, cartão mínimo 200 px, gap 12 px e prévia 4:3 opcional | Mesmo conteúdo de registro. Preferência de ajuste de imagem e campos visíveis. Skeleton usa mesma grade |
| Gráfico, formulário, mapa e dashboard | Gráfico inicial 320 px de altura e alternativa tabular, formulário de até 600 px, mapa 360 px e lista, dashboard em grade responsiva de 12 colunas com gap 16 px | Detalhes de gráfico reavaliam ACL. Formulário agrupa erros e mantém respostas. Ajustes exibem preview de confirmação e prévia de cor/texto do botão. Após commit, mover foco ao título da confirmação e anunciar status. Pino tem equivalente na lista. Widgets deslizam para coluna única e permitem mover por menu |
| Peek lateral ou central | Lateral padrão de 480 px com divisor e scroll próprio. Limites e fallback na seção abaixo. Central de até 760 px e 80 dvh. Botão Expandir em ambos | Lateral deixa base consultável, central usa modal inerte. Anterior/próximo segue view aplicada e ignora registros sem acesso. Fechar devolve foco ao acionador válido |
| Busca | Diálogo até 640 px, altura até 70 dVH, busca de 44 px e linha de 42 px. Margem de 16 px em tela pequena | Resultado selecionado por seta e leitor recebe contagem atual. Mostrar recentes antes de digitar e cancelar busca anterior |
| Discussão e Caixa de entrada | Rail padrão de 344 px, redimensionável de 324 a 360 px, grupos separados por 12 px, linha de aviso de pelo menos 44 px. Composer começa com 40 px e cresce até 160 px antes de scroll | Clique abre origem e thread. Fechar ou alternar assunto preserva rascunho separado pelo ID. Operações lido/arquivado confirmadas em tela |
| Minhas tarefas e sprint | Lista de 36 px por linha, toolbar de 40 px, fonte/status/prazo na ordem de leitura. Sprint usa a mesma base com grupos Atual, Próximo e Backlog | Na linha, Enter abre a origem. Botão concluir mostra prévia do destino das incompletas e mantém foco no acionador se cancelado |
| Sugestões e analytics | Sugestão usa rail de 344 px ou drawer, texto inserido/removido usa marca visual e rótulo. Analytics usa rail de 344 px e tabela alternativa ao gráfico | Entrar/sair de Sugestão pela barra da página. Aceitar/rejeitar exige permissão, em conflito manter a thread. Configuração de privacidade indica o escopo |
| Compartilhar | Popover ou modal de 440 px no desktop, limitado pela viewport. Campo de destinatário, lista de acesso e estado efetivo da publicação | Rótulos exibem capacidade e origem herdada. Prever acesso após mover. Revogação invalida dados em tela e devolve foco |
| Histórico, lixeira e Biblioteca | Rail de 328 px para histórico e prévia no canvas. Lista de lixeira com linha de 40 px, nome, local permitido, data e ação no fim. Biblioteca com filtro de escopo e paginação | Abrir versão como leitura. Restaurar a partir de confirmação de destino. Roles autorizadas veem resultados coerentes com árvore |
| Abas de conteúdo e wiki | Faixa de 36 px, overflow de abas e painel abaixo. Wiki reusa largura de página e tabela de 34 px por linha. Controle de verificação junto do título | Aba tem nome mesmo em modo ícone. Esquerda/direita, Home/End e Enter/Espaço. Reordenar por menu e mover foco à aba vizinha ao remover. Selo com texto de vigência, sem anúncio repetido |
| Apresentação | Desktop/web ocupa viewport, fundo Doers e slide ajustado à área com controles de 44 px. Primeiro slide usa título e ícone | Menu, atalho ou início no bloco. Setas e botões avançam/voltam. Escape ou Fechar retorna ao acionador e mantém scroll. Links ficam inertes. Player sem capa, notas do apresentador ou link de compartilhamento |
| Notas de reunião | Bloco com toolbar de 36 px, abas Resumo/Transcrição e mídia em controle separado. Arquivar abre seletor de destino. Índice usa linhas de 40 px | Estado textual para consentimento, gravando/pausado, processando, parcial e falha. Antes de iniciar, exibir consentimento e permissão. Tab leva a controles e painel ativo |
| Configurações offline | Lista local com busca de 44 px, linha de 44 px, origem, tamanho e último sync. Ajuste de automáticos acima da lista | Abrir/remover via teclado ou toque. Vazio e busca sem resultados têm mensagens distintas. Desligar confirma a atualização e mantém foco no ajuste |
| Importar, exportar e automações | Modal de até 640 px, passos no corpo e rodapé de 48 px. Regras em painel de até 520 px | Prever mapeamento e efeitos. Progresso persistente e reentrada pelo job. Falhas identificam a etapa e a próxima ação segura |

### Painéis, abas e retorno

- Peek lateral Doers abre a 480 px, limitado a 420–600 px, deixando 320 px úteis para a base. A largura útil é a área de conteúdo após a lateral persistente. Se faltar espaço para 420 + 320, use centro. Abaixo de 600 px use painel de largura total. Na referência estática, o mínimo inicial é 564 px e a largura inicial usa metade do espaço de entrada com teto de 980 px, limitada ao espaço disponível. Centro externo mede 960 px. A Doers escolhe 760 px no máximo e margem de 16 px por lado para preservar a leitura no shell próprio. [W07](EVIDENCIAS.md#resumo-de-achados-estáticos)
- Inbox e discussão usam 344 px por padrão. A referência estática registra inbox de 390 px dentro de 320–600 px. Os painéis da Doers persistem largura por ator e tipo, com resize por arraste ou setas de 16 px (Shift para 32 px, Home/End para limites), anúncio e clamp ao redimensionar viewport. Se a soma deixar menos de 320 px úteis, os painéis secundários alternam em vez de abrir lado a lado. Abaixo de 600 px tornam-se drawers de largura total.
- Tabela, quadro, lista e timeline abrem lateral por padrão. Calendário e galeria abrem no centro. Cada view persiste lateral, centro ou completo. O primeiro fluxo P0 é tabela → peek → fechamento na mesma linha. Modos configuráveis por view ficam no P1. Modos estreitos mudam só a apresentação local. Manter aba selecionada por ID e conferir link ao copiar. Ao excluir a ativa, selecionar vizinha à direita, depois à esquerda. Se for a última, abrir uma tabela padrão para fonte autorizada ou o vazio, conforme modelo. Restaurar foco na aba escolhida e anunciar a mudança. [D06](EVIDENCIAS.md#documentação-pública)

## Tokens verificados no cliente público

| Evidência | Observado no artefato | Uso Doers |
| --- | --- | --- |
| C01-css, `77281-…css`, `:root,.notion-light-theme` e `.notion-dark-theme` | Superfície primária `#fff/#191919`, secundária `#f9f8f7/#202020`, realçada `#f0efed/#383836` | Adotar hierarquia do tema Doers e variações claro/escuro/sistema |
| C01-css, mesmas regras | Texto primário `#2c2c2b/#f0efed`, secundário `#7d7a75/#ada9a3`, borda primária `#e6e5e3/#383836` | Usar pares Doers abaixo para rótulos, placeholders e estados. Os secundário/terciário observados sobre branco medem 4,27:1 e 2,67:1 |
| C02-css, `main-…css`, componentes | `.notion-focusable-token:focus-visible` usa raio 3 px e anéis de 2/4 px. Citação usa borda de 1 px. CSS de código registra line-height 1,5 e padding de 1 em em bloco | Raio local de 5–6 px em controles, 8–10 px em overlays. Anel Doers de 2 px com offset de 2 px. Corpo mono com `ui-monospace` |
| C02-css, `.notion-citation-mention-token` e temas | Contorno/sombra interna de 1 px em citação numerada, com mudança em hover | Sombras semânticas Doers em menus `0 6px 24px rgb(0 0 0 / .13)`, borda fina e fundo sólido em contraste aumentado |
| C02-css, `.notion-fadein*` | Fades ease-in 230, 330 e 600 ms, com regras dedicadas de movimento reduzido no bundle | Status de salvamento imediato. Popover 120–160 ms, painel 160–220 ms, apenas transformação/opacidade quando possível |
| C02-css, consultas `@media` | Limites públicos incluem 600, 768, 800, 899, 900, 999, 1020, 1025 e 1123 px, associados a componentes diferentes | Escolha Doers: recolher lateral abaixo de 900 px e usar drawers abaixo de 600 px. Validar 599/600 e 899/900. A mídia de tablet da referência mede a coluna de conteúdo |
| C02a-css, espaçamento e skeleton | Gap 12 px no grid de atalhos e margem inline de 2 px em menção. Skeleton de calendário 700 ms e de linha do tempo 500 ms | Reutilizar o ritmo 4/8/12/16 px e manter skeleton com a geometria do destino, respeitando movimento reduzido |
| C03-css, `print.0024fd93.css` | Impressão oculta lateral, overlays, topbar e presença | Estilo próprio de exportação/impressão mantém título, corpo, links e dados autorizados |
| W07 e C02a-css | Módulos estáticos de peek e rail, mais CSS de atalhos de Início. Lateral default com mínimo 564 px e teto inicial 980 px, centro externo 960 px, inbox 390 px com clamp 320–600. Grid de atalhos passa de quatro a duas colunas a ≤768 px | As dimensões Doers e a regra de fallback estão acima e abaixo. Adotar quatro para duas colunas em Início a ≤768 px. Esse seletor CSS mede apenas a grade de atalhos |
| C04-css · página normal | Coluna até 720 px e margem mínima de 96 px na regra base. Editor estreito 24 px, editor padrão 40 px, telefone 18 px e tablet com coluna de 708 px a partir de 900 px | Página Doers até 704 px, piso de 48 px desktop e 16 px no mobile. Larguras de lateral, gutter e tipografia da tabela de composição são escolhas Doers |
| C04-css · peek | Margens internas 76 px lateral e 126 px centro, com transição de colunas de 200 ms no centro | Peek Doers usa padding interno de 24 px lateral e 32 px central em desktop, 16 px abaixo de 600 px. Larguras externas vêm das escolhas de painéis acima |
| C04-css · formulário | Corpo de até 600 px e margens mínimas de 40 px no formulário comum | Manter teto de 600 px e margem mínima de 24 px desktop ou 16 px abaixo de 600 px |
| P01 | A página pública expõe o leitor e os ativos estáticos. A lateral logada e medidas computadas do editor ficaram sem captura | Geometria do shell/editor é decisão Doers. Peek tem evidência estática em W07 e o runtime autenticado segue sem medição |

Larguras 208/248/352, padding 8/16/24/48, textos 13/14/16 px e linhas 20/22/24 formam a escala inicial Doers, com variação por propósito do componente. Fontes `system-ui`, `ui-serif` e `ui-monospace` permitem ajuste de estilo por página sem incorporar arquivos licenciados. A marca Doers e seu sistema de cores mantêm distinção visual. [C01-css–C03-css](EVIDENCIAS.md#tokens-css)

### Combinações Doers para contraste

Superfícies primária, secundária e realçada são `#ffffff / #f7f7f9 / #eceef2` no claro e `#191b20 / #22252c / #303540` no escuro. Valores de contraste abaixo são o menor de cada par com as três superfícies daquele tema, calculado pela luminância relativa sRGB. Se o tema do app usar outro fundo, medir o par renderizado antes de reaproveitar. [WCAG 1.4.3 e 1.4.11](https://www.w3.org/TR/WCAG22/#contrast-minimum)

| Papel | Claro | Escuro |
| --- | --- | --- |
| Corpo, título e rótulo essencial | `#242630` · 12,96:1 | `#f1f2f4` · 10,97:1 |
| Texto secundário e estados de sucesso/erro/vazio | `#535966` · 6,05:1 | `#c2c7d1` · 7,25:1 |
| Placeholder, dica e status de salvamento | `#636979` · 4,72:1 | `#a7aebe` · 5,52:1 |
| Anel de foco, ícone e borda essenciais | `#2456ba` · 5,80:1 | `#a7bdff` · 6,65:1 |

Campo mantém rótulo programático visível. Erro e outros estados usam texto e ícone junto da cor, com fundo semântico apenas se o par final conservar 4,5:1. Bordas decorativas podem ser suaves. Em cores forçadas, usar contorno e cores do sistema. Em controles inativos, preservar rótulo legível e informar estado pela semântica nativa. [WCAG 1.4.1](https://www.w3.org/TR/WCAG22/#use-of-color)

## Estados e interação

| Estado | Comportamento esperado |
| --- | --- |
| Vazio | Raiz oferece criar página/base conforme capacidade. View filtrada oferece limpar filtro. View sem registros oferece Novo a quem pode criar. Inbox vazia comunica ausência de avisos |
| Carregando | Manter shell e breadcrumb estáveis, skeleton com a geometria do destino e `aria-busy` no trecho. Em troca rápida, cancelar ou ignorar respostas da rota anterior |
| Salvando | Feedback imediato e discreto. Sucesso visto após confirmação. A navegação preserva rascunho ou finaliza a aplicação. Rascunho em IME só confirma quando a composição termina |
| Falha e retry | Mostrar erro local e opção de repetir mesma intenção/chave. Manter edição local. Falha estrutural oferece voltar ou carregar novamente mantendo caminho |
| Conflito | Exibir versão remota e rascunho lado a lado quando útil. Reaplicar exige ação com nova base, seguida de nova chave. Toast nunca declara sucesso antes da resposta |
| Sem permissão | Sem conteúdo, título protegido, contagem, anexo ou sugestão. Link de pedir acesso só quando autorizado. Viewer vê ações de leitura. Erros 403/404 preservam foco e navegação |
| Offline | Nos apps instalados, mostrar progresso, bytes, último sync, remover e ação de retry. Configurações → Offline permite pesquisar, abrir e excluir cópia local, com indicação manual/automática e ajuste de recentes/favoritos por ator e dispositivo. Identificar filhos/linhas não baixados e tipos impedidos de editar. Na reconexão ocultar cache antigo até revalidar e anunciar descarte ou conflito de uma edição. Browser oferece fluxo online |
| Arraste | Realçar no pointer-down, aplicar limiar antes de iniciar gesto, acompanhar 1:1 e manter offset. Indicadores de destino e autoscroll locais. Escape cancela, rota de teclado executa o mesmo comando |
| Desfazer | Oferecer undo local para texto/estrutura recente e restauração persistida em lixeira/histórico para mutações confirmadas. Cada uma tem foco e anúncio distintos |

Feedback visual começa no acionamento e transições são interruptíveis. Menu emerge do acionador e fecha pelo mesmo eixo. Usar mola amortecida apenas se houver manipulação contínua e melhora observável. Press, hover e foco têm resposta direta. Em `prefers-reduced-motion`, retirar deslocamento, shimmer e overshoot. Skeletons de calendário e linha do tempo passam a estáticos, incluindo descendentes e pseudo-elementos. Alterações de foco e status continuam imediatas. Em forced colors, usar borda física e cores de sistema, inclusive no grid. [Apple Design e evidência CSS no ledger](EVIDENCIAS.md#tokens-css)

## Atalhos de referência e aplicação

`Mod` significa ⌘ no macOS e Ctrl no Windows/Linux. `Opt` significa Option no macOS e Alt no Windows/Linux. Uma tecla já usada pelo host, SO ou leitor de tela tem ação equivalente na UI e fallback de ajuda. O escopo segue a ordem IME e modal ativo, popup, editor ou grade e shell. [D04](EVIDENCIAS.md#documentação-pública)

| Contexto | Teclas ou entrada | Resultado de referência / aplicação |
| --- | --- | --- |
| Shell fora de bloco, campo, modal ou grid | Mod+K · Mod+P onde host desktop oferecer | Abrir busca, mostrar recentes no campo vazio e devolver foco ao acionador. Na web, Mod+P mantém impressão e Busca está no menu e na lateral |
| Editor com caret sem seleção, campo editável ou edição inline | Mod+K | Sem busca global. No editor, oferecer inserção de link com URL/texto; nos outros campos, ceder ao handler nativo e oferecer Busca pelo menu |
| Grade sem edição, no grid | Mod+K | Sem ação global enquanto grid captura navegação. Busca está disponível ao sair da grade ou pelo botão da lateral |
| IME em composição | Mod+K ou demais teclas do editor | Não interceptar evento em composição. Confirmar entrada antes de aceitar comando |
| Desktop no sistema | Shift+Mod+K | Default do host Notion com Command Search habilitado. Em host Doers compatível, permitir remapear/desativar e manter Busca no menu. Web depende da janela ativa |
| Página | Mod+F | Busca na página. Preservar pesquisa nativa em áreas onde o app não tem editor |
| Página | Mod+L | Copiar URL no desktop. No browser a barra de endereço mantém convenção. Oferecer botão Copiar link |
| Página | Mod+[ / Mod+] | Voltar / avançar |
| Página | Mod+Shift+U | Subir ao pai acessível |
| Lateral | `Mod+\` | Recolher ou reabrir, com retorno de foco ao último controle válido |
| Geral | Mod+Shift+L | Alternar claro/escuro |
| Geral | Mod++ / Mod+- | Ampliar/reduzir zoom, aceitando também zoom do navegador |
| Peek | macOS Ctrl+Shift+K/J · Windows Ctrl+K/J | Registro anterior/seguinte em controle de navegação não editável do peek. No editor, grade em edição e composição prevalece o contexto de entrada |
| Desktop | Mod+N · Mod+Shift+N | Criar página. Abrir nova janela do app |
| Desktop | Mod+W · Mod+Shift+W | Fechar aba ativa. Shift fecha janela. Mod+W pode fechar janela quando não houver aba aplicável. Navegador mantém a ação do host |
| Desktop | Mod+Opt+L | Copiar título da página como link. Web oferece ação no menu, preservando o host |
| Desktop e editor | Mod+Shift+V | Colar com o estilo do destino. No web, aceitar evento de colagem simples do host e manter opção de texto simples |
| Desktop | Mod+0 · Mod+9 | Resetar zoom e selecionar última aba. No web zoom e abas pertencem ao navegador |
| Desktop | Opt+Shift+clique | Abrir página em janela nova |
| Desktop | Mod+clique | Abrir link em aba nova. Outro workspace pode ter janela distinta no desktop da referência |
| Desktop | Ctrl+Tab · Ctrl+Shift+Tab | Próxima/anterior no host, com volta circular. Ordem e histórico ficam por aba. Web usa abas do navegador |
| Apresentação | macOS ⌘+Option+P · Windows/Linux Ctrl+Alt+P | Apresentar página em desktop/web onde disponível. Menu oferece mesma ação e início no bloco |
| Apresentação | ←/→ · Esc | Página anterior/seguinte e retorno ao ponto de abertura |
| Abas de conteúdo | ←/→ · Home/End · Enter/Espaço | Mover foco e ativar aba, com Tab para seu conteúdo |
| Desktop | Mod+T · Mod+Shift+T | Nova aba e reabrir última fechada. Esses atalhos pertencem ao host no browser |
| Desktop | macOS Ctrl+Shift+número, [ ou ] · Windows/Linux Alt+Shift+número, [ ou ] | Escolher workspace visível por posição, anterior ou seguinte, com volta circular |
| Inline | `:` + nome · macOS Ctrl+⌘+Espaço · Windows Win+. ou Win+ponto e vírgula | Emoji por autocomplete ou seletor do sistema |
| Texto | Enter · Shift+Enter | Novo bloco de texto contextual. Quebra no bloco |
| Texto | Mod+B, Mod+I, Mod+U, Mod+Shift+S, Mod+E | Negrito, itálico, sublinhado, tachado, código inline |
| Texto | Mod+K com seleção · Mod+V com URL e seleção | Abrir edição de link. Colar URL como link sobre seleção |
| Texto | Mod+Shift+M | Comentar onde a seleção está |
| Texto | Mod+Shift+H | Reaplicar última cor em contexto editável |
| Texto | Tab / Shift+Tab | Indentar/desindentar quando o contexto de bloco oferece aninhamento. Tab navega nos demais contextos |
| Texto | Mod+Z / Mod+Shift+Z | Desfazer/refazer local. Testar alternativa Ctrl+Y onde prevista pelo host e editor |
| Criação | macOS ⌘+Opt+0…9 · Windows/Linux Ctrl+Shift+0…9 | 0 texto, 1–3 headings, 4 tarefa, 5 marcadores, 6 numerada, 7 toggle, 8 código, 9 página/criar a partir da linha |
| Blocos | Esc | Selecionar bloco atual ou limpar seleção se já selecionado, depois de fechar camadas superiores |
| Blocos | Mod+A | Primeira vez no editor seleciona o bloco atual inteiro, preservando seleção e atalhos nativos dentro de campo de texto comum |
| Blocos | Espaço com imagem selecionada | Abrir ou sair do fullscreen de imagem |
| Blocos | Setas · Shift+↑/↓ | Mudar bloco selecionado. Estender intervalo |
| Blocos | macOS ⌘+Shift+clique · Windows/Linux Alt+Shift+clique | Alternar seleção do bloco inteiro |
| Blocos | Shift+clique | Estender seleção até o bloco acionado |
| Blocos | Backspace/Delete · Mod+D · Enter | Remover seleção. Duplicar. Editar texto do bloco ou abrir subpágina selecionada |
| Blocos e linhas | Mod+/ | Ações em bloco ou edição de seleção múltipla de linhas/cartões |
| Blocos | Mod+Shift+setas · Mod+Opt+T | Mover bloco selecionado. Alternar toggles em conjunto |
| Blocos | Mod+Enter | Ativar o bloco atual para abrir página ou mídia, marcar tarefa ou alternar toggle |
| Blocos | Opt+arraste | Duplicar durante o arraste, com alternativa por menu |
| Tabela | Mod+R / Mod+D | Preencher direita/baixo com múltiplas células graváveis selecionadas e foco no grid sem edição ativa. Fora desse estado, Mod+R permanece com o recarregamento do host e Mod+D segue o contexto. Compor IME tem precedência |
| Markdown | Pares `**`, `*`, crases ou `~` | Negrito, itálico, código inline ou tachado |
| Markdown | Inicial `* `, `- `, `+ ` · `1. `, `a. `, `i. ` | Lista com marcadores. Lista numerada |
| Markdown | Inicial `[] `, `# `, `## `, `### `, `> `, `" ` · `---` | Checkbox, H1–H3, toggle, citação e divisor, respectivamente. Para citação, digitar aspas duplas seguidas de espaço |
| Menções | `@nome`, `@página`, `@data`, `@remind` · Esc | Menu de pessoa/página/data/lembrete e cancelamento preservando texto |
| Referências | `[[` ou `+` + nome | Vincular página ou criar filha/em outro local. Prioridade de link em `[[` e de criação em `+` |
| Menu de inserção | `/` · ↑/↓ · Enter · Esc | Abrir/filtrar escolha, percorrer, aplicar e manter barra literal em cancelamento |
| Barra básica | `/text` `/plain`, `/page`, `/bullet`, `/num`, `/todo`, `/toggle`, `/div`, `/quote` | Texto, página, marcador, numerada, checklist, recolhível, divisor, citação |
| Barra de títulos e links | `/h1` `/#`, `/h2` `/##`, `/h3` `/###`, `/link` | Heading por nível, vínculo com página |
| Barra inline | `/mention`, `/date` `/reminder`, `/equation`, `/emoji` | Menção, data/lembrete, equação inline e seletor de emoji |
| Barra de mídia | `/image`, `/pdf`, `/book`, `/video`, `/audio`, `/code`, `/file`, `/embed` | Inserir imagem, PDF, bookmark, vídeo, áudio, código, arquivo ou embed |
| Barra avançada | `/tabs`, `/meet`, `/duplicate`, `/moveto`, `/delete`, `/toc`, `/button` `/template`, `/bread`, `/math` `/latex` | Abas de conteúdo, nota de reunião, duplicar, mover, remover, sumário, botão, breadcrumb e matemática em bloco |
| Conversão e estilo | `/turn`, `/color`, `/default`, nome de cor e opção de fundo | Trocar tipo, aplicar/remover cor ou destaque |
| Descoberta Doers | Aliases em português e inglês no menu | Busca por nome e sinônimo. Mostrar combinação física da plataforma e testar teclado PT‑BR, incl. acentos |

## Tela estreita e acessibilidade

1. **Abaixo de 900 px** — recolher a lateral em painel acionável. Limiar próprio da Doers. Árvore, busca e inbox continuam alcançáveis. Mostrar breadcrumb truncado com caminho completo no foco ou menu. **Abaixo de 600 px** — margens de 16 px, título 30/36, peek e modais em painel de largura disponível. Colunas de documento empilham na ordem semântica, tabelas, quadros e linhas do tempo ficam em scroll delimitado. [D12](EVIDENCIAS.md#documentação-pública)
2. **Toque** — controles de 44×44 px quando viável e mínimo de 24×24 px ou espaçamento equivalente. Teclado virtual usa a viewport visual, safe areas, `dvh` com fallback e scroll do elemento focado. Ação de bloco tem caminho visível por toque, sem pressionamento longo obrigatório.
3. **Foco** — skip links para árvore e conteúdo. Árvore com padrão de teclado coerente, listbox ou combobox em pesquisa, navegação de grid só quando implementada por completo. Restaurar foco em gatilho válido ao fechar. Substituir gatilho removido pelo ancestral mais próximo. Modais isolam conteúdo de fundo. Peek lateral que deixa a base ativa mantém landmarks distintos.
4. **Anúncios e contraste** — nome acessível para controles com ícone, `aria-live="polite"` para contagens/persistência, aviso imediato em falha relevante, cor e texto/ícone para status. Tabelas mantêm cabeçalho, labels e ordem semântica. Imagem requer texto alternativo ou marcação decorativa.
5. **Homologação** — comparar 1440×900, 1024×768, 768×900 e 390×844. Cobrir teclado somente, leitor de tela, voz, zoom de 200%, reflow a 320 CSS px, movimento reduzido e forced colors. Testar iOS e Android com teclado ativo e retorno do sistema. As dimensões da referência autenticada ainda precisam de validação em uma fixture autorizada e pública.

[WCAG 2.2](https://www.w3.org/TR/WCAG22/) fundamenta os critérios de contraste, alvo mínimo, reflow e foco.

## Fixtures de homologação visual

| Fixture Doers | Passos e prova esperada |
| --- | --- |
| Árvore e documento | Use organização fictícia com área compartilhada, seção privada, pai com duas filhas, favorita, base, título com ícone, título de bloco e checklist. Capture 1440×900 e 390×844. Na onda 01, criar filha pelo + da árvore, repetir pela operação de agente, editar título/corpo, inserir pelo / e pelo gutter, recarregar, sair pela base e voltar à filha pela árvore. Verifique breadcrumb, coluna, menu ancorado, foco e scroll estáveis. Teste separadamente viewer com edição indisponível e recurso revogado sem título |
| Base e abertura | Base com duas views, pelo menos 12 linhas, colunas de título, status, data, Pessoa e checkbox, dois grupos e dois itens com título longo. Na onda 01 abra um registro da tabela em peek e feche voltando à mesma linha e scroll. Nas ondas de views troque modo e recarregue. Teste lateral com teclado, centro com foco contido, linha revogada entre abertura e fechamento, e fallback ao excluir a aba ativa |
| Inbox e sugestões | Vários avisos com leitura mista, thread com sugestão de inserção e remoção, aviso revogado e rascunho no composer. Capture rail a 1440×900 e drawer a 390×844, confirme foco no aviso para retorno, ajuste de largura, indicação de estado e ausência de deslocamento em movimento reduzido. Na primeira Inbox funcional, execute documento → base → Inbox → documento. Compare seleção restaurada, ordem e scroll da mesma lateral em todo o ciclo |
| Limiares e estados | Além das duas capturas iniciais, medir 1024×768 e 768×900. Verificar transições em 599/600 e 899/900 CSS px, grade de atalhos em 768/769 e reflow em 320 px. Em cada tela essencial simular carregamento lento, vazio e erro/retry. A geometria do skeleton acompanha a região, ações seguem focáveis e status são anunciados. Calendário e timeline carregando sob movimento reduzido têm zero animações nos skeletons e descendentes, inclusive pseudoelementos, e nenhuma transição em andamento no trace. Em movimento normal, os skeletons permanecem contidos. Use tolerância de ±2 CSS px na geometria fixa e ±4 px em cálculos proporcionais, sem contar ajuste por ampliação de texto |
| Teclado e toque | Testar no grid apto com duas células e em editor/IME fora do grid. Mod+R preenche à direita somente no primeiro contexto e Mod+D preenche abaixo. No segundo, o evento Mod+R permanece com o host. Testar Mod+A como bloco, Mod+barra invertida, link na seleção, busca global e uma ação touch no gutter. Validar iOS e Android com viewport visual e rota de retorno |
| Busca por foco e host | Em macOS e Windows, acionar Mod+K no shell, caret sem seleção, texto selecionado, grade em navegação, célula em edição, peek e IME. Afirmar uma única ação conforme tabela e nenhum diálogo global com composição ativa. Em host compatível, remapear, testar combinação antiga e nova e abrir Busca pelo menu |
| Abas, wiki, apresentação e reunião | Duas abas com âncoras cruzadas e reordenação. Três seções separadas por divisor, abertura na segunda e Escape com foco de volta. Wiki alterna Início/Todas/Minhas e vence selo com relógio fake. Nota usa variantes ACL e gravador fake |
| Preferências, acesso e formulário | No menu Mais, configure seções diferentes em dois atores e recarregue. Em original web configure ACL autorizada, confirme projeção em linked view e no mobile e rejeição de caso inelegível. Alterne modo de abas, sort local e publicado. Valide contraste do formulário, foco em erro e confirmação pós-commit |

### Orçamento de desempenho

- **Ambiente.** Chromium estável via Playwright com viewport 1440×900, CDP CPU 4×, round trip simulado de 80 ms e 10 Mbps de download, backend Office com fixture SQLite local, sem integrações externas. Registrar SO, versões, commit, seed e trace. Abrir a frio em novo contexto com cache HTTP/CDP vazio. Aquecer com uma visita completa, depois medir reabertura preservando sessão/cache. Reiniciar fixture onde o ensaio escreve. Usar p95 por nearest-rank.
- **Critério inicial P0 de tabela e autosave.** Página com 60 blocos, 10 listas, 10 títulos, 5 menções, 2 tabelas simples e parágrafos até completar 60. Grid de 50 registros e 6 colunas tipadas. Para cada fixture, 20 aberturas frias e 20 quentes, mais 100 teclas discretas no editor após abertura. Abertura começa na ação de rota, termina quando conteúdo visível e interagível tem seu primeiro frame completo. Medir tecla a partir de input até o segundo requestAnimationFrame após mudança correspondente no DOM. Limites p95: tecla ≤100 ms, abertura fria ≤1,8 s e quente ≤800 ms. Na perda de resposta, rascunho se mantém e o retry gera um commit.
- **Fixture grande P0/P2.** Página de 300 blocos com a mesma proporção, e base de 1.000 linhas com 12 propriedades (título, status, pessoa, data, checkbox, número, texto, select, multi-select, URL, autoria e última edição), quatro grupos e 50 linhas por página. Mesmas amostras. Limites p95: tecla ≤120 ms, abertura fria ≤2,5 s e quente ≤1,2 s, filtro/ordenação até resultado interagível ≤700 ms. Conforme percorre todos os cursores, renderizar no máximo 120 linhas simultâneas, observar 1.000 IDs únicos, foco por ID/célula e desvio ≤2 px da primeira linha visível após uma atualização em outra região. Depois de atualização, validar valor novo, sem truncamento, perda de seleção ou duplicação.

As capturas e provas desta tabela são critérios para as rodadas de implementação. Os limites observados da pesquisa da referência constam no [ledger](EVIDENCIAS.md).
