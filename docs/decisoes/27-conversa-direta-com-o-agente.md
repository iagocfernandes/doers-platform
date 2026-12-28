# 27 · Conversa direta com o agente

27/12/2026 · **Desenho aprovado pelo titular a partir de um protótipo navegável.** Detalha a coluna "Conversas" da [decisão 26](26-conversas-e-canais.md). O titular quer usar o painel também para desenvolver com os agentes, então a conversa direta passa a se comportar como os assistentes que as pessoas já conhecem (Claude, ChatGPT).

## Ordem das entregas

| | Entrega | Situação |
| --- | --- | --- |
| 1 | Resposta aparecendo enquanto é escrita e passos claros do trabalho | Publicada no painel de teste em 28/12/2026 e usada pelo titular com o Steve |
| 2 | Escolher o esforço | Publicada em 28/12/2026 e aprovada pelo titular com o Steve |
| 2b | Orientar o agente durante o trabalho | Publicada em 28/12/2026 e aprovada pelo titular com o Steve |
| 3 | Arquivos ao lado da conversa, e aba lateral que amplia (vale também para o tópico dos canais) | Protótipo pronto, espera aprovação |
| 4 | Mudanças de código ao lado da conversa | Planejada |
| 5 | Continuar em outra conversa | Planejada |
| Aplicativo | Navegador embutido, no aplicativo da Doers para computador | Futuro, decidido pelo titular em 28/12/2026 |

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

## Orientar durante o trabalho

- Enquanto o agente trabalha, o campo de mensagem vira "Oriente Steve enquanto trabalha". Vazio, o botão para a execução; com texto, envia a orientação.
- A orientação aparece antes da resposta, com "Orientação enviada durante o trabalho". Quando o Hermes a aceita, os passos mostram "Recebeu sua orientação".
- Usa o recurso nativo do Hermes (`/v1/runs/{id}/steer`), igual na versão em uso (0.23.1) e na 1.0.8.
- **Se chega entre dois passos,** o agente a lê junto com o resultado do próximo passo e segue no mesmo trabalho.
- **Se chega com a resposta já a caminho,** o próprio Hermes a responde em seguida, na mesma execução. O painel guarda as duas respostas, com a orientação entre elas. O Hermes só informa a última, então a primeira é lida do histórico da sessão. Se esse histórico não responder em 8 segundos, fica só a última. O mesmo pode acontecer se o Hermes resumir uma conversa muito longa nesse meio-tempo.
- **Se a primeira resposta criou uma tarefa ou entregou um trabalho,** é ela que vale como resultado, mesmo com um "de nada" depois. Se as duas pedirem um registro, vale o último, e a primeira avisa na conversa que o dela não foi feito.
- **Parar depois de orientar:** na 0.23.1 o Hermes para a resposta e ainda começa a responder à orientação. O painel repete o pedido de parar até ele encerrar. A 1.0.8 já corrige isso.
- Se o agente não puder receber (acabou de terminar, espera uma autorização ou está parando), o texto continua no campo.
- Só texto: arquivos esperam a próxima mensagem. Até 20 orientações por resposta. Pela leitura do código da 0.23.1, depois de três orientações tardias seguidas o Hermes encerra a execução, e a quarta pode ficar sem resposta; não foi testado.
- Com texto no campo, o botão envia; para parar, é preciso esvaziar o campo.
- Vale na conversa com um agente ativo. Canais ficam como estão.

## Arquivos (proposta)

Hoje o agente já entrega até 5 arquivos por resposta, de até 20 MB: PDF, Word, Excel, PowerPoint, imagem, áudio e texto. Imagem e texto abrem ao lado; PDF, Word, Excel e PowerPoint só podem ser baixados. Um arquivo de tipo não aceito, ou grande demais, some sem aviso. Nos canais, arquivo ainda não abre.

- Imagem aparece na própria conversa. Os outros viram um cartão com nome e tipo.
- Um toque abre ao lado: PDF, Word, planilha, imagem e texto, sem baixar. "Baixar" continua à mão.
- "Pedir mudança" volta ao campo de mensagem com o nome do arquivo já escrito.
- Um botão reúne os arquivos da conversa.
- O que não puder ser entregue é avisado na conversa, com o motivo.

## Aba lateral (proposta)

Uma regra só para tópico e arquivo, pedida pelo titular para o tópico dos canais: arrastar a divisória muda a largura, que fica guardada naquele navegador; um botão amplia para a área toda e volta. A lista de conversas continua à vista. Esc volta ao tamanho anterior. No celular, a aba já ocupa a tela.

## Navegador (decidido em 28/12/2026)

São duas coisas separadas.

**O navegador do agente** é o do próprio Hermes, no servidor. O agente o usa quando falta uma integração ou quando a página exige clicar e preencher. Já funciona assim com o Steve, e o painel não cria nada em volta: a conversa mostra o uso nos passos do trabalho. O Hermes fecha sozinho o navegador que ele mesmo abre e fica parado.

**O navegador da pessoa,** como o que existe nos aplicativos Claude e ChatGPT, fica só no futuro aplicativo da Doers para computador. Roda na máquina de quem usa e não gasta memória do servidor.

- Pelo navegador comum ou pelo celular, a pessoa usa o painel inteiro, menos esse navegador embutido.
- O aplicativo abre o mesmo painel. Conta, conversas, canais e arquivos são os mesmos; ele só acrescenta o que depende do computador.
- Um site não consegue fazer isso: em 28/12/2026, Google, Notion, GitHub, WhatsApp e Instagram recusavam abrir dentro de outra página.
- Primeira versão do aplicativo: a pessoa navega e manda ao agente a página ou um trecho marcado. O agente controlar o navegador da pessoa exige uma ligação segura entre o servidor e o computador dela, e só existe com o aplicativo aberto; fica para depois.

**Fora do plano:** um navegador completo no painel, com abas e endereço, rodando no servidor. Foi recusado pela memória e pela complexidade.

**Quando um site pede login ao agente,** a pessoa pode assumir a [tela do Steve no Escritório](../specs/office-computer-pilot.md), que continua como está.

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
| Comandos | Só a primeira linha, sem o caminho do servidor. Se o comando é longo demais para conferir inteiro, se o programa fala com um serviço (`curl`, `ssh`, `mysql` e outros) ou o comando parece levar senha, chave ou token, aparece só o nome do programa |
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

- Orientar o Steve com a resposta já a caminho.
- Interromper uma resposta real no meio.
- Uma tarefa longa, com dezenas de passos.
