# Guia de interface

Vale para telas novas e para telas antigas quando forem refeitas. Origem: [decisão 25](../decisoes/25-experiencia-do-painel.md). Primeira tela no padrão: Conversas (`dist/conversations.css` guarda as cores e medidas).

## A régua

Quem usa não é técnico. Em cada tela a pessoa responde, sem ajuda: onde estou, o que precisa de mim, o que faço agora, como volto.

1. **Uma ação principal por tela.** Só ela é azul. As outras são discretas.
2. **O comum primeiro, o avançado a um toque.** Conexão e detalhes técnicos ficam em painel lateral ou "Mais ações". Modelo e esforço são exceção: ficam no campo de mensagem, em um só menu, porque o titular os usa a cada conversa.
3. **Nada some sem explicação.** Vazio, carregando, erro e sem permissão são telas desenhadas, não sobras.
4. **Desfazer em vez de perguntar.** Confirmação só para o que não tem volta.
5. **Lista limpa.** Sem moldura nem botão em cada linha. O que se faz com um item aparece ao apontar para ele, ou ao segurar no celular, e também na tela do item.

## Medidas

| Item | Valor |
| --- | --- |
| Fonte | A do sistema. Texto de conversa 16px, interface 15px, apoio 13 a 14px. **Nunca abaixo de 13px.** |
| Título | 18px no cabeçalho, 28 a 34px em telas vazias, com espaçamento negativo perto de −0,02em |
| Alvo de toque | 44px no celular. 40px com mouse; 36px só em ação secundária |
| Cantos | 12px em botões e campos, 14 a 16px em linhas e blocos, 20px em painéis, 26px no campo de mensagem |
| Rostos | Agente é quadrado arredondado (28%). Pessoa é círculo. Reunião é ícone de grupo |
| Cores | Só as variáveis `--cv-*`. Azul é ação, laranja é "precisa de você", nada mais usa essas cores |
| Largura de leitura | Até 740px |

## Movimento

- O botão responde ao toque, não ao soltar: encolhe para 0,96.
- Entrada e saída pelo mesmo caminho. No celular a conversa vem da direita e volta para a direita.
- Sem repique. Curva `cubic-bezier(.3,.9,.3,1)`, de 160 a 360ms. Só `transform` e `opacity`.
- "Reduzir movimento", "reduzir transparência" e "mais contraste" do sistema são respeitados.

## Palavras

| Em vez de | Use |
| --- | --- |
| perfil, runtime, execução | agente, conversa, trabalho |
| Catálogo de modelos indisponível | Não deu para carregar outros modelos agora. A conversa segue normal. |
| Erro 404 | O que aconteceu e o que a pessoa pode fazer |

As áreas do menu têm nome em inglês (Home, Chat, Work, Agents, Office, Skills); o resto da tela fala português. Ao citar uma área, use o nome do menu: "Abrir no Work". A lista está na [decisão 25](../decisoes/25-experiencia-do-painel.md#nomes-do-menu).

Frases curtas, na voz de quem ajuda. Sem travessão. Botão diz o que faz ("Criar uma tarefa"), nunca "OK".

Um texto que promete privacidade ou efeito precisa ser exato. "No painel, só você vê esta conversa" vem sempre com "o que o agente aprende aqui vale para toda a equipe".

## Conversa com um agente

- A pessoa fala à direita; o agente ocupa a largura de leitura, sem nome nem moldura repetidos ([decisão 27](../decisoes/27-conversa-direta-com-o-agente.md)).
- O trabalho cabe em uma linha que diz o que acontece agora. Os passos abrem a um toque (`dist/conversation-live.js`).
- O texto cresce sem redesenhar a página: foco, rascunho, passos abertos e posição de leitura ficam onde estavam.
- Comandos e arquivos em letra de código. "Não funcionou" vem escrito, não só em cor.

## Canais e tópicos

- O canal usa as mesmas medidas da conversa (`dist/channels-page.js`, `dist/channels.css`). O tópico abre ao lado; sem espaço, ocupa o lugar do canal.
- O campo diz sempre quem vai responder antes de a pessoa enviar.
- Só muda na tela a mensagem que mudou: nada pisca, e quem lê mais acima não perde o lugar.
- Uma decisão pendente aparece no tópico e também na mensagem do canal que o abriu.
- As rotinas abrem no lugar do tópico (`dist/channel-routines.js`). Um relatório longo aparece cortado no canal, com "Mostrar tudo", e inteiro no tópico.
- Uma leitura nunca redesenha o campo em que alguém escreve. O que foi digitado em uma rotina nova espera a pessoa voltar.

## Páginas do Work

As páginas do Work e a barra lateral delas seguem medidas próprias, aprovadas pelo titular em 29/12/2026, e não as deste guia.

- As variáveis começam com `--ws-` e ficam em `dist/workspace-pages.css`. Fora de `.workspace-pages` elas não existem, e as `--cv-` não mudam por causa delas.
- `dist/workspace-document.css` cuida dos blocos do texto. A página da tarefa usa o mesmo editor e mantém a aparência dela.
- Ícones são emojis do sistema; capas são cores e texturas nossas (`dist/workspace-appearance.js`). Nenhuma imagem vem de outro serviço.
- A alça, os menus e os atalhos de escrita seguem o [contrato dos gestos](gestos-das-paginas.md). Menu novo nesta área usa `dist/workspace-menu.js`.
- Nesta área o menu da Doers começa recolhido. O que a pessoa escolher ali vale só ali.
- `tests/workspace-page-look.browser.mjs` confere as medidas com folga de 1 px.

## Itens do Work em uma conversa

- O cartão tem uma moldura só. A base mostra até três registros; o resto abre ao lado (`dist/work-cards.js`, `dist/work-cards.css`).
- Uma tarefa pedida na conversa ocupa uma linha, com os botões da [situação em que está](../decisoes/27-conversa-direta-com-o-agente.md#tarefa-na-conversa). Só o primeiro botão pode ser azul.
- Tudo o que abre ao lado usa o mesmo lugar, os mesmos botões e a mesma tecla Esc: arquivo, tarefa, página, base e tópico (`dist/side-panel.js`). Abrir um fecha o outro.
- Ao lado fica o conteúdo. Mudar a estrutura fica no Work, a um toque no topo do painel.
- Uma leitura nova nunca apaga o que a pessoa está escrevendo, nem tira o foco do teclado.

## Uma tela está pronta quando

- [ ] funciona em 1440, 1024 e 390px, sem rolagem para o lado
- [ ] foi vista nos temas claro e escuro
- [ ] tem vazio, carregando, erro, sem permissão e lista longa
- [ ] dá para usar só com teclado, com foco visível, e volta com o botão do navegador
- [ ] trocar de empresa ou de agente não deixa nada do anterior na tela
- [ ] preserva o perfil do agente em links e pedidos
- [ ] tem teste do comportamento, e o PR separa o que foi implementado do que foi comprovado
