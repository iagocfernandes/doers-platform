# Gestos das páginas: contrato

Como se escreve em uma página do Work. Vale para a página inteira e para a que abre ao lado da conversa. Tarefas usam o mesmo editor sem estes gestos. O que cada formato guarda está em [formatos de página](formatos-de-pagina.md).

## O modelo de linhas

`src/workspace-rows.js` lê o documento como uma lista de linhas, cada uma com um nível. Todo gesto (mover, recuar, transformar, duplicar, apagar) muda essa lista e escreve só o trecho que mudou. Por isso cada gesto é um único desfazer, e listas se juntam e se separam sozinhas. Se a página ficaria mais funda do que pode ser salva, o gesto não acontece e a tela avisa.

| Arquivo | Cuida de |
| --- | --- |
| `src/workspace-gestures.js` | Teclas, menu do bloco e os itens de `/` |
| `src/workspace-handle.js` | Alça, `+` e arrastar |
| `src/workspace-writing.js` | Menu de `/` enquanto se digita, barra do texto selecionado e links |
| `src/workspace-blocks.js` | Destaque, código, imagem, marcador, sumário e colunas |
| `dist/workspace-menu.js` | Os menus flutuantes, com submenu e busca |
| `dist/workspace-pages.js` (`blockWays`) | O que depende das outras páginas: destinos, criar página, mover bloco |

## Teclas

| Tecla (Mac; no Windows, Ctrl) | O que faz |
| --- | --- |
| `/` | Menu de blocos; continuar a digitar filtra |
| `#`, `##`, `###`, `-`, `1.`, `[]`, `>`, `"` e espaço | Transforma a linha |
| ⌘⌥0 a ⌘⌥8 (Ctrl+Shift+0 a 8) | Texto, títulos 1 a 3, tarefa, marcadores, numerada, recolhível, citação |
| ⌘⇧↑ e ⌘⇧↓ | Move o bloco |
| ⌘⇧P | Move o bloco para outra página |
| ⌘D | Duplica |
| ⌘Enter | Marca a tarefa; abre ou fecha a lista recolhível |
| ⌘/ | Com texto selecionado, vai para a barra; sem, abre o menu do bloco |
| ⌘K | Com texto selecionado, cria ou muda o link; sem, busca páginas |
| Tab e ⇧Tab | Muda o nível |
| Esc | Escolhe o bloco. Depois: setas andam, Enter edita, Delete apaga |

## Colunas e imagens

- **Criar colunas:** `/` e "2 colunas" a "5 colunas"; ou soltar um bloco na beira direita ou esquerda de outro, onde aparece uma linha em pé. Pelo teclado, o menu do bloco tem "Pôr ao lado do de cima", "Levar à coluna da esquerda" e "Levar à coluna da direita".
- **Largura:** arrastar a divisa entre duas colunas, ou setas com ela em foco.
- Coluna que fica vazia some, e a última que sobra vira página comum. No celular e ao lado da conversa, as colunas viram pilha.
- **Imagem:** `/` e "Imagem", colar ou soltar o arquivo na página. As alças dos lados mudam a largura; dois cliques abrem a imagem inteira.
- **Código:** três crases ou `/`. Dentro dele não há menu `/` nem barra de formato, e Tab recua.

## Bloco para outra página

`PATCH …/workspace-pages/{id}` aceita `transfer`, sempre com `document`, que já é a página sem o bloco:

- `{"page_id": "…", "blocks": […]}` põe os blocos no fim da outra página, antes da linha vazia que a encerra;
- `{"page_id": "…", "block_ids": ["…"]}` traz de volta: tira esses blocos da outra página. Se um deles não está mais lá, responde 409 `work_block_not_found`.

As duas páginas mudam na mesma transação, ou nenhuma muda. A pessoa precisa poder editar as duas, e valem as regras de acesso de cada uma. A tela só tira o bloco depois da resposta, e "Desfazer" usa a volta.

Limites: bloco com arquivo ou imagem ainda não muda de página, porque o arquivo pertence à página de origem; registro de uma base não envia blocos.

## Endereço de um bloco

`#work/pages/<página>/<bloco>` abre a página, mostra o bloco e o deixa escolhido.
