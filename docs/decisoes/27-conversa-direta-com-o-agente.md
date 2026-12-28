# 27 · Conversa direta com o agente

27/12/2026 · **Desenho aprovado pelo titular a partir de um protótipo navegável.** Detalha a coluna "Conversas" da [decisão 26](26-conversas-e-canais.md). O titular quer usar o painel também para desenvolver com os agentes, então a conversa direta passa a se comportar como os assistentes que as pessoas já conhecem (Claude, ChatGPT).

## Ordem das entregas

| | Entrega | Situação |
| --- | --- | --- |
| 1 | Resposta aparecendo enquanto é escrita e passos claros do trabalho | Publicada no painel de teste em 28/12/2026; falta provar com um agente real |
| 2 | Escolher o esforço | Implementada; falta provar com um agente real |
| 2b | Orientar o agente durante o trabalho | Planejada |
| 3 | Painel de arquivos e código | Planejada |
| 4 | Continuar em outra conversa | Planejada |

O esforço é uma lista igual à do Claude, por pedido do titular: Baixo, Médio, Alto, Extra e Máximo.

## Modelo e esforço

- Ficam em um só menu, no campo de mensagem. O botão diz o que responde agora ("gpt-6.2-sol Alto").
- Valem para a conversa inteira, a partir da próxima mensagem. A configuração do agente não muda.
- "Padrão" marca o modelo e o nível que o próprio agente já usa, lidos da configuração dele no Hermes. Escolher o item marcado faz a conversa voltar a seguir o agente. O protótipo marcava "Médio" como recomendado; ficou o nível do agente, para não contradizer quem o configurou.
- Sem escolha, o painel não envia nada e o Hermes decide como sempre.
- São os níveis do Hermes (`low`, `medium`, `high`, `xhigh`, `max`), enviados em `model_options.reasoning`. Se um modelo não tiver o nível pedido, o Hermes usa o mais próximo que ele aceita.
- A gaveta do Escritório e o painel flutuante ainda não deixam trocar o esforço, mas dizem qual a conversa usa.
- Com pouco espaço ao lado do menu lateral, a lista de esforço abre no lugar da de modelos, como no celular.
- O nível fica preso a cada mensagem enviada: uma nova tentativa da mesma mensagem não muda de nível.

## Como fica a conversa

- A mensagem da pessoa fica à direita. A resposta ocupa toda a largura de leitura, sem moldura.
- Uma linha diz o que o agente faz agora ("Lendo site/contato.html", "Escrevendo", "Esperando você") e há quanto tempo. No fim, vira "Trabalhou por 1 min 12 s".
- Um toque nessa linha abre os passos: o que foi lido, editado e executado, o que não funcionou, os comentários do agente entre um passo e outro e os resumos de raciocínio que o Hermes entregar.
- Uma resposta interrompida mantém na tela o que já tinha sido escrito, enquanto a página estiver aberta.
- Quem lê mais acima não é puxado para baixo. Um botão leva ao fim.

## O que aparece e para quem

| Item | Regra |
| --- | --- |
| Quem vê os passos e o texto ao vivo | Só quem criou a conversa, conferido a cada leitura. Canais continuam só com o rótulo geral |
| Arquivos | Só as duas últimas partes do caminho, nunca o caminho do servidor |
| Comandos | Só a primeira linha, sem o caminho do servidor. Se o programa fala com um serviço (`curl`, `ssh`, `mysql` e outros) ou o comando parece levar senha, chave ou token, aparece só o nome do programa |
| Endereços | Sem o que vem depois de `?` ou `#`. Se o caminho parece uma chave ou é de webhook, só o domínio |
| Ferramentas conectadas (Notion, Gmail e outras) | Só o nome da ferramenta, nunca o conteúdo da consulta |
| O que parece senha, chave ou token nos outros passos | O detalhe não é mostrado |
| Comentários, raciocínio e texto ao vivo | Mesmo filtro da resposta salva, sem as pastas do servidor |
| Resultado de um passo | Só se funcionou ou não e quanto demorou |

## Como funciona por dentro

O Hermes já transmite esses acontecimentos em `/v1/runs/{id}/events`. O serviço do Escritório acompanha essa transmissão só enquanto alguém está com a conversa aberta, guarda os passos e mantém o texto parcial apenas na memória. O painel repassa à tela o que é novo. Não há mudança no Hermes nem nova permissão.

Se a transmissão cair ou ficar 20 segundos sem sinal, a tela tenta de novo e a leitura comum, a cada 3 segundos, continua funcionando. A resposta final é sempre a que o Hermes salvou, nunca a soma dos pedaços.

O filtro dos comandos reconhece formas conhecidas de segredo. Uma senha comum escrita solta, como em `script.sh minhasenha`, não tem como ser reconhecida e aparece para quem criou a conversa, que é a única pessoa que vê os passos.

Quem perde o acesso à empresa com a conversa aberta deixa de receber em até 45 segundos, quando a transmissão se encerra e o acesso é conferido de novo.

## O que precisa ser provado

- Um agente real escrevendo no painel de teste, passando pelo endereço público.
- Interromper uma resposta real no meio.
- Uma tarefa longa, com dezenas de passos.
