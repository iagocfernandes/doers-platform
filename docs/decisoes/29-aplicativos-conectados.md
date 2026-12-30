# 29 · O agente usa qualquer aplicativo conectado

29/12/2026 · Pedido do titular: uma biblioteca grande de aplicativos e acesso integral às ferramentas, sem liberar e testar
uma integração por vez. Atende [INT-01](../PRD.md#int-01), [INT-02](../PRD.md#int-02) e [INT-04](../PRD.md#int-04).

## Decisão

Um mecanismo só, para todos os aplicativos do catálogo do Composio. A pessoa conecta em Integrações. O agente procura a ação e
executa, no painel e no WhatsApp do titular, pela ferramenta `doers_aplicativos`. Um aplicativo novo não pede código.

| Pedido | O que acontece |
| --- | --- |
| Ler, criar e editar | Na hora |
| Conversa interna, como Slack e Teams | Na hora |
| Apagar | Espera o "sim" |
| Movimentar dinheiro | Espera o "sim" |
| Enviar para fora: e-mail, SMS, publicação, convite | Espera o "sim". Rascunho não espera |
| Compartilhar, dar permissão, criar chave de acesso | Espera o "sim" |
| Ação que o aplicativo não classificou | Espera o "sim" |

## Caminho

`doers_aplicativos` (plugin) → painel ou relay do WhatsApp → serviço de integrações → Composio.

- **Quem é a pessoa** vem do painel ou da mensagem comprovada do WhatsApp, nunca do agente. Vale só a conta que ela mesma conectou
  àquele agente e perfil. Canais, grupos, rotinas e agentes ajudantes continuam sem as contas pessoais.
- **A chave do Composio** fica no serviço. O agente não a recebe.
- **As contas já conectadas** usam o mesmo caminho de execução das consultas atuais.
- **A busca** usa a sessão do Composio com as contas da pessoa fixadas, sem ambiente de código e sem links de conexão. Se ela
  falhar, usa a lista do catálogo.

Código: [`connected_actions.py`](../../backend/connected_actions.py) busca, executa e registra;
[`connected_action_risk.py`](../../backend/connected_action_risk.py) decide o que espera e escreve a pergunta.

## Como funciona o "sim"

1. O agente pede uma ação que espera. O serviço guarda o pedido e escreve a pergunta com os dados reais, mais um código.
2. O plugin não mostra a pergunta nem o código ao agente. Ele os põe no fim da resposta, pelo gancho nativo `transform_llm_output`.
3. A pessoa responde. O serviço confere a mensagem dela: só um "sim" simples vale. "Sim, mas muda o assunto" é um pedido novo.
4. O serviço executa exatamente o que foi mostrado: mesma ação, versão, conta e dados.

O "sim" vale para o que apareceu na resposta logo antes dele, na mesma conversa, por até 24 horas. No painel, só vale se a pergunta inteira
tiver aparecido, não apenas o código. Um pedido
novo toma o lugar do anterior que ficou sem resposta. Rascunho não é enviado direto: o agente usa a ação de envio completa, para a pessoa ver o
que sai. A aprovação nativa do Hermes não serve
aqui: ela some com `approvals.mode: off` e, no modo inteligente, quem responde pode ser outro modelo. O que conta é o texto que o painel mostra, não o que está guardado. Uma resposta longa demais perde o meio, nunca a pergunta.

## Registro

A tabela `connected_action_log` guarda cada ação: pessoa, conversa, aplicativo, ação, horário e resultado (feita, recusada ou sem resposta).
Os dados do pedido saem quando a ação termina, o resultado sai em um dia e a linha sai em 90 dias. O que foi lido não é guardado.
A mesma mudança pedida duas vezes na mesma mensagem acontece uma vez. Sem uma resposta clara do aplicativo, o agente diz que não sabe
e não repete.

## O que foi comprovado

- Regra do "sim" passada nas 15.246 ações públicas de 80 aplicativos, em 29/12/2026: 76% acontecem na hora. Casos reais viraram teste.
- Painel e WhatsApp com o Hermes 0.23.1 e 1.0.8 de verdade e modelo, contas e WhatsApp falsos: `scripts/native-doers-plugin-smoke.py`.
- As revisões independentes acharam defeitos em quatro rodadas; os confirmados foram corrigidos e viraram teste.
- Um servidor que mande a resposta a conta-gotas não passa mais do limite de tempo: a conexão é encerrada na hora marcada, provado também com
  conexão criptografada. Sem resposta, o agente não repete a ação e diz para conferir no aplicativo se ela foi feita.
- No servidor, em 30/12/2026, com as contas reais do titular: busca com a chave da Doers em 0,9 a 2,4 s e leitura de e-mail em 0,8 a 1,7 s,
  pelas portas do painel e do WhatsApp.
- **Falta comprovar** com contas reais: um pedido completo ao agente, uma ação que espera o "sim" e as permissões dos outros aplicativos conectados.

## Limites conhecidos

- A marcação de cada ação vem do Composio e pode errar. Por isso o nome e os dados também contam, e o desconhecido espera.
- Quem tem terminal no agente alcança o soquete local do serviço, como já alcançava as consultas. Isso não muda aqui.
- Slack e Teams contam como conversa interna, mesmo em canais com convidados de fora.
- Em algumas ações, como disparar uma campanha, o aplicativo recebe só um código. A pergunta avisa que o conteúdo não aparece ali.
- Mover um e-mail do Outlook para a lixeira pelo código interno da pasta não é reconhecido como apagar.
- Um campo com senha ou chave não é mostrado na pergunta, que avisa isso. A pessoa decide sabendo.
- Áudio não vale como "sim": a pessoa precisa escrever.

## Publicar e voltar

Trocar nesta ordem: serviço de integrações, serviço de configurações, painel e Office, relay do WhatsApp e, por último, o plugin dos agentes
(`deploy/ops/plugin-doers.py`). Com só uma parte trocada, a ferramenta nova responde que não está disponível e o resto segue igual.
Para voltar, a ordem é a inversa. As tabelas novas podem ficar no banco. `doers_consultas` continua até a próxima versão do plugin.
