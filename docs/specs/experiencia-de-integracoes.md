# Integrações · da intenção à operação verificada

Detalha [INT-04](../PRD.md#int-04) e [INT-01](../PRD.md#int-01). Integração é ferramenta de trabalho; um canal externo recebe ou entrega mensagens. Não alterar as regras de canais por causa deste fluxo.

## A mesma consulta por três caminhos

| Entrada | O que a pessoa encontra |
| --- | --- |
| Organização → Integrações | Buscar pelo nome ou pela tarefa. Escolher a conta e conceder somente o acesso necessário ao agente. |
| Agente → Integrações | Ver operações permitidas. Reutilizar conexão da empresa somente quando o serviço e o responsável autorizarem. |
| Conversa | Ao pedir um resumo, revisar ferramenta, conta, agente, leitura e destino. Abrir autorização segura e voltar ao pedido sem digitar chaves ou códigos no chat. |

Em todos os caminhos, distinguir **conta conectada**, **agente autorizado** e **consulta comprovada**. Uma Skill não concede acesso. Exibir o resultado da leitura e referência verificável na conta correta, sem expor segredos. Se o serviço precisar de configuração técnica, encaminhar à implantação assistida sem marcar como conectado. No celular, preservar o pedido no retorno do consentimento e exigir revalidação se a pessoa trocou de organização.

## Ensaio antes de [P0.5](../PRD.md#prova-ensino)

Com adaptador sintético e contador de operações, exigir zero chamadas de trabalho após cancelamento, conta divergente, tentativa de escrever com permissão de leitura ou revogação durante delegação. Repetir a consulta permitida por cada entrada. Rejeitar retorno antigo ou repetido, reconciliar resultado incerto antes de tentar novamente. Revogar localmente mesmo com estado remoto incerto, avisar a pendência e provar que outro acesso independente continua. Reconectar não retoma ações antigas sem autorização.

Selecionar a primeira ferramenta pela operação real verificável. Comparar opção nativa, MCP, plugin, API e eventual intermediário por isolamento, dados enviados, finalidade, revogação, custo, manutenção e limites. Evitar cadastro duplicado e não exigir substituição das ferramentas existentes. Catálogo ampliado, contratação e novos envios externos ficam fora do ensaio.
