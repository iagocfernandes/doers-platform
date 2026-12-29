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

`attrs.color`, com os mesmos valores, em parágrafo, título, citação, item de lista, tarefa e lista recolhível. Bloco sem cor não guarda o atributo.

## Endereço de um link

Só `https`, `http`, `mailto` ou um item do próprio painel: `#work/pages/<id>`, `#work/pages/<id>/<bloco>`, `#work/tasks/<id>` e `#work/databases/<id>`, com até 2.000 caracteres. O resto é recusado ao salvar e, na tela, aparece como texto sem endereço. Link para fora abre em outra aba, sem dizer de onde a pessoa veio.

Quem lê a página como texto (agentes, busca, execuções) recebe o endereço depois das palavras: `plano (https://…)`. O resumo de tarefa que vai para o WhatsApp fica sem ele, porque um endereço pode carregar uma chave.

## Duas publicações

1. **Ler.** Servidor e tela aceitam e mostram os formatos, mas nada os cria.
2. **Criar.** Os gestos das páginas e o Markdown dos agentes passam a usá-los.

Voltar da segunda para a primeira é seguro. Voltar para antes da primeira não é, depois que alguém usou os formatos: a versão antiga recusa salvar a página ou perde o formato ao editar.

Tarefas mostram e preservam os formatos, mas não têm como criá-los pela tela.
