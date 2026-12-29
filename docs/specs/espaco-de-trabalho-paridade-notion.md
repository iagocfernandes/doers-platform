# Espaço de trabalho com a experiência do Notion

29/12/2026 · **Plano e protótipo. Nada foi implementado.** A primeira etapa só começa depois do ok do titular.

Pedido do titular: deixar o Espaço de trabalho idêntico ao Notion em aparência e comportamento, sem as funções de IA dele. Código, ícones, nome e marca continuam nossos.

## Resumo

1. **O motor do editor fica. O que está em volta dele é refeito.** Já usamos TipTap/ProseMirror, com blocos identificados e salvamento automático. O que destoa é a camada visual: menus, alça, seleção, espaçamento e barra lateral.
2. **São nove etapas.** A primeira refaz a página e a barra lateral, em duas publicações pequenas. É a que mais aparece e não mexe em nenhum dado existente.
3. **A maior falta funcional é a lixeira.** Hoje uma página não pode ser excluída. É a segunda etapa.
4. **O Espaço de trabalho passa a ter medidas próprias.** O resto do painel segue o [guia de interface](guia-de-interface.md).

## Como isto foi levantado

| Fonte | O que deu | Limite |
| --- | --- | --- |
| Aplicativo do Notion 7.48.0 instalado no Mac, lido com a ferramenta REA | O pacote tem 127 arquivos e contém só a casca. O editor é carregado da internet, então o pacote não mostra como ele funciona | Módulos nativos com integridade divergente não foram usados como prova |
| Notion aberto no navegador, em janela de 1470px, em 29/12/2026 | Tamanhos, espaços, cores e menus medidos na tela | Só leitura. Nada foi criado, movido ou apagado |
| Ajuda pública do Notion | Atalhos, tipos de propriedade, lixeira, permissões, colunas | Descreve a regra, não a aparência |
| Nosso painel, em ambiente local com dados fictícios, e o código da `main` | Medidas e limites atuais | Não prova o painel publicado |

Nas tabelas, **V** é visto e medido na tela, **A** é descrito na ajuda oficial, **S** é suposto e precisa ser conferido antes de copiar. Capturas e medições brutas ficam em pasta local de operações, fora do Git.

## Matriz de paridade

Prioridade: **1** aparece em todo uso, **2** falta que atrapalha, **3** uso frequente, **4** uso avançado.

### Navegação e página

| Assunto | No Notion | No nosso, hoje | O que falta | Pri. |
| --- | --- | --- | --- | --- |
| Barra lateral | 270px, linha de 30px, letra de 14px, seções, busca no topo, ações só ao apontar. V | 236px ao lado do menu da Doers, de 288px: duas barras somam 524px | Uma barra só à vista; medidas, seções e ações por linha | 1 |
| Árvore | Seta no lugar do ícone ao apontar; `+` e `⋯`; arrastar para mover e ordenar. V, arrastar S | Seta sempre visível; ordem por título ou pelos links; mover só por formulário | Gestos agora; ordem livre na etapa 2 | 1 |
| Topo da página | 44px, caminho com `/`, "Editado", Compartilhar, link, favorito, `⋯`. V | 45px abaixo de outra barra de 46px; caminho com setas; "Salvo" | Uma barra só, com as mesmas ações | 1 |
| Título | 40px, peso 700, coluna de texto de 704px. V | 45px, espaçamento apertado, coluna de 764px | Medidas | 1 |
| Ícone | 78px sobre a capa; troca com um toque. V | O servidor guarda emoji; a tela não tem como escolher | Seletor | 1 |
| Capa | Até 280px de altura; trocar e reposicionar. V | Só capas vindas de importação, carregadas do endereço do Notion | Galeria própria; envio de imagem depois | 1 |
| Índice flutuante | Traços à direita; abre ao apontar. V | Não existe | Tudo | 3 |
| Menu `⋯` da página | Busca, copiar link, duplicar, mover, histórico, bloquear, lixeira, contagem de palavras. V | Inserir visualização, nova subpágina, renomear, mover | O restante, por etapa | 1 a 3 |
| Celular | Barra lateral em tela cheia e blocos em uma coluna. A | Funciona, com alça espremida na margem | Ações do bloco junto ao teclado. A forma exata é S | 2 |

### Blocos e escrita

| Assunto | No Notion | No nosso, hoje | O que falta | Pri. |
| --- | --- | --- | --- | --- |
| Menu `/` | Grupos, ícones, atalho à direita, filtra ao digitar, em qualquer ponto da linha. A; aparência S | Só em parágrafo vazio; lista de nomes sem ícone nem grupo | Refazer | 1 |
| Alça e `+` | `+` de 24px e alça de 18px, a 8px do texto. V | `+` e alça de 23px; ficam fora de linha em títulos e bases | Refazer | 1 |
| Menu do bloco | Transformar em, cor, copiar link, duplicar, mover para, excluir, comentar. V | Subir, descer, duplicar, excluir | Refazer; comentar na etapa 6 | 1 |
| Arrastar | Linha azul mostra o destino; ao lado cria coluna. A; aparência S | Só no nível de cima, sem linha de destino | Linha, níveis e soltar em outra página; colunas na etapa 3 | 1 |
| Selecionar texto | Cartão com tipo, cor, negrito, itálico, sublinhado, link, riscado, código, equação. V | Não abre nada. A formatação fica em um item do menu `/` | Refazer | 1 |
| Formatos aceitos | Os de cima, com 10 cores de texto e 10 de fundo. V | Negrito, itálico, riscado, código | **Link**, sublinhado, cores | 1 |
| Atalhos | Ampla lista, com `⌘⌥1`, `⌘D`, `⌘⇧↑`, `Esc` para selecionar o bloco. A | Os do editor e parte das marcas ao digitar | Ver a lista da etapa 1 | 1 |
| Blocos básicos | Texto, quatro títulos, listas, tarefas, recolhível, citação, divisor, página. V | Todos, menos o título 4 | Título 4 | 3 |
| Outros blocos | Destaque, código, imagem, vídeo, arquivo, marcador de site, equação, sumário, colunas, bloco sincronizado. A | Arquivo com prévia; tabela simples | Colunas, destaque, código, imagem, marcador e sumário | 2 |
| Tabela simples | Alças de linha e coluna, cor, cabeçalho. S | Até 20 por 20, com botões de linha e coluna | Alças e cabeçalho | 3 |
| Tamanho da página | Sem limite prático conhecido. S | 1.000 blocos, 16 mil caracteres, 12 níveis | Medir com páginas grandes e subir | 2 |
| Links e menções | `@` para pessoa, página e data; `[[` e `+` para página. A | Página só como bloco; menção só em comentário de tarefa | `@`, `[[` e "o que aponta para cá" | 3 |

### Trabalho em equipe e segurança

| Assunto | No Notion | No nosso, hoje | O que falta | Pri. |
| --- | --- | --- | --- | --- |
| Excluir | Lixeira por 30 dias, com restaurar. A | **Não existe** em páginas, bases, registros nem visões | Lixeira completa | 2 |
| Duplicar e favoritos | No menu da página e da barra lateral. V | Não existem para páginas | Os dois | 2 |
| Compartilhar | Pessoas, nível de acesso, acesso geral, copiar link. Níveis: total, editar, comentar, ver. V e A | **Quem vê é escolhido na criação e não muda.** Dois níveis: ler e editar. O botão só copia o link | Mudar depois; ver quem tem acesso | 2 |
| Herança | Subpágina herda; mudar nela a separa. A | Subpágina só pode ter o mesmo público ou menos | Regra ao mudar a página de cima | 2 |
| Comentários | Na página, no bloco e no trecho; resolver. V | Só em tarefas | Páginas, blocos e registros | 3 |
| Histórico | Versões a cada 10 minutos de edição, por 7 a 90 dias. A | O número da versão existe; o conteúdo antigo não é guardado | Guardar, mostrar e restaurar | 3 |
| Editar junto | Várias pessoas na mesma página, com cursores. V parcial | Se duas editam, a segunda recebe aviso e escolhe | Junção automática | 4 |
| Busca | `⌘K`, por título e texto, com filtros e prévia. V | Não existe na tela. O agente já procura por título e texto | Busca para pessoas | 3 |
| Modelos | De página e de base, com botão. A | Não existem | Modelos | 4 |
| Importar e exportar | Markdown, CSV, HTML, PDF. A | Importação feita sob medida, sem botão geral | Markdown e CSV | 4 |

### Bases de dados

| Assunto | No Notion | No nosso, hoje | O que falta | Pri. |
| --- | --- | --- | --- | --- |
| Tabela | Cabeçalho de 36px, linha de 37px, editar na célula, "Abrir" ao apontar, largura de coluna ajustável. V; ajuste S | Só a opção única é editada na célula; o resto abre formulário | Editar todos os tipos na célula, medidas, largura e ordem | 2 |
| Abrir um registro | Painel lateral de metade da tela, central ou inteiro. V e A | Página inteira | Painel lateral | 2 |
| Visões | Tabela, quadro, lista, galeria, calendário, linha do tempo, gráfico, mural, formulário. A | As seis primeiras | Gráfico e formulário | 4 |
| Quadro | Colunas de 276px com cor, cartões arrastáveis. V; arrastar S | Colunas e cores; cartão não é arrastado | Arrastar entre colunas | 2 |
| Configurar a visão | Painel com formato, propriedades, filtro, ordem, grupo, cor. V | Um formulário único | Painel e barra de filtros | 3 |
| Propriedades | 22 tipos. A | 10: texto, número, opção, várias opções, data, caixa, ligação, link, e-mail, telefone | Situação, pessoa, arquivo, criado e editado (quem e quando), número de registro | 3 |
| Filtros | Grupos E/OU em três níveis e operadores por tipo. A | Até 20 regras somadas; igual, diferente, contém e qualquer uma | Operadores de data, número e vazio; grupos | 3 |
| Ordenar e agrupar | Várias ordens; grupo e subgrupo. A | Até três ordens; grupo no quadro | Grupo na tabela e na lista | 3 |
| Ligações | Entre bases, com o lado inverso. A | Uma direção | Mostrar dos dois lados | 3 |
| Somas e fórmulas | Rodapé da coluna, resumo de ligação, fórmula, botão. A | Não existem | Rodapé primeiro, depois resumo e fórmula | 4 |

Fora do plano, por serem IA: escrever com IA, perguntar, preencher sozinho e agentes do Notion. Na Doers esse papel é dos agentes Hermes.

## Medidas

Valores vistos na tela (V), salvo indicação. "Protótipo" é o que o protótipo mede no navegador.

| Item | Notion | Nosso hoje | Protótipo |
| --- | --- | --- | --- |
| Barra lateral e linha | 270 · 30 | 236 · 30 | 270 · 30 |
| Topo da página | 44 | 45 | 44 |
| Coluna de texto | 704 | 764 | 704 |
| Título da página | 40/48, 700 | 45/52, 710 | 40/48, 700 |
| Texto | 16/24 | 16/26,4 | 16/24 |
| Bloco de uma linha | 40 | 26 mais margens | 40 |
| Título 2 (total) | 24/31,2, 600 · 67,2 | 24 | 24/31,2, 600 · 67,2 |
| Título 3 (total) | 20/26, 600 · 58 | 19 | 20/26, 600 · 58 |
| Item de lista | 28, com 1 entre itens e 6 nas pontas | 26,4 | igual |
| Divisor · link de página | 13 · 40 | 49 · 32 | 13 · 40 |
| Menu | 265 de largura, canto 10, item 28, letra 14 | 280, canto 7, item 33 | igual ao Notion |
| Título no painel lateral | 32/38,4 | 45 | 32/38,4 |

**Bases (etapa 4).** Aba 32 em faixa de 40. Botão "Novo" 28, azul `#2783de`, canto 6. Etiqueta de opção 20, canto 4; de situação 20, canto 10, com ponto. Cartão do quadro 260, canto 10, título 15/22,5. Painel lateral de 735 em janela de 1470.

**Movimento.** Barra lateral: largura em 0,2s. Setas: giro em 0,2s. Botões: fundo em 0,02s. Controles da capa: opacidade em 0,16s. Duração dos menus e do arrastar: S.

**Cores principais.**

| Uso | Claro | Escuro |
| --- | --- | --- |
| Fundo · barra lateral · menu | `#fff` · `#f9f8f7` · `#fff` | `#191919` · `#202020` · `#252525` |
| Texto · apoio · discreto | `#2c2c2b` · `#7d7a75` · `#a19e99` | `#f0efed` · `#ada9a3` · `#7d7a75` |
| Texto da barra lateral | `#5f5e59` | `#bcbab6` |
| Linha · borda | `#1c13011c` · `#e6e5e3` | `#ffffeb1a` · `#383836` |
| Ao apontar · selecionado | `#37352f0f` · `#00000008` | `#ffffff0e` · `#ffffff0e` |

**Cores de texto e fundo.** Texto igual nos dois temas; fundo claro e escuro.

| Cor | Texto | Fundo claro | Fundo escuro |
| --- | --- | --- | --- |
| Cinza | `#7d7a75` | `#f0efed` | `#383836` |
| Marrom | `#9f765a` | `#f5ede9` | `#45362d` |
| Laranja | `#d27b2d` | `#fbebde` | `#53361f` |
| Amarelo | `#cb9434` | `#f9f3dc` | `#504425` |
| Verde | `#50946e` | `#e8f1ec` | `#263d30` |
| Azul | `#387dc9` | `#e5f2fc` | `#233850` |
| Roxo | `#9a6bb4` | `#f3ebf9` | `#3c2d47` |
| Rosa | `#c14c8a` | `#fae9f1` | `#4e2b3c` |
| Vermelho | `#cf5148` | `#fce9e7` | `#502c29` |

A letra é a do sistema (San Francisco no Mac, Segoe no Windows). Nenhuma fonte precisa ser licenciada.

**Ainda não medido:** aparência do menu `/`, linha de arrastar, largura de coluna, espaços do título 1, destaque, código e citação, duração dos menus, lixeira, histórico e celular. O protótipo usa valores supostos nesses pontos. Uma página de teste vazia no Notion do titular, com o ok dele, resolve quase todos.

## O editor atual aguenta?

**Sim, com a parte visual refeita.** Trocar de motor custaria a reescrita do salvamento, dos conflitos, das visualizações dentro da página e do que o agente cria, sem ganho visível.

| Parte | Decisão |
| --- | --- |
| Motor TipTap 3.34 e identidade dos blocos | Fica. Já existe extensão para link e sublinhado no pacote instalado, hoje desligada |
| Salvamento automático, revisão e recuperação de conflito | Fica |
| Alça, menu `/`, menu do bloco e seleção (`src/task-page-blocks.js`) | Refeitos em arquivos próprios, sem acoplar à tarefa |
| Estilo (`dist/task-page-editor.css`, `dist/workspace-pages.css`) | Refeito com variáveis só do Espaço de trabalho |
| Formatos e blocos aceitos (`backend/work_document.py`) | Ampliado aos poucos, sempre somando |
| Edição ao mesmo tempo | Pede um serviço novo de junção. Fica para o fim, com decisão própria |

## Como convive com o guia de interface

A [decisão 25](../decisoes/25-experiencia-do-painel.md) dizia que o Espaço de trabalho seguiria o guia. O pedido de 29/12/2026 muda isso só nesta área.

| Lugar | Regra |
| --- | --- |
| Menu da Doers, Hoje, Conversas, Agentes | Guia de interface |
| Cartão dentro da conversa | Guia de interface |
| Miolo do Espaço de trabalho | Este documento |
| Página aberta ao lado da conversa | **A moldura** (abrir, fechar, ajustar largura, `Esc`) segue o guia. **O conteúdo** segue este documento, com título de 32px |
| Textos, avisos, foco visível, movimento reduzido | Guia, em toda parte |

As cores novas ficam em variáveis próprias (`--ws-*`), presas à área, e nunca trocam as `--cv-*`. No mouse, os alvos ficam menores que os 36px do guia, porque é isso que torna a experiência igual. No celular continuam em 44px. O tamanho mínimo de 13px ganha exceção nos rótulos de seção, de 12px.

O defeito da página ampliada espremida à esquerda já está em correção em outro trabalho e não entra aqui.

## Etapas

Cada linha é publicável sozinha. O agente e a pessoa usam sempre os mesmos blocos: um formato novo só entra quando o servidor, a tela e a ferramenta do agente o entendem.

| Etapa | O que a pessoa ganha | Banco |
| --- | --- | --- |
| **1. Página e barra lateral** | A cara e os gestos do Notion | Não muda tabela |
| 2. Organizar sem medo | Lixeira, duplicar, favoritos, ordem livre | Colunas novas |
| 3. Blocos que faltam | Colunas, destaque, código, imagem, marcador, sumário, título 4 | Não muda tabela |
| 4. Bases com a cara do Notion | Editar na célula, painel lateral, arrastar no quadro, largura de coluna | Campo novo na visão |
| 5. Achar e ligar | Busca `⌘K`, `@`, `[[`, "o que aponta para cá" | Índice de busca |
| 6. Trabalhar em equipe | Mudar quem vê, comentar, histórico | Tabelas novas |
| 7. Bases avançadas | Mais propriedades, filtros em grupo, somas, resumo, fórmula, gráfico, formulário | Campos novos |
| 8. Modelos, importar e exportar | Começar de um modelo; Markdown e CSV | Tabela nova |
| 9. Editar ao mesmo tempo | Cursores e junção automática | Serviço novo |

### Etapa 1: página e barra lateral

É a que está no protótipo. Sai em duas publicações.

**1A. A cara.** Barra lateral, árvore, topo, título, ícone, capa, espaçamento, menus e tema escuro. O menu da Doers se recolhe sozinho nesta área, e a pessoa pode reabri-lo.

- Arquivos: `dist/workspace-pages.js` e `.css`, `dist/task-page-editor.css`, `dist/work-page-appearance.css`, `dist/index.html`, ícones próprios em `dist/ui.js`; `appearance` em `backend/office_workspace_pages.py` passa a aceitar uma capa da nossa galeria.
- Limpeza junto: as imagens deixam de vir de `notion.so`. Páginas importadas que usam essas imagens mostram ícone e capa nossos, sem apagar o valor guardado.
- Dúvida a resolver no código: separar "Só para você" de "restrita a algumas pessoas" pede que o servidor diga qual é o caso.

**1B. Os gestos.** Alça, `/`, menu do bloco, seleção de texto, arrastar com linha de destino e níveis, soltar em outra página, atalhos, link, sublinhado e cores.

- Arquivos: módulos novos em `src/`, `src/task-page-editor.js`, `backend/work_document.py`, `backend/work_markdown.py`, `backend/office_work_tools.py`, `docs/specs/task-page-blocks.md`.
- Atalhos: `⌘B`, `⌘I`, `⌘U`, `⌘⇧S`, `⌘E`, `⌘K` no texto, `⌘⌥0` a `⌘⌥7`, `⌘D`, `⌘⇧↑` e `⌘⇧↓`, `⌘Enter`, `⌘/`, `Tab`, `Esc`, setas entre blocos e `⌘\`. Atalhos que o navegador reserva são testados em Chrome e Safari.
- Link só aceita `https`, `http`, `mailto` e endereços do próprio painel.
- O agente passa a escrever links de verdade em vez de texto com o endereço ao lado.

| Risco | Cuidado |
| --- | --- |
| Uma versão antiga abrir página com formato novo | Duas publicações: primeiro tudo sabe ler, depois a tela passa a criar. A volta para a versão que lê é segura |
| Tarefas usam o mesmo editor | Os testes de tarefa rodam juntos; o estilo novo fica preso à área |
| Perder texto ao arrastar ou transformar | Desfazer cobre toda ação; teste compara o texto antes e depois |
| Página ao lado da conversa | Mesmo componente nos dois lugares; teste nos dois |
| Permissões | Nenhuma regra muda. Mover bloco para outra página exige poder editar as duas, e um erro no meio não pode duplicar nem perder |

**Pronta quando:**

1. As medidas da tabela batem com tolerância de 1px, conferidas por um teste no navegador.
2. Capturas lado a lado, com conteúdo fictício equivalente, em claro e escuro, em 1440, 1024 e 390px, são aprovadas pelo titular.
3. Cada gesto funciona com mouse e com teclado, inclusive na página ao lado da conversa.
4. Páginas de hoje abrem iguais em conteúdo, e nenhuma é regravada só por ser aberta.
5. Página criada pelo agente e página criada à mão têm os mesmos blocos.
6. Quem só lê não vê alça, `/` nem menus de edição.
7. Nenhum pedido de rede vai para endereço do Notion.

### Etapas 2 a 9

| Etapa | Onde mexe | Risco principal e cuidado | Pronta quando |
| --- | --- | --- | --- |
| 2 | Páginas, bases, registros e visões no servidor; barra lateral; cartões | Excluir página com subpáginas ou ligações: vai junto e volta junto. Nada sai do banco na primeira versão; o apagamento definitivo é decisão à parte | Excluir, ver na lixeira e restaurar devolve a mesma árvore, ligações e permissões; cartão de item excluído explica o que houve |
| 3 | `src/`, `work_document.py`, `work_markdown.py` | Colunas mudam a estrutura: entram com um só nível e viram pilha no celular. Imagem usa os anexos que já existem | Cada bloco é criado por `/`, arrastado, salvo, lido pelo agente e igual lado a lado |
| 4 | `workspace-databases.js`, `workspace-timeline.js`, `workspace-calendar.js`, `linked-view-tabs.js` | Duas pessoas na mesma linha: salva célula a célula e mostra o valor atual | Criar, editar e mover registros sem abrir formulário; igual lado a lado com 500 registros |
| 5 | Servidor de páginas e bases; busca; editor | Mostrar título que a pessoa não pode ver: o filtro de acesso roda antes da contagem | Resultado nunca traz item sem acesso, nem o número deles |
| 6 | `office_workspace_access.py`, comentários, histórico | Abrir ou fechar demais: mostra quem ganha e quem perde antes de aplicar; subpáginas acompanham; tudo registrado | Prova com duas contas: ganhou, perdeu, comentou, restaurou |
| 7 | Contrato das bases e das visões | Fórmula lenta ou perigosa: linguagem pequena, sem código livre, com limite | Mesmos resultados que uma planilha de conferência |
| 8 | Importação e exportação | Arquivo grande ou malicioso: limites e prévia antes de gravar | Exportar e importar de volta mantém o conteúdo |
| 9 | Serviço de junção e editor | Convivência com o agente e com a revisão atual | Duas pessoas e o agente na mesma página, sem perda |

A lixeira vem antes dos blocos porque a falta dela impede organizar. O agente ganha editar e excluir só depois da etapa 2, com a volta garantida, e em pedido separado.

## Marca e direitos

O produto será vendido, e "indistinguível" é justamente o que pode gerar questionamento. Estes cuidados valem para toda etapa e não substituem parecer jurídico.

- Medimos a tela e escrevemos o nosso código. Nada do código do Notion foi nem será copiado.
- Ícones, capas e ilustrações são desenhados aqui. Emoji é o do próprio sistema.
- O nome Notion não aparece na interface, em propaganda nem em endereço. "Importar do Notion" é uso descritivo e entra só na etapa 8.
- O menu e a marca Doers ficam sempre à vista, para ninguém confundir quem é o fornecedor.
- **Pendência atual:** `dist/workspace-pages.js` carrega ícones e capas de `notion.so`. Isso usa arte de terceiros e avisa o Notion quando alguém abre a página. Sai na 1A.
- Antes do primeiro cliente pagante, um advogado de propriedade intelectual confere a semelhança visual.

## Decisões para o titular

| Pergunta | Recomendação |
| --- | --- |
| Aprovar a etapa 1 como está no protótipo? | Sim, em duas publicações: a cara e depois os gestos |
| Recolher o menu da Doers dentro do Espaço de trabalho? | Sim. Com as duas barras abertas, nunca parecerá o Notion |
| Criar uma página de teste vazia no Notion dele para medir o que falta? | Sim. Uma página, apagada no fim |
| Trocar o nome para Work junto com a 1A? | Sim. É a mesma tela, e evita duas mudanças seguidas |
| Consultar advogado sobre a semelhança? | Sim, antes de vender. Não trava a etapa 1 |

## O nome: Work

Decidido pelo titular em 29/12/2026, no lugar de "Espaço de trabalho". Agentes vira **Agents** e Escritório vira **Office**. Falta ele decidir os nomes de Hoje e Conversas (sugestões: Home e Chat) e se os textos dentro das telas continuam em português. O protótipo já usa Work, Agents e Office, com o resto em português.

A troca é pequena, publicável sozinha e pode sair junto com a 1A. Aparece em:

| Lugar | Arquivos |
| --- | --- |
| Menu, barra do celular e nome da área | `dist/index.html`, `dist/live.js` |
| Cabeçalho da área e avisos | `dist/work-ui.js` |
| Painel ao lado da conversa | `dist/work-beside.js` |
| Cartões e seletor de itens da mensagem | `dist/work-cards.js`, `dist/work-picker.js`, `dist/office-media-ui.js` |
| Editor e assistente do painel | `src/task-page-blocks.js` (com novo bundle), `dist/panel-assistant.js` |
| Textos que o agente lê e avisos do servidor | `backend/office_work_tools.py`, `backend/office_work_reading.py`, `backend/office_actions.py`, `backend/operations.py` |
| Descrição da ferramenta no plugin | `deploy/hermes_plugin/doers-painel/` |
| Testes, guia e decisões | `tests/`, `scripts/`, `docs/` |

- O nome técnico `doers_espaco_de_trabalho` e os endereços `#work/…` ficam como estão: trocar a ferramenta exige reinstalar o plugin em cada agente e não muda nada para quem usa. A descrição dela muda na próxima atualização do plugin.
- No menu de empresas, em Integrações e no WhatsApp, "espaço de trabalho" quer dizer a empresa. Esses textos não viram Work: passam a dizer "empresa".

## O protótipo

Página única e clicável, com dados fictícios, em claro e escuro, no computador e no celular. Mostra a etapa 1, a página ao lado da conversa e uma captura de como é hoje. O link foi entregue ao titular; o arquivo fica fora do Git.

Funcionam: escrever, `/`, `+`, alça, arrastar, transformar, cores, seleção, link, ícone, capa, subpáginas, mover e desfazer. Não funcionam, de propósito: seleção que atravessa vários blocos, bases, envio de arquivo e o que é de outra etapa. Nada é salvo.
