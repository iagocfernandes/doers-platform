# Formatos de página: contrato

O corpo de tarefas e de páginas do Work é um documento de blocos ([contrato dos blocos](task-page-blocks.md)). Este arquivo diz que formatos o texto e os blocos aceitam. As regras vivem em dois lugares e mudam juntas: `backend/work_document.py` confere, `src/page-formats.js` mostra.

## No texto

| Formato | Como fica guardado |
| --- | --- |
| Negrito, itálico, riscado, código, sublinhado | `{"type":"bold"}`, e assim por diante, sem atributos |
| Link | `{"type":"link","attrs":{"href":"…"}}` |
| Cor | `{"type":"textColor","attrs":{"color":"red"}}` |

Um texto tem uma cor só: do texto (`red`) ou do fundo (`red_background`). As cores são `gray`, `brown`, `orange`, `yellow`, `green`, `blue`, `purple`, `pink` e `red`.

## No bloco

`attrs.color`, com os mesmos valores, em parágrafo, título, citação, item de lista, tarefa, lista recolhível e destaque. Bloco sem cor não guarda o atributo.

## Blocos só das páginas

| Bloco | Tipo guardado | O que guarda |
| --- | --- | --- |
| Título 4 | `heading` | `level: 4` |
| Destaque | `workspaceCallout` | `emoji` e `color`; dentro dele, blocos, a começar por um parágrafo |
| Código | `codeBlock` | `language`; dentro dele, só texto sem formato |
| Imagem | `workspaceImage` | `attachmentId` de um anexo da própria página, `width` de 10 a 100 (% da página); o texto é a legenda |
| Marcador de site | `workspaceBookmark` | `url` com `http` ou `https`, e `title`. O painel não busca nada no endereço |
| Sumário | `workspaceToc` | Nada: a tela o monta com os títulos da página |
| Colunas | `workspaceColumns` com 2 a 5 `workspaceColumn` | `width` de cada uma. Só no nível de cima da página: não há coluna dentro de coluna nem de lista |

Arquivo e imagem pertencem à página: colados em outra, ficam só as palavras, com aviso.

O agente cria os mesmos blocos com Markdown: `####` é título 4, três crases abrem código, `> [!note]` ou uma citação que começa com emoji é destaque, `[toc]` é sumário.

## Ícone da página e do registro

`appearance` guarda um ícone só: `emoji` (qualquer emoji, com tom de pele), `icon` (um ícone nosso de uma cor), `icon_file` (imagem da própria página) ou `notion_icon` (o que veio de uma importação).

`icon` é o nome e a cor: `rocket_blue`. As cores são as mesmas do texto. O servidor confere a forma e a cor, não o nome; um nome que não está no inventário aparece como o documento comum.

O inventário fica em `dist/vendor/page-icons`, montado por `scripts/build-page-icons.mjs` a partir de dois conjuntos abertos com licença MIT: emojibase (nomes dos emojis em português) e Phosphor (ícones de uma cor, sem as marcas de empresas). Nenhum desenho vem do Notion. A página baixa só as letras dos ícones que usa.

## Endereço de um link

Só `https`, `http`, `mailto` ou um item do próprio painel: `#work/pages/<id>`, `#work/pages/<id>/<bloco>`, `#work/tasks/<id>` e `#work/databases/<id>`, com até 2.000 caracteres. O resto é recusado ao salvar e, na tela, aparece como texto sem endereço. Link para fora abre em outra aba, sem dizer de onde a pessoa veio.

Quem lê a página como texto (agentes, busca, execuções) recebe o endereço depois das palavras: `plano (https://…)`. O resumo de tarefa que vai para o WhatsApp fica sem ele, porque um endereço pode carregar uma chave.

## Até onde dá para voltar

| O que já foi usado | Versão mais antiga segura |
| --- | --- |
| Links, sublinhado e cores | `5ac1455` (32ª publicação), a primeira que os lê |
| Blocos só das páginas, imagem própria de capa ou ícone, largura de coluna em uma base | A que publicou este contrato |
| Ícone de uma cor em página ou registro, bandeiras da Inglaterra, da Escócia e do País de Gales | A que publicou o inventário de ícones. Nas anteriores, o ícone aparece como documento comum e trocá-lo é recusado |

Uma versão mais antiga recusa salvar a página ou perde o formato ao editar.

Tarefas mostram e preservam os formatos de texto, mas não têm como criá-los pela tela. Os blocos só das páginas não entram em tarefas.
