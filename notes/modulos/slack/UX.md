# UX de Comunicação

A entrada **Comunicação** abre um módulo Doers com navegação persistente, lista densa de destinos, conversa central e thread lateral. Use o CSS e as ilustrações públicas do Slack para medir densidade e entender fluxos. O desenho final usa fundo neutro, navegação horizontal textual, superfícies e acentos do tema Doers, fonte de sistema e iconografia existente. Diferencie visualmente essa composição da referência. Consulte [PARIDADE](PARIDADE.md) para os critérios e [EVIDÊNCIAS](EVIDENCIAS.md) para R01–R03, C01–C03 e H01–H26.

## Mapa e navegação

As rotas abaixo são o contrato sugerido para o módulo Doers. Sirva links profundos pelo roteador existente. Os fragmentos exemplificam a semântica e devem ser adaptados ao roteador real sem perder seus parâmetros.

| Rota Doers | Tela e ações primárias | Referência |
| --- | --- | --- |
| `#communication`, `#communication/home` | Início com seções, conversa recente autorizada e atalhos para Threads, Não lidas, Rascunhos e Diretório | H01, H02, H04 |
| `#communication/channel/{id}` | Cabeçalho e abas de Mensagens, Fixadas e Links. Detalhe de tópico, membros e configurações | H03, H04, H05 |
| `#communication/dms`, `#communication/dm/{id}` | Lista pesquisável de diretas, com filtro de grupos, estados de leitura e nova mensagem. O destino abre na área de conversa | H06 |
| `#communication/{channel\|dm}/{id}?thread={root}&message={id}` | Abre a raiz no painel de thread e revela a resposta ancorada. Só `message` ancora uma mensagem da linha do tempo | H07, A01 |
| `#communication/threads`, `#communication/unread` | Acompanhadas com não lidas no topo, ou agrupamento de mensagens não lidas por destino | H07, H15 |
| `#communication/activity` | P0: feed, badge, abrir contexto e voltar. P1: filtros, resposta contextual e triagem em lote | H10 |
| `#communication/search?q=…` | Guias de resultados e filtros facetados. Abrir resultado preserva consulta, posição e filtros no histórico | H08 |
| `#communication/directory/{channels\|people\|external}` | Diretórios com Canais, Pessoas e Externos. Entrar quando autorizado, perfil humano ou Hermes, CTA para iniciar DM; Externos depende do provedor verificado e nunca mistura tenants nativos | H01, H06 |
| `#communication/drafts/{drafts\|scheduled\|sent}` | Rascunhos e agendadas com ações próprias | H04, H09 |
| `#communication/todos`, `#communication/home/saved` | A fazer é destino primário. Salvos fica em Início. `#communication/later` é alias legado para A fazer, sem fundir suas seleções | H09 |
| `#communication/files`, `#communication/tools` | Arquivos contém Arquivos, Canvas e Listas. Ferramentas contém Apps, Workflows e Modelos de canal, conforme capacidade | H13, H14 |
| `#communication/assistant` | Entrada primária Hermes, abre seletor de perfil e a DM autorizada. Desktop na barra textual e mobile entre destinos, com overflow acessível quando necessário | Decisão Doers |
| `#communication/settings/{notifications\|profile\|navigation}` | Preferências pessoais, atalhos e configurações que o papel autoriza | H01, H10, H11 |

A navegação corrente pertence à organização ativa, assim como o último destino, os rascunhos por ator e a cache. A troca de organização cancela leituras antigas e substitui as projeções antes de renderizar o novo contexto. Em links que não resolvem, mostrar “Conversa indisponível” e oferecer voltar para Início. A abertura de thread adiciona um estado de histórico no mobile. No desktop, fechar o painel devolve foco ao acionador e conserva a posição da conversa. Back/Forward reabrem um destino com a mesma âncora quando ela segue visível. Atividade, Diretas e Resultados mantêm seu próprio scroll e filtro.

**Gate e falha de transporte.** O hash é resolvido no navegador: retirar `DOERS_CONVERSATIONS_PILOT_ORGS` mostra “Comunicação indisponível”, remove projeções e operações pendentes e oferece voltar ao app. O shell HTTP não recebe o fragmento. Verifique o 404 no `GET /api/communication/context`; com gate vigente e socket ausente, esse endpoint devolve 503 e a UI oferece Tentar novamente, preservando rascunhos do ator. Ao receber nova geração de autorização, descarte respostas atrasadas; reentrada exige snapshot novo antes de mostrar histórico. Revogação de acesso remove também a cópia do rascunho ligada ao contexto revogado; preservação em 503 não concede acesso novo.

**Navegação complementar P1.** “Ativos” mostra conversas com atividade nos últimos 30 dias, mantendo favoritos visíveis por decisão Doers; ocultar não sai do canal. Compartilhar seção gera uma proposta de cópia pessoal com nome, ordem e referências autorizadas; prévia exclui destinos privados sem ACL e não convida automaticamente. Diretórios → Externos mostra organizações e pessoas externas apenas no provedor verificado; para nativo, estado “Conexões externas indisponíveis” explica o recorte. Arquivos → Canvas/Listas e Ferramentas → Modelos de canal mantêm rótulos estáveis e apresentam indisponibilidade por capacidade, em vez de listas vazias enganosas. Hermes é o equivalente Doers da entrada de assistente: escolher perfil antes de abrir DM evita homônimos e não inicia execução sem envio. [Lateral](https://slack.com/help/articles/212596808-Adjust-your-sidebar-preferences)

**Visão dividida e janelas P2.** “Abrir em visão dividida” no menu de canal/DM e de Canvas/Lista abre a superfície na região secundária rotulada. Fechar devolve foco ao acionador, preserva rascunhos, seleção e scroll dos dois lados. Abaixo das mínimas da grade, usa painel sobreposto ou pilha mobile com Voltar. Teste conversa + conversa, conversa + Canvas e conversa + Lista. A referência desktop abre canal, DM, thread, Atividade e A fazer em janela própria; na Doers web a ação se chama “Abrir em nova aba”, mantém URL/âncora e usa o comportamento do navegador. Uma eventual integração desktop só exibe “Nova janela” quando o host oferecer essa capacidade. Atividade/A fazer oferecem a ação na prévia e no menu, acessíveis sem hover. [Visão dividida](https://slack.com/help/articles/47144721728275-Use-split-view-in-Slack), [janelas desktop](https://slack.com/help/articles/4403608802963-Open-separate-windows-in-Slack)

**Modo Foco P1.** Ofereça 30 minutos, 1 hora, 2 horas ou até encerrar manualmente, além de Encerrar agora. Preserve o status pessoal e sua expiração; mostre “Em foco até…” como indicador separado. Badge vira ponto discreto, com contagem no nome acessível e detalhes por foco/toque. Pause banners e sons, mantendo feed e não lidas; a exceção “Permitir VIP” é explícita e respeita a política de notificação. Ao expirar, restaure a apresentação normal sem repetir avisos antigos. Teste status existente, mudança de status durante Foco, expiração offline e VIP com exceção ligada/desligada. A referência preserva status já definido e oferece status de foco quando não há um. Na Doers, o indicador separado e a conservação da paleta neutra são decisões próprias. [Modo Foco](https://slack.com/help/articles/51416500176147-Use-focus-mode-in-Slack)

**Fluxos principais.** Em canal público descoberto, abra a prévia legível quando a política conceder e troque o composer por “Entrar”. Em canal privado, só revele o recurso a quem tem vínculo. A criação usa nome, escolha de visibilidade, confirmação e etapa opcional de membros. Ao renomear, conserve ID e seleção. Em grupos, a inclusão de participantes exibe exatamente qual parte do histórico será compartilhada e abre uma nova conversa. O destino original continua acessível aos membros originais. A thread pode inscrever o ator conforme autoria, participação, menção ou DM 1:1. A publicação também na conversa mostra uma referência da resposta. [Canais](https://slack.com/help/articles/201402297-Create-a-channel), [participantes de DM](https://slack.com/intl/en-gb/help/articles/1500002969782-Add-people-to-a-direct-message), [threads](https://slack.com/help/articles/115000769927-Use-threads-to-organize-discussions-)

## Medidas e tokens

Valores em px CSS. As posições `1:coluna` são as do parser CSS no arquivo C01. Os valores Doers são metas iniciais de implementação e teste em fixtures. A largura de colunas do Slack depende de contexto, flag e preferência, conforme H01. C03 confirma a posição relativa de cabeçalho, abas, reações e controles de composição nas ilustrações públicas.

| Elemento | Observação estática Slack C01 | Especificação Doers |
| --- | --- | --- |
| Ritmo | Reações a `1:1491985` usam 4 e 8. Cabeçalho a `1:1039319` usa 16/20 | Base 4, espaçamentos 4, 8, 12, 16, 20 e 24 |
| Busca superior | `.p-top_nav__search` a `1:4178177` mede 26 de altura, raio 6 e máximo 732. Variante IA4 a `1:3833017` usa 28. A barra IA4 declara 40 em `.p-ia4_top_nav`. A regra da barra começa em `1:3829672`. Em `1:4181134`, até 1440, campo e contêiner perdem o máximo via `max-width:none` | Busca de 32 na barra de 48, cresce de 240 a 680. Exponha atalho no nome acessível |
| Destinos e placeholder | `.p-ia4_client_container_placeholder--tab_rail` em `1:1258` declara largura 70, `left:60px`, `top:40px`; `.p-ia4_client_container_placeholder--sidebar` em `1:865` declara largura 260, `left:70px`, `top:40px`. São placeholders distintos, sem provar a grade renderizada | Barra horizontal textual Doers de 48, com regiões separadas para destinos e busca. Não reproduzir rail vertical nem somar offsets dos placeholders |
| Lista lateral | `.p-channel_sidebar__section_heading` e linhas a `1:3402260` têm 26, padding lateral 16/10. Cabeçalho de seção a `1:3403855` tem 28. Variante de seleção a `1:3426153` usa raio 6 | Coluna padrão 264, mínimo 208, máximo 360. Linha densa 28, seção 32, padding 12, raio 6. Indicador Doers e peso semibold para não lida |
| Cabeçalho | `.p-view_header` a `1:1039319` usa 49 de altura, padding 20/16 e linha sombreada de 1 | 48 para título e ações. Abas em faixa separada de 36 quando o destino as oferece |
| Painel secundário | `.p-workspace__secondary_view` a `1:4190644` declara cabeçalho de 44. A regra flutuante de `1:4183070` pertence à lateral do workspace | Thread padrão 380, entre 320 e 520, cabeçalho 44. Conversa mantém mínimo de 360 com thread lado a lado |
| Atividade | `.p-activity_ia4_page__item.p-activity_ia4_page__item--card__dense` em `1:1698548` declara `height:46px`, margem `0 12px` e padding `10px 10px 12px 12px`. Variante card dense, não medida universal | Mínimo 56 compacta e 72 detalhada; altura cresce com texto/zoom. Filtros P1 em faixa própria de 40 |
| Separador de thread | `.p-thread_separator_row_generic .p-threads_flexpane__separator_line` em `1:2090421` declara `transition:box-shadow .16s cubic-bezier(.36,.19,.29,1)`, margem `1px 0 0` e borda semântica. É sombra de linha, não abertura do painel | Divisor de 1 e cabeçalho de 44; deslocamento de abertura de 160 ms é escolha Doers independente. Foco do divisor usa token Doers |
| Mensagem | `.c-message_kit__message` a `1:1430603` usa 15/1,46668. Gutter a `1:1156926` separa por 8. Autor a `1:1156677` usa peso 900 configurável | Sistema 15/22 e 650–700 para autor. Avatar 32, margem horizontal 20, separação de 8, hora 12/16, densidade compacta opcional. Código em `ui-monospace` |
| Composer | `.c-texty_input` a `1:325391` declara borda de 1, raio 4 e padding inicial 8. Variante com controles extras a `1:325535` reserva 48 | Moldura raio 12, margem 16, caixa inicial 72 com ações, limite `min(180px, 35dvh)` para o campo rolável. Botões na borda inferior |
| Reação | `.c-reaction` a `1:1491985` mede 24, usa texto 12, padding horizontal 8, gap 4 e raio de pílula | Altura visual 24 desktop, área acionável de toque 44 quando isolada. Estado próprio com ícone, contorno e `aria-pressed` |
| Menu e picker | `.c-menu` a `1:95332` raio 6, largura 300 e sombra de contorno mais queda 4/12. Picker a `1:492016` usa 361 | Menu 264, picker até 344, raio 10, elevação do tema Doers com contorno discreto. Posicionamento corrige colisão com bordas |
| Diálogo | `.c-sk-modal` a `1:91940` raio 8, sombra 18/48, fundo claro em fallback branco. Overlay a `1:205985` tem `#0009` | Caixa 440 padrão, 600 quando há seleção longa. Raio 16, sombra do tema e backdrop com contraste. Título e botão de fechar fixos |
| Cores | Mensagem e menus usam variáveis semânticas. Na lateral `--dt_color-theme-base-hgl-1` e `--dt_color-theme-content-hgl-1` em estado selecionado a `1:3412112`. Fallback `29,28,29` aparece no contorno de baixa opacidade | Use o mapeamento resolvido abaixo para claro e escuro. Estado selecionado tem marcador além da cor |
| Fonte | Regra de sidebar pode usar a família de ícones `Slack v2` a `1:3405697`. O CSS C02 também identifica Lato empacotada. Peso de autor aponta para token configurável | `system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`. Reutilize ícones Doers ou desenhe formas próprias. Registre licença no código se adotar biblioteca aberta |
| Movimento | Overlay C01 a `1:205985` usa opacidade 80 ms. Lateral flutuante do workspace a `1:4183070` usa `transform .15s ease-in-out` e oculta por `visibility 0s .15s`. Seleção agrupada a `1:3427363` usa 300 ms e curva cúbica | Pressão e estado pendente no mesmo quadro. Opacidade 80–120 ms em popover. Na Doers, thread aparece em 160 ms ease-out por translação de 12 px e opacidade. Fechar ou reabrir reinicia a partir do estado visual atual, sem bloquear input. Troca de tema sem flash |
| Breakpoints | Em `1:92248`, `@media only screen and (width<=640px)` reduz para 28 a altura dos botões do rodapé speedbump do modal. Em `1:4181134`, `@media screen and (width<=1440px)` muda a busca superior | Mede a largura interna do módulo. A partir de 1200, permite três colunas quando as mínimas cabem. De 768 a 1199, mantém lateral e conversa e sobrepõe thread. Abaixo de 768, empilha. Reduza para a variante mais estreita quando zoom ou painel do app consumir área |

## Composição por tela

Use `container-type:inline-size` na raiz. Largura útil inclui as colunas e separadores de 1 px. Redimensionar em três painéis limita o máximo de uma coluna à soma que ainda reserva 360 px à conversa e o mínimo das demais. O painel sobreposto ocupa `min(520px, 100%)` e devolve foco, âncora e scroll ao fechar. A 320/390 deve caber um único painel, a 768/1024 dois com thread sobreposta e a 1440 os três se o espaço do app permitir. Teste também com a barra global da Doers aberta, zoom de 200% e reflow de 400%.

| Uso | Tema claro Doers | Tema escuro Doers |
| --- | --- | --- |
| Conversa e lateral | `var(--surface, #fff)` e `var(--paper, #f7f7f7)` | `#191919` e `#202020`, papel de `--wk-bg` e `--wk-surface` |
| Texto e secundário | `var(--ink, #2f2f2d)` e `var(--muted, #6b6a67)` | `#f2f2f2` e `#a7a6a4`, papel de `--wk-text` e `--wk-muted` |
| Divisor e hover | `var(--line, #e7e7e5)` e `var(--green-bg, #f1f1ef)` | `#2f2f2f` e `#282828`, papel de `--wk-line` e `--wk-hover` |
| Foco e seleção | Outline 2 px offset 3, `var(--green, #62615e)`. Seleção usa hover, barra 2 px na cor de foco e contorno no ícone do destino | Outline `#3996ee` da regra `--wk-focus`. Seleção usa hover, mesma barra e contorno do ícone |
| Aviso e perigo | `#674a22` do estado de espera de Trabalho sobre `var(--amber-bg, #faf2e4)`. Perigo `#782d29` sobre `#ffe2dd` | Aviso `#f9e6ba` sobre `#5a461f`. Perigo `#ffe8e6` sobre `#663a37` |
| Elevação | `var(--shadow, 0 20px 70px #2f2f2d21)` no diálogo e uma borda para menu | `0 20px 70px #0009` e borda `#5d5d5d` para menu e diálogo |

Os valores do tema claro vêm de `dist/styles.css:4,13`, os escuros, avisos de estado e perigo de `dist/work-ui.css:160–172,255–266`. Defina aliases de Comunicação no próprio módulo, pois o escopo `--wk-*` só abre em Trabalho. Use o texto de espera de Trabalho para aviso claro. A cor global `--amber` sobre `--amber-bg` teve 4,47:1 no cálculo, abaixo de 4,5:1. Sombra escura e barra de seleção são decisões Doers. A não lida usa peso 700, ponto e rótulo acessível, e a lida volta ao peso 400 sem alterar altura. Badge de menções e indicador de foco são independentes. Foco fica visível mesmo em item selecionado, considerado lido ou com menu aberto. Use `forced-colors` com `Highlight` e `CanvasText`. [D13](EVIDENCIAS.md#d13)

| Tela | Composição Doers e interação |
| --- | --- |
| Início e canais | Barra horizontal de 48 com regiões distintas de workspace/destinos e busca. Início, Diretas, Atividade, A fazer e Hermes são destinos; Salvos pertence a Início. Abaixo, lateral de 264 e superfície de conversa. Cada seção tem título, contador próprio se houver e menu. Ordem pessoal reconfigurável por teclado ou arraste. Scroll independente com título fixo |
| Canal e DM | Cabeçalho único com título, subtítulo opcional, membros e menu. Linha do tempo central com avatares, separadores de dias de 28 e aviso de não lidas. Agrupe mensagens adjacentes do mesmo autor com intervalo de até 5 min (limiar Doers, não medição Slack), mesmo dia local e sem mudança de raiz, evento de sistema ou divisor de leitura. Use primeira informação completa por grupo e hora disponível por item. Controles se sobrepõem à borda da mensagem somente sem cobrir o corpo |
| Thread | Coluna com raiz, contador, respostas e composer isolado. Foco inicial no título ou na resposta ancorada. Checkbox textual para publicar também na conversa. O participante tem um botão explícito de seguir/desseguir. Em mobile, cabeçalho inclui voltar para a raiz |
| Diretas | Lista de 304–360 quando ampla, linhas de 56–64 com avatar/nomes, trecho e não lidas. Filtro sobre a lista, nova mensagem à direita. Compose abre mini fluxo com autocomplete para destinatários e editor após seleção |
| Atividade, não lidas e threads | Coluna de lista de 336–400 e painel de contexto. Linhas de Atividade com 56–72; faixa de filtros de 40 somente em P1. Rótulo do evento, conversa e trecho. P0 abre contexto; P1 oferece resposta contextual e Limpar, que dispensa e marca lida a entrada, com feedback e desfazer. Não lidas agrupadas preservam destinos visíveis quando uma fila termina |
| Localizador | Diálogo fora da rolagem, largura até 620, entrada 44 e lista com itens de 36–44. Ao abrir vazio, recentes e destinos autorizados. Setas movem destaque, Enter abre destino ou resultados, Tab alcança ações secundárias da opção quando oferecidas (como nova aba), Escape fecha, sem descartar o rascunho previamente aberto |
| Busca | Área com tipos em cabeçalho de 40, chips de filtro, paginação estável e histórico. Cada resultado mostra origem, trecho, autor, data e foco ao abrir. `in:`, `from:` e datas têm sugestões. A consulta continua legível na URL quando apropriado e nunca aparece em telemetria de forma bruta |
| Diretório e configurações | Busca no topo e lista/tabulação de 40, linhas 44–56. Campo de edição com título, descrição e feedback inline. Criar canal usa etapa de visibilidade explícita. Detalhes se dividem em Sobre, Membros e Configurações |
| A fazer, Salvos, rascunhos e arquivos | Lista de 52–64 com estado, trecho/título e origem. A fazer e Salvos têm destinos próprios; estados de A fazer usam filtros. Prévia lateral 360–480 ou diálogo para mídia, sempre com fechar e voltar. Editar agendamento mantém fuso e texto visíveis |
| Huddle, Canvas, Listas e Tools | Abrir Huddle exibe pré-entrada antes de liberar mídia. Controlador compacto de 48 com rótulos acessíveis fica presente enquanto a sessão existe. Canvas e Lista usam componentes do Espaço de trabalho, com cabeçalho de 48 e painéis próprios. Tools usa lista de 56 e detalhe com escopos, conexão e execução |

**Timeline e composer.** Linha de grupo com avatar de 32, margem 20 e padding vertical de 4 por mensagem, inclusive em agrupadas. Hora 12/16 aparece também em foco/toque. Densidade compacta usa texto 14/20 e avatar 28 com o mesmo separador de leitura. Menção pessoal exibe texto destacado e nome acessível. Composer de conversa e de thread preservam documento, anexos pendentes e posição de seleção por contexto. Crescem de uma linha até o teto de rolagem. Mostrar estados separado para vazio, enviável, pendente e falha. Desabilite envio para texto vazio sem anexo pronto, mantenha o texto editável e confirme envio de mídia sem texto quando upload está pronto. Durante autocomplete, Enter seleciona a opção e Esc fecha a lista. Em leitura, substitua a entrada por estado de acesso. Em falha de upload, ofereça ação Repetir no próprio anexo.

**Abas e pastas P1.** Canal e DM usam faixa de 36 px com Mensagens fixa. Fixadas surge na primeira fixação; Arquivos agrega os anexos compartilhados a partir do primeiro arquivo autorizado; Workflows surge quando o primeiro workflow é associado à conversa. Canvas/Lista e pastas são adicionados explicitamente. Política Doers: novas abas automáticas entram após Mensagens, na ordem Fixadas → Arquivos → Workflows, sem deslocar a seleção; abas pessoais ocultas não reaparecem em um novo evento e o último item removido deixa a aba vazia até ocultação. Menu oferece Mover, Ocultar para mim e Remover referência conforme capacidade. Reordenar conserva foco no mesmo ID; Esc fecha prévia e retorna à aba. Ao ocultar a selecionada, Mensagens recebe foco; Mais → Editar abas permite restaurar. [Abas automáticas e gestão](https://slack.com/help/articles/32562841868307-Add-and-manage-tabs-in-channels-and-direct-messages)

Gerentes podem restringir adicionar/remover/reordenar abas. A pasta possui política própria: participantes com capacidade de escrita na conversa podem adicionar/remover referências, renomear e excluir a pasta mesmo sob restrição das abas; viewer continua somente leitura. Explique essa exceção nas configurações. Não confundir permissão da pasta com ACL do arquivo. “Manter acesso existente” ou “Compartilhar com participantes” exige prévia do efeito. Remover referência mantém arquivo, link original, Canvas ou Lista; excluir pasta remove a coleção, não os objetos. Aceite em canal e DM: primeiro arquivo/workflow cria uma aba sem duplicação; ocultar é pessoal; participante sem gerência edita pasta e recebe rejeição ao reordenar aba; viewer não edita; remoção não elimina o objeto. Para Slack externo, convites/aceites e desconexão permanecem no provedor Slack Connect.

**Criar tarefa.** O menu da mensagem oferece **Criar tarefa** para quem tem capacidade de escrever no destino. Abra título, descrição opcional em branco, projeto e provedor. Mostre uma referência à mensagem para o ator já autorizado. Após sucesso, mostre link da tarefa quando autorizado. Busy preserva a chave da intenção, e conflito pede revisar a versão da mensagem antes de reenviar. Erro de conexão mantém o rascunho do formulário. Em uma DM/menção ao Hermes, estado do disparo pode mostrar “Na fila”, “Aguardando aprovação” ou “Falhou” com ações permitidas, sem expor detalhes a um não participante. A resposta real aparece na conversa ou thread da origem. [Contrato do fluxo](MODELO.md#criar-tarefa-a-partir-de-mensagem)

**Triagem P0 — abrir e voltar.** Atividade abre feed compacto (mínimo 56) ou detalhado (72 com trecho maior). Em 13B, entram DMs, convites nativos, menções pessoais e replies das threads que o ator já segue por autoria/participação P0. Badge conta entradas autorizadas ainda não lidas, exclui dispensadas e deduplica menção + reply + canais de entrega do mesmo evento. Não depende das preferências P1. Setas mudam item, Enter abre canal/DM ou thread na âncora, Voltar restaura item, scroll e foco no feed; abrir feed não marca tudo lido. Em P0 não há filtros nem composer contextual. Mostre “Ainda não há atividade” para fonte disponível sem eventos; um filtro previsto mas não implementado fica indisponível com “Disponível em etapa posterior”, nunca com zero resultados. Foco visível pertence ao P0 (S-204), inclusive no retorno pelo teclado e mobile.

**Triagem P1 — selecionar e agir.** Acrescente filtros de não lidas, limpas, menções, DMs, convites, reações, lembretes, apps, VIP, canal/seção, threads seguidas e novas postagens, incluindo pessoa/agente/app por identidade estruturada. Categoria disponível vazia diz “Nenhum evento neste filtro”. Resposta contextual marca a entrada lida quando confirmada; Limpar dispensa e marca lida. Checkbox ou X alterna seleção; selecionar todos captura IDs/revisões visíveis elegíveis e mostra quantidade. Marcar lidas/Limpar selecionadas opera só esse conjunto pessoal, sem alcançar itens recebidos depois, outro ator ou outro workspace. Conflitos permanecem selecionados e explicados. Swipe à esquerda em Atividade mobile limpa a entrada; botão Limpar entrega a mesma ação. Configure em Preferências quais DMs/grupos, novas postagens e lembretes entram no feed. [Atividade](https://slack.com/help/articles/19693583638803-Get-your-work-done-from-the-Activity-view)

**Política por conversa P1.** Configure todas as mensagens, menções ou silêncio; “Seguir todas as threads” inclui atuais e futuras elegíveis com inscrição pessoal, sem conceder ACL. “Contar toda mensagem não lida” altera a contagem da conversa, separada do badge de eventos de Atividade. Mudo temporário mostra horário de término, expira no servidor e permite encerrar agora. A referência documenta 1 hora/até amanhã para canais; aplicar prazo em DM é extensão Doers declarada. Expiração não reenvia banners antigos. Teste canal e DM elegíveis, seguir tudo, sair/perder acesso, expiração entre sessões e ausência de eventos repetidos. [Notificações por conversa](https://slack.com/help/articles/360056534254-Manage-notifications-for-specific-channels-and-direct-messages), [silenciar](https://slack.com/help/articles/204411433-Mute-channels-and-direct-messages)

**Não lidas e leitura manual.** Desktop ordena por atualidade ou lateral, filtra seção e recolhe grupos. Atualizar mantém item/âncora enquanto elegível — escolha Doers distinta do fluxo público de reabrir a tela. A leitura automática avança o cursor sem apagar a marca manual de não lida; apenas Marcar lida, Esc elegível, ação explícita em lote ou Catch-up à direita limpa a marca no conjunto capturado. Desfazer leitura em lote usa token de **10 s, limiar Doers**, válido até `agora <= expira_em`, incluindo 10 s exatos. Não altera eventos posteriores ou revisões concorrentes. Mobile Catch-up mostra prévia e total por conversa, sem transportar para o swipe a ordenação/filtro de desktop. [Não lidas](https://slack.com/help/articles/226410907-View-all-your-unread-messages)

**Busca e estados pós-envio.** `in:#operações` escolhe conversa, `in:@Joana` uma DM elegível e `in:seção:plantão` a seção pessoal sugerida pelo seletor. Use seção por ID após escolha. Histórico só armazena consultas executadas e oferece Limpar. Desktop tem Mensagens, Arquivos, Pessoas e Canais. Mobile começa com Mensagens e Canais e ganha Arquivos/Pessoas conforme as mesmas capacidades. Adicione Canvas e Listas quando habilitados, Workflows no mobile se o provedor expuser esse tipo e `creator:` para Canvas. Exemplo `prazo in:#operações is:thread during:2026-12 from:@Joana` inclui reply de Joana de 1 a 31/12 no fuso, exclui raiz, outro autor e broadcast duplicado. Em São Paulo, 01/12 02:59Z exclui e 03:00Z inclui, e 01/01 03:00Z exclui. `during:2026` cobre todo ano civil. Mês nominal sem ano abrange aquele mês nos anos que o índice conserva. Datas inválidas destacam o trecho sem executar busca divergente. [H08 e H19](EVIDENCIAS.md#documentação-pública)

**A fazer e Salvos P1.** A variante adotada é a mudança de outubro de 2026: A fazer como destino primário, Salvos dentro de Início. A em mensagem focada adiciona a A fazer, sem alternar Salvos; a ação Salvar possui menu próprio. Criar de mensagem/arquivo preserva a referência, e item independente começa por título. Criar não impõe lembrete. Editar/remover lembrete conserva item e origem. Concluir a partir do lembrete na Atividade atualiza o mesmo item em A fazer. Conversão entre superfícies conserva ID, prazo e lembrete, mas não compartilha seleção: cada destino guarda IDs selecionados, filtro, scroll e foco por ator/workspace. Filtros de A fazer combinam prazo, aberto/concluído e existência de lembrete. Limpar selecionados captura IDs/revisões pessoais, mostra quantidade e nunca exclui mensagem/arquivo original nem inclui itens novos. Ao voltar, restaure apenas seleção ainda autorizada e existente; conversão retira item da seleção da origem. Aceite: criar de mensagem e arquivo, concluir na Atividade, alterar lembrete, alternar superfícies e limpar lote enquanto outro item chega. [To-dos atual](https://slack.com/help/articles/55757634348435-Later-is-now-To-dos), [atalho A em outubro](https://slack.com/help/articles/50668520513939-Accessibility-Changelog#october-2026)

**Rascunhos e agendamento.** Perda de ACL ou remoção da origem deixa a referência indisponível. Desfazer envio no desktop exige até 15 s do commit, mesma conversa ativa, editor vazio e permissão de excluir. A confirmação retira logicamente e reabre rascunho. Mobile oferece edição/exclusão no menu e multisseleção de rascunhos com confirmação de exclusão, mantendo conflitos visíveis. Ao agendar, mostre data, hora, fuso IANA e instante resolvido. Hora ambígua exige escolher um dos offsets; hora inexistente retorna 422 e preserva editor com pedido de horário válido, sem ajuste silencioso. Job atrasado até 24 h entrega uma vez se ainda autorizado; acima de 24 h mostra Expirado e ação Reagendar com confirmação explícita. Teste igualdade de 24 h e um instante depois. [Desfazer e rascunhos](https://slack.com/help/articles/202395258-Edit-or-delete-messages); política IANA/atraso é decisão [Doers](MODELO.md#estado-eventos-e-sincronização).

**IA e workflows P2.** Tradução pessoal oferece idioma, indicação de tradução e Voltar ao original sem editar a mensagem ou emitir evento aos demais. Resumos de canal, thread e arquivo mostram intervalo/arquivo revisado e fontes clicáveis autorizadas; respostas de IA em busca, conversa/assistente e prévia de arquivo citam suas fontes por superfície e declaram ausência de fonte em vez de inventar citação. Revogação remove trecho e destino do resultado. São capacidades P2 por provedor/plano verificado, indisponíveis com explicação antes de habilitadas; não fazem parte do aceite P0/P1. [Guia de IA](https://slack.com/help/articles/25076892548883-Guide-to-AI-features-in-Slack)

No construtor de workflow P2, apresente gatilhos por reação, entrada em canal e mudança de campo de Lista, com seleção de origem, condições e destino. O passo Invocar agente escolhe perfil e contexto autorizado de execução; prévia lista dados enviados e destino de saída. Cada gatilho usa operação estruturada, ACL revalidada, autorização do destino e chave idempotente por evento/versão/etapa; testar reentrega, origem/destino revogados e falha retomável sem duplicar efeitos. Não simular mutações via texto livre. Plano/provedor sem capacidade mostra estado indisponível antes de salvar. [Gatilhos](https://slack.com/help/articles/17542172840595-Build-a-workflow--Create-a-workflow-in-Slack/), [passos de IA](https://slack.com/help/articles/32843655109395-Use-AI-to-build-Slack-workflows)

**Huddle P2.** Pré-entrada mostra apenas controles autorizados. Um link privado sem acesso à conversa pode oferecer solicitação de entrada em sessão, sem título ou trechos privados. Convidado de sessão vê controles e participantes permitidos até sair. Abrir a thread ou notas exige acesso à conversa. Última saída encerra a sessão. [H19](EVIDENCIAS.md#documentação-pública)

## Estados, feedback e acessibilidade

| Estado | Apresentação e teste de aceite |
| --- | --- |
| Início carregando | Reserve o espaço da barra e das listas com esqueleto discreto. Anuncie “Carregando comunicação” uma vez. Atualizações incrementais conservam layout e foco |
| Canal ou busca vazios | Canal novo mostra seu propósito e ação possível. Busca sem resultado preserva a consulta e permite retirar filtros. Sem destinos mostra Diretório ou um caminho para solicitar acesso previsto |
| Enviando, falhou, confirmado | Item otimista marcado como pendente. Falha mantém texto e ações para editar ou tentar de novo. Confirmação troca a linha provisória pela resposta do servidor preservando posição e ID lógico da tentativa |
| Conflito de revisão | Mantenha a edição atual e informe que existe versão mais nova. Mostre conteúdo autorizado atual e permita descartar, comparar ou reaplicar conscientemente |
| Arquivado, leitura, revogado | Arquivado conserva leitura permitida e mostra estado ao pé do histórico. O perfil viewer vê a capacidade de leitura descrita no composer. Revogação limpa conteúdo, buscas, ativos e operações pendentes daquela projeção |
| Offline, reconectando, sessão expirada | Faixa de estado sem bloquear leitura já autorizada, avisar se está desatualizada. Reconciliar após rede voltar. Ao expirar sessão, limpar dados de leitura e preservar somente rascunho conforme política de sessão e ator |
| Novas mensagens | Seguir automaticamente com contexto focado quando faltar no máximo 96 px CSS para o fim (limiar Doers, não medição Slack). Compare a distância antes de anexar itens. Se o usuário lê acima, mostrar contador e ação “Ir às novas mensagens”. Paginar para trás ancora no ID e deslocamento previamente visíveis |

Use `nav`, `main`, regiões rotuladas, `aria-current` para destino e `aria-expanded` para seções. Use lista com roving tabindex para timeline e resultados. Se uma linha virtual focada for desmontada, mova o foco para o item lógico equivalente ou a lista. Popover modal contém foco, menus fecham com Escape, e o componente que abriu recebe o foco de volta. Use combobox com `aria-controls` e `aria-activedescendant` para menções e busca. O separador ajustável tem nome, `aria-valuenow` e setas. Tooltips complementam rótulos acessíveis. Mensagens novas são anunciadas com região `polite` no fim ativo, evitando ler cada delta de mídia ou texto. Faça a confirmação de mutações com texto ou estado perceptível sem depender de sons.

Faça a densidade acompanhar a ampliação de texto com rem e alturas mínimas flexíveis. Com `prefers-reduced-transparency` ou `prefers-contrast: more`, use superfícies opacas e contornos definidos. Com `prefers-reduced-motion` preserve opacidade/foco e desligue deslocamento de painel, animações de GIF e shimmer. Evite deslocar o conteúdo ao aparecer seleção, badge ou indicador de digitação. Arrastar usa captura de ponteiro, cancelamento e ação alternativa por menu/teclado. Valide contraste de texto normal de 4,5:1, estados essenciais de 3:1, foco sempre visível e navegação a 200% e 400% de zoom. Guie o leitor de tela por comandos claros e mensagens curtas. [Acessibilidade](https://slack.com/help/articles/4455747966739-Accessibility-in-Slack), [changelog de acessibilidade](https://slack.com/help/articles/50668520513939-Accessibility-Changelog)

**Mobile.** Barra inferior Doers com destinos primários e busca acessível, largura adaptada sem rolagem horizontal a 320 px. A navegação volta pela pilha Início → conversa → thread ou detalhe. Bottom sheets com alvos de 44, safe areas e teclado tratado pelo viewport dinâmico. Botão de envio permanece alcançável quando a área útil diminui. Toque longo tem alternativa explícita no menu. Em Catch-up, swipe à direita marca lido o conjunto não lido da conversa até a fronteira capturada. Deslizar à esquerda avança sem escrever. A ação Atualizar da Doers mantém seleção/âncora enquanto elegível; no Slack público o fluxo documentado reabre Catch-up para novas mensagens. Botões entregam a mesma operação. Teste larguras 320, 390, 768, 1024 e 1440, teclado aberto no navegador móvel real quando disponível, VoiceOver e TalkBack. A documentação pública do Slack sustenta a sequência iOS/Android. As medidas aqui pertencem à adaptação web Doers. [Mensagens e Catch-up](https://slack.com/help/articles/201457107-Send-and-read-messages-in-Slack)

## Teclado

As tabelas registram as ações da referência por ambiente. A tradução é própria. **D** identifica casos que a fonte marca como desktop. `—` indica combinação sem entrada naquela plataforma na tabela oficial. Aplicar atalhos web conforme prioridade do checklist, capacidades e escopo. Reserve teclas de janela e SO ao host. Se o navegador interceptar, o botão ou menu da mesma operação permanece disponível. A fonte principal inclui `⌘/Ctrl+K` na busca. O guia de teclado confirma uso como localizador, e `⌘/Ctrl+G` abre busca de termos. S-198 usa no navegador ⌘+F6 no macOS e Ctrl+F6 no Windows/Linux (Shift inverte). F6 simples e ⌘+Ctrl+seta são variantes de host desktop; não são o aceite web. Quando o SO/navegador captura a combinação, o link Pular para região e Tab oferecem a mesma navegação. [Tabela oficial](https://slack.com/help/articles/201374536-Slack-keyboard-shortcuts), [guia de teclado](https://slack.com/help/articles/115003340723-Navigate-Slack-with-your-keyboard)

### Ações gerais

| Ação | macOS | Windows/Linux |
| --- | --- | --- |
| Nova mensagem | ⌘ N ou ⌘ Shift K | Ctrl N ou Ctrl Shift K |
| Desfazer envio | ⌘ Z | Ctrl Z |
| Definir status | ⌘ Shift Y | Ctrl Shift Y |
| Preferências | ⌘ , (D) | Ctrl , (D) |
| Redimensionar lateral com o divisor focado | ← ou → | ← ou → |
| Ocultar painel direito | ⌘ . | Ctrl . |
| Criar canvas | ⌘ Shift N | Ctrl Shift N |
| Anexar arquivo | ⌘ O (D) | Ctrl O (D) |
| Ver downloads | ⌘ Shift J | Ctrl Shift J |
| Criar snippet | ⌘ Shift Enter | Ctrl Shift Enter |
| Abrir reações, variantes por teclado | ⌘ Shift + tecla regional | Ctrl Shift + tecla regional |
| Buscar | ⌘ K ou ⌘ G | Ctrl K ou Ctrl G |
| Buscar nesta conversa | ⌘ F | Ctrl F |
| Iniciar, entrar, sair ou encerrar huddle | ⌘ Shift H | Ctrl Shift H |
| Alternar mudo no huddle | ⌘ Shift Space | Ctrl Shift Space |
| Abrir ajuda | F1 | — |
| Alternar tela cheia | Ctrl ⌘ F | F11 |
| Fechar janela | ⌘ W | Ctrl W |
| Reabrir janela | ⌘ Shift W | Ctrl Shift W |
| Abrir Pessoas | ⌘ Shift E | Ctrl Shift E |
| Sair do app | ⌘ Q (D) | Ctrl Q (D) |

### Regiões, conversas e histórico

| Ação | macOS | Windows/Linux |
| --- | --- | --- |
| Pular ao destino | ⌘ K | Ctrl K ou Ctrl T (D) |
| Ir à mensagem não lida | ⌘ J (D) | Ctrl J (D) |
| Não lida anterior | Option Shift ↑ | Alt Shift ↑ |
| Próxima não lida | Option Shift ↓ | Alt Shift ↓ |
| Conversa anterior | Option ↑ | Alt ↑ |
| Próxima conversa | Option ↓ | Alt ↓ |
| Voltar | ⌘ [ | Alt ← |
| Avançar | ⌘ ] | Alt → |
| Abrir Início | Ctrl 1 | Ctrl Shift 1 |
| Abrir Diretas | ⌘ Shift K | Ctrl Shift 2 |
| Abrir Atividade | ⌘ Shift M (D) | Ctrl Shift M (D) |
| Abrir Mais | Ctrl 0 | Ctrl Shift 0 |
| Abrir Threads | ⌘ Shift T (D) | Ctrl Shift T (D) |
| Abrir Canais | ⌘ Shift L (D) | Ctrl Shift L (D) |
| Detalhes da conversa | ⌘ Shift I | Ctrl Shift I |
| Região seguinte (host desktop) | F6 ou ⌘ Ctrl → | F6 |
| Região anterior (host desktop) | Shift F6 ou ⌘ Ctrl ← | Shift F6 |
| Abrir ou recolher todas as seções | Option clique | Alt clique |

### Leitura

| Ação | macOS | Windows/Linux |
| --- | --- | --- |
| Marcar conversa atual como lida | Esc | Esc |
| Marcar tudo como lido | Shift Esc | Shift Esc |
| Marcar mensagem como não lida | Option clique | Alt clique |

### Tela Não lidas

| Ação | macOS | Windows/Linux |
| --- | --- | --- |
| Abrir Não lidas | ⌘ Shift A | Ctrl Shift A |
| Navegar nas mensagens | ↑ ou ↓ | ↑ ou ↓ |
| Marcar não lida | Option clique | Alt clique |
| Marcar grupo como lido | Esc | Esc |
| Expandir ou recolher grupo | ← ou → | ← ou → |

### Workspaces

| Ação | macOS | Windows/Linux |
| --- | --- | --- |
| Alternar seletor | ⌘ Shift S | Ctrl Shift S |
| Workspace anterior | Ctrl Shift Tab | Ctrl Shift Tab |
| Próximo workspace | Ctrl Tab | Ctrl Tab |
| Workspace pelo número exibido | ⌘ [número] | Ctrl [número] |

### Guias da navegação

| Ação | macOS | Windows/Linux |
| --- | --- | --- |
| Guia anterior | Ctrl Page Up | Ctrl Page Up |
| Próxima guia | Ctrl Page Down | Ctrl Page Down |
| Guia pelo número exibido | Ctrl [número] | Shift Ctrl [número] |

### Mensagem focada

| Ação | macOS | Windows/Linux |
| --- | --- | --- |
| Editar própria | E | E |
| Excluir própria | Delete | Delete |
| Abrir ou responder à thread | T ou → | T ou → |
| Encaminhar | F | F |
| Fixar ou desafixar | P | P |
| Adicionar a A fazer (variante outubro/2026) | A | A |
| Marcar acima como não lidas | U | U |
| Criar lembrete | M | M |
| Adicionar reação | R | R |
| Copiar texto da mensagem focada, com seleção normal prioritária na Doers | ⌘ C | Ctrl C |

### Formatação de mensagens

| Ação | macOS | Windows/Linux |
| --- | --- | --- |
| Selecionar até início da linha | Shift ↑ | Shift ↑ |
| Selecionar até fim da linha | Shift ↓ | Shift ↓ |
| Nova linha | Shift Enter | Shift Enter |
| Negrito | ⌘ B | Ctrl B |
| Itálico | ⌘ I | Ctrl I |
| Sublinhado | ⌘ U | — |
| Tachado | ⌘ Shift X | Ctrl Shift X |
| Inserir link | ⌘ Shift U | Ctrl Shift U |
| Citação | ⌘ Shift 9 | Ctrl Shift 9 |
| Código inline | ⌘ Shift C | Ctrl Shift C |
| Bloco de código | ⌘ Alt Shift C | Ctrl Alt Shift C |
| Lista com marcadores | ⌘ Shift 8 | Ctrl Shift 8 |
| Lista numerada | ⌘ Shift 7 | Ctrl Shift 7 |
| Aplicar Markdown | ⌘ Shift F | Ctrl Shift F |
| Desfazer formatação | ⌘ Z | Ctrl Z |
| Abrir reações, variantes por teclado | ⌘ Shift + tecla regional (ações gerais) | Ctrl Shift + tecla regional |
| Colar URL como link sobre texto selecionado | ⌘ V | Ctrl V |

### Formatação de Canvas

| Ação | macOS | Windows/Linux |
| --- | --- | --- |
| Parágrafo | ⌘ Option 0 | Ctrl Alt 0 |
| Título grande | ⌘ Option 1 | Ctrl Alt 1 |
| Título médio | ⌘ Option 2 | Ctrl Alt 2 |
| Título pequeno | ⌘ Option 3 | Ctrl Alt 3 |
| Checklist | ⌘ Shift 0 | Ctrl Shift 0 |
| Lista com marcadores | ⌘ Shift 8 | Ctrl Shift 8 |
| Lista numerada | ⌘ Shift 7 | Ctrl Shift 7 |
| Alternar estilos de títulos e listas | Ctrl + crase | Ctrl + crase |

### Navegação de Canvas

| Ação | macOS | Windows/Linux |
| --- | --- | --- |
| Abrir comentários | ⌘ Option T | Ctrl Alt T |
| Alternar leitura e edição | ⌘ Option R, Ctrl R no Safari se chegar ao app | Ctrl Alt R |
| Menu contextual | ⌘ Shift / | Shift F10 |
| Buscar no documento | ⌘ F | Ctrl F |
| Próxima ocorrência | ⌘ G | Ctrl G |
| Ocorrência anterior | ⌘ Shift G | Ctrl Shift G |
| Buscar e substituir | ⌘ Shift H | Ctrl Shift H |
| Copiar link da seção | Ctrl Option Q | Ctrl Alt Q |
| Desfazer | ⌘ Z | Ctrl Z |
| Refazer | ⌘ Shift Z | Ctrl Shift Z |
| Subir item de lista | ⌘ Option ↑ | Ctrl Alt ↑ |
| Descer item de lista | ⌘ Option ↓ | Ctrl Alt ↓ |

### Escopos adicionais

| Contexto | macOS | Windows/Linux |
| --- | --- | --- |
| Guia de atalhos, teclado inglês | ⌘ / | Ctrl / |
| Região seguinte no navegador | ⌘ F6 | Ctrl F6 |
| Região anterior no navegador | ⌘ Shift F6 | Ctrl Shift F6 |
| Regiões no app desktop | ⌘ Ctrl ←/→ | F6 ou Shift F6 |
| Controles dentro da região | Tab ou Shift Tab | Tab ou Shift Tab |
| Navegar lista, selecionar checkbox | ↑/↓, Espaço | ↑/↓, Espaço |
| Abrir destino lateral em janela separada | ⌘ Enter | Ctrl Enter |
| Editar o último envio elegível com composer vazio por padrão. Preferência alternativa foca a última mensagem visível | ↑ | ↑ |
| Rolar ou ir aos extremos da timeline | Page Up/Down, Home/End ou Espaço | Page Up/Down, Home/End ou Espaço |
| Grupo de mensagens do dia anterior ou próximo | Fn Shift ↑/↓ | Shift Page Up/Down |
| Voltar da thread para a conversa com foco no cabeçalho (Doers) | ← | ← |
| Menu de mensagens | Tab, M com acesso total por teclado. Botão Mais ações sempre disponível | Tecla Menu. Botão Mais ações sempre disponível |
| Abrir Atividade pela posição (Doers) | Ctrl 3 | Ctrl Shift 3 |
| Atividade com item focado | P0: ↑/↓ navega, Enter abre contexto. P1: resposta contextual, R lê, C dispensa, X seleciona para lote | Mesmas teclas |
| Operar link, menção ou anexo no Canvas | ⌘ Enter | Ctrl Enter |
| Ações da seção do Canvas, menu do bloco | Ctrl M com acesso total por teclado | Shift F10 |

A tecla regional da reação pode ser crase, cerquilha, barra inversa, sublinhado, ¡, à ou 、. A ajuda também lista ⌘/Ctrl com ö, ・, apóstrofo e à em layouts regionais para abrir a lista de atalhos. O guia web e a tabela principal divergem no marcador desktop de `⌘/Ctrl+J`. Para a Doers, permita essa ação no contexto da conversa quando a combinação chega à página. Em conflito de `⌘/Ctrl+Shift+K`, use composição no contexto que oferece a ação e mantenha Diretas no menu e na navegação posicional. Letras simples só operam em mensagem ou item de Atividade focados. Enter/Shift+Enter respeitam composição IME. Escape fecha primeiro o elemento mais interno. No localizador, escape cancela e restaura foco. Na timeline, Escape pode acionar Marcar como lida quando nenhuma edição ou camada estiver aberta. Essa é uma ação explícita, que limpa a marca manual com a revisão corrente. Scroll e entrada na conversa não limpam a marca. [Guia de teclado](https://slack.com/help/articles/115003340723-Navigate-Slack-with-your-keyboard), [acessibilidade de Canvas](https://slack.com/help/articles/15680435184531-Canvas-accessibility)

A cópia com ⌘/Ctrl+C vem do changelog de acessibilidade. As variantes Mac de reação usam a seção geral da tabela oficial. No Canvas, ações da seção (Ctrl+M, com Acesso Total pelo Teclado, ou Shift+F10) são distintas do menu contextual Cmd+Shift+/. “Alternar” no Safari vale se a página receber Ctrl+R. Conserve o botão de leitura e o menu contextual. [Changelog de acessibilidade](https://slack.com/help/articles/50668520513939-Accessibility-Changelog), [atalhos](https://slack.com/help/articles/201374536-Slack-keyboard-shortcuts), [Canvas](https://slack.com/help/articles/15680435184531-Canvas-accessibility)

| Prioridade de foco | Regra | Prova no browser |
| --- | --- | --- |
| IME e SO | Com `isComposing` ou composição vigente, preserve teclas do IME e texto. Combinações capturadas pelo host têm alternativa por botão/menu | Compor caracteres com Enter, setas e Escape e confirmar zero envio. No browser que intercepta Ctrl+R ou F6, acionar mesma operação por botão ou focar região pelo tab |
| Modal, menu e sugestões | Camada interna trata setas, Enter e Escape primeiro, com retorno ao acionador no fechamento. Menu de mensagem mantém Mais ações operável com Tab/Enter | Abrir modal com combobox, Esc fecha opções, novo Esc fecha modal e devolve foco. Nenhuma marcação de leitura ocorre |
| Composer | Editar texto tem precedência, inclusive Ctrl/⌘+Z. Colar URL com seleção cria link validado. ↑ sem texto, arquivo ou sugestões aciona o último envio elegível ou foca a timeline conforme preferência | Com texto ou seleção, teclas editam. Composer vazio com preferência alternada edita ou navega. Teste de colar URL e conteúdo IME |
| Mensagem, Atividade e Não lidas | Atalhos simples dependem do foco. Ctrl/⌘+C copia texto da mensagem quando não há seleção. ↑/↓ em lista move item e Tab chega às ações. ⌘+F6 (Mac web) ou Ctrl+F6 (Windows/Linux web) em Não lidas alcança a lista | Focar mensagem e exercitar E/T/A/R/U conforme capacidade. Copiar com seleção e sem seleção. Desfazer envio só chega ao diálogo quando as precondições valem |
| Navegação da aplicação | Prioridade após editor/camada. ⌘+F6 (Mac web) ou Ctrl+F6 (Windows/Linux web) percorre destinos → busca → lateral → conteúdo → composer → thread/visão dividida, omitindo regiões ausentes. Atalho de busca abre diálogo com retorno de foco. Host mantém Ctrl/⌘+W e demais teclas de janela | Fechar localizador restaura foco, Ctrl/⌘+K troca destino, A combinação web visita timeline/composer/thread/visão dividida; F6 simples é testado separadamente apenas no host desktop. Botões de navegação chegam aos mesmos destinos |
| Canvas | Com editor de Canvas ativo, atalhos de busca, comentário e contexto pertencem a ele. Com acesso total por teclado, Ctrl+M opera seção no Mac | Focar um bloco e testar seção versus menu contextual. Repetir alternância de modo via botão quando Safari captura a tecla |

**Menu de atalhos e comandos.** Botão Atalhos junto ao composer e `/` abrem o mesmo menu com busca, recentes do ator e sugestões disponíveis. Tab chega ao botão; setas escolhem resultado; Enter abre formulário ou executa após confirmação requerida; Esc retorna ao editor sem perder texto. Recentes guardam comandos, nunca o texto privado dos argumentos. `/join` é alias Doers de Entrar em canal. Os comandos respeitam a capacidade e nunca dependem exclusivamente de digitação; a UI oferece a mesma operação. [Menu e comandos](https://slack.com/help/articles/360057554553-Use-shortcuts-to-take-actions-in-Slack)

| Escopo | Comandos e comportamento Doers | Aceite |
| --- | --- | --- |
| Navegação | `/browse channels`, `/browse files`, `/people`, `/search`, `/drafts`, `/saved`, `/mentions` abrem seus destinos; `/saved` aponta a Início → Salvos. `/browse channels` é desktop na referência; a Doers web também oferece botão no mobile | Abrir pelo menu, pesquisar, executar recente e voltar com rascunho preservado |
| Canal | `/create channel`, `/archive`, `/join` (alias Doers), `/leave`, `/invite`, `/remove`, `/topic`, `/description`, `/rename` abrem formulário/confirmam a mesma mutação autorizada da UI | `/archive` só atua no canal atual autorizado; nunca em DM. Cancelar deixa revisão e conteúdo intactos |
| Conversa e preferências | `/msg`, `/send`, `/dm`, `/notifications`, `/mute`, `/status`, `/dnd`, `/darkmode` resolvem destino/política antes de executar | Destino ambíguo pede seleção; comando com ACL insuficiente não grava |
| Mídia | `/expand` e `/collapse` alteram exibição local de imagens/vídeos inline da conversa atual | Outra conversa e outro ator conservam preferência; expandir não inicia mídia automaticamente nem ignora movimento reduzido |
| Ferramentas | `/remind`, `/huddle`, `/workflow`, `/create workflow`, `/downloads`, `/shortcuts`, `/feedback` dependem de capacidade/plano/ambiente | Sem capacidade explica indisponibilidade; Feedback abre formulário interno, sem envio externo implícito |

## Provas de UX por etapa

Os cenários abaixo são critérios a executar durante implementação, não alegações de teste de runtime já realizado. A grade e os limiares próprios estão separados das evidências estáticas C01.

| Etapa | Percurso e verificação |
| --- | --- |
| Onda 01, fixture de 100 min | Início → canal não lido → separador/menção → reply em thread → retorno à raiz → Ctrl/⌘+K para DM → voltar com rascunho. Cabeçalho com membros/abas, botão de reação e menu de canal reconhecíveis em componentes Doers desde a fixture; ação ainda não persistida é sinalizada. Toque, teclado e foco executam a mesma fixture. Mapa de regiões: destinos e busca distintos no topo, lateral, histórico/composer e thread. Bordas de cabeçalho/abas/composer alinham na grade 4; contraste e foco usam tokens claro/escuro Doers |
| Primeira fatia persistida P0 | Repete a navegação da fixture em duas sessões do mesmo tenant: canal recebe mensagem e não lida, segundo ator abre/responde na thread, primeiro vê uma resposta, troca para DM por localizador e retorna com rascunho/âncora. Inclui contraste/foco S-204 desde o início. Antes de expandir administração, comprovar essa fatia no transporte real; adapters de #61/#66 recebem regressão na primeira ligação de cada um |
| Atividade P0 e P1 | P0: gerar DM, convite, menção e reply seguido; conferir badge sem duplicação, navegar, abrir contexto e voltar com foco/scroll; feed vazio não equivale a filtro futuro. P1: filtros vazios/indisponíveis, resposta contextual, seleção/lote, evento novo fora do lote e swipe Limpar mobile |
| Gate, revogação e falha | Abrir hash com gate off mostra indisponível e `GET /api/communication/context` 404; socket ausente com gate on dá 503 recuperável e mantém rascunho. Retirar gate durante long poll/job limpa projeções e ignora resultado antigo; restaurar o mesmo banco exige snapshot autorizado novo. Revogar conversa não mostra trecho em busca, prévia, A fazer ou janela secundária |
| Foco e adaptação | Em 320/390/768/1024/1440 e zoom 200%/400%, confirmar ordem de regiões, alvos 44, sem corte de composer e sem perda de rascunho ao abrir teclado mobile. No autocomplete, Tab aciona opção secundária e volta à mesma opção; Esc fecha prévia de aba sem marcar leitura; reordenar mantém foco na aba movida e anuncia posição. Visão dividida participa da sequência de regiões. Repetir com movimento reduzido, VoiceOver/TalkBack quando disponíveis, e registrar limitações do ambiente |

| Fronteira Doers | Casos de igualdade e passagem |
| --- | --- |
| Agrupamento 5 min | Mesmo autor/dia/contexto em 4:59 e 5:00 agrupa; 5:00.001 separa. Cruzar meia-noite local separa mesmo com 1 segundo. Divisor não lido ou evento de sistema também separa. Zoom muda reflow, não agrupamento |
| Acompanhar 96 px CSS | Medir `scrollHeight - scrollTop - clientHeight` antes de inserir: 95, 96 segue; 96.01 não segue e mostra novas mensagens. Repetir em zoom 200%/400%, usando CSS px e valores fracionários, com contexto focado e sem foco |
| Desfazer lote 10 s | Token válido antes de 10 s e aos 10 s exatos. Aos 10 s + 1 ms retorna expirado sem alterar dados. Teste concorrência, item posterior e marca manual nova; zoom não muda prazo nem deve ocultar o botão |
| Leitura manual | Abrir/rolar/receber mensagem em duas sessões preserva marca manual. Marcar lida ou Catch-up à direita limpa apenas a fronteira capturada. Swipe à esquerda em Catch-up só avança; em Atividade P1, swipe à esquerda limpa a notificação, com rótulo e feedback distintos |
