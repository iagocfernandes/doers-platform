# Organização do Work: contrato

O que fica em volta das páginas e das bases: home, favoritos, ordem, cópias, lixeira, busca e quem vê. O servidor é `backend/office_workspace_library.py`; as rotas ficam em `/api/agents/{id}/work/workspace/`.

## Regras

| Assunto | Regra |
| --- | --- |
| Home | Uma por empresa, vista por toda ela. Sem home escolhida, vale a página da raiz que já tem o nome da empresa (como "Nome" ou "Nome Workspace"); se não houver, nasce uma vazia com esse nome quando alguém que edita abre o Work. A home não vai para a lixeira |
| Favoritos | De cada pessoa, até 100 |
| Recentes | Ficam só no navegador da pessoa |
| Ordem livre | Uma por lugar (raiz, página, base ou visão), igual para todos. Item sem posição mantém a ordem de antes |
| Lixeira | **Só esconde: nada é apagado do banco.** O que está dentro vai junto e volta junto. O que já estava na lixeira continua lá quando o de cima volta. Página cuja página de cima não voltou fica na raiz. Registro e visão só voltam depois da base. Quem muda uma ligação não apaga o que ela tem na lixeira ou fechado para essa pessoa |
| Limites | Contam só o que está fora da lixeira, e valem para o que volta e para cópias |
| Duplicar | Copia o item e o que há dentro dele que a pessoa pode ver |
| Quem vê | Item restrito: quem pode editá-lo. Item que a empresa toda vê: quem o criou ou o responsável pela empresa. Vale para páginas e bases; o registro segue a base. A tela mostra antes quem ganha e quem perde. O que está dentro nunca fica mais aberto do que o de cima. Ao fechar uma página, as que estão dentro e são de outra pessoa saem dela e continuam como eram. A home, e o que está acima dela, não se fecha. |
| Busca | ⌘K acha por título e texto, em páginas, registros, bases e tarefas. O acesso é conferido antes de procurar: nem o título nem a quantidade do que a pessoa não vê aparecem |

Um cartão de conversa que aponta para algo na lixeira diz isso, no lugar de falhar.

## Banco e volta

Só há tabelas novas: `office_workspace_trash`, `_home`, `_order`, `_favorites` e `_library_requests`. Uma versão anterior as ignora: o que estava na lixeira aparece de novo, e a ordem livre some da tela, sem perda. Para os formatos das páginas, ver [até onde dá para voltar](formatos-de-pagina.md#até-onde-dá-para-voltar).
