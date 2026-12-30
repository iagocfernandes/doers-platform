# 27 · Conversa direta com o agente

27/12/2026 · **Desenho aprovado pelo titular a partir de um protótipo navegável.** Detalha a coluna "Conversas" da [decisão 26](26-conversas-e-canais.md). O titular quer usar o painel também para desenvolver com os agentes, então a conversa direta passa a se comportar como os assistentes que as pessoas já conhecem (Claude, ChatGPT).

## Ordem das entregas

| | Entrega | Situação |
| --- | --- | --- |
| 1 | Resposta aparecendo enquanto é escrita e passos claros do trabalho | Publicada no painel de teste em 28/12/2026 e usada pelo titular com o Steve |
| 2 | Escolher o esforço | Publicada em 28/12/2026 e aprovada pelo titular com o Steve |
| 2b | Orientar o agente durante o trabalho | Publicada em 28/12/2026 e aprovada pelo titular com o Steve |
| 3 | Arquivos ao lado da conversa, e aba lateral que amplia (vale também para o tópico dos canais) | Publicada em 28/12/2026. O titular viu com o Steve a imagem na conversa e o PDF aberto ao lado. Falta confirmar Word e planilha |
| 3b | Arquivar e excluir conversas | Pedida pelo titular em 28/12/2026; [no painel de teste](../operacao/janelas/p0-publicacao-doers.md#vigésima-quinta-publicação-28122026), falta o teste do titular |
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

## Arquivos

O agente entrega até 5 arquivos por resposta, somando até 20 MB: PDF, Word, Excel, PowerPoint, imagem, áudio e texto.

- Imagem aparece na própria conversa. Os outros viram um cartão com nome e tipo. Áudio continua com o seu tocador.
- Um toque abre ao lado, sem baixar. "Baixar" continua à mão. Os outros arquivos da conversa ficam em abas.
- O botão "Arquivos desta conversa", no alto, só existe quando há algum arquivo.
- "Pedir mudança" volta ao campo de mensagem com o nome do arquivo já escrito. Nada é enviado sozinho.
- O que o agente citou como entrega e não chegou é avisado na conversa, com o motivo e o que pedir. O citado tem prioridade: um rascunho não toma o lugar da entrega, nem vira aviso.
- O pedido ao agente passou a dizer os formatos e os limites aceitos, para ele já entregar certo.

| Tipo | Como abre |
| --- | --- |
| PDF | Páginas iguais às do arquivo, com texto que dá para selecionar. Até 1.000 páginas |
| Word | Leitura simplificada: títulos, listas, tabelas, links e imagens. Margens, páginas e gráficos só no arquivo baixado |
| Planilha e CSV | Grade com as abas visíveis, números e datas no formato brasileiro. Até 500 linhas e 50 colunas por aba, com aviso quando há mais; uma planilha grande abre pelo começo. Textos muito longos aparecem cortados. Gráficos só no arquivo baixado |
| Imagem e texto | Como antes |
| PowerPoint | Ainda não abre; só baixa |

**Segurança.** Tudo é lido no navegador da pessoa; nenhum arquivo vai para outro serviço. Nada dentro de um arquivo é executado: o texto é tratado como texto, links só abrem em `http`, `https` e e-mail, e imagens de fora do arquivo não são buscadas. A leitura de Word e planilha tem um teto de trabalho, além do limite de tamanho: um arquivo pequeno feito para crescer ao ser lido é cortado, com aviso, ou recusado.

**Leitor de PDF.** É o [pdf.js](https://github.com/mozilla/pdf.js), da Mozilla (Apache 2.0), com versão fixa e servido pelo próprio painel em `dist/vendor/pdf/`. Só é carregado quando alguém abre um PDF. Usar o leitor do navegador foi descartado: ele não funciona igual no celular e exigiria afrouxar a proteção com que o painel entrega arquivos. Word e planilha usam um leitor próprio e pequeno (`dist/office-files.js`), para não trazer uma dependência grande só para mostrar.

**Fica de fora por ora:** PowerPoint e editar o arquivo no painel.

**Espaço.** O limite continua em 100 MB por pessoa e 1 GB por empresa, sem limpeza automática. Quando acaba, a conversa avisa. Se as entregas crescerem, será preciso decidir como liberar espaço.

Nos canais, os arquivos seguem as regras da [decisão 26](26-conversas-e-canais.md#arquivos-e-cartões).

## Arquivar e excluir

Pedido do titular em 28/12/2026. O primeiro desenho tinha moldura e botão em toda linha; ele pediu algo mais limpo. A lista fica como era, e as opções só aparecem para quem procura.

- **Com mouse ou teclado,** três pontinhos aparecem no lugar da hora, só na linha apontada. **No celular,** é segurar a linha. As mesmas ações ficam em "Sobre a conversa".
- **Arquivar** tira a conversa da lista na hora, com "Desfazer". Ela vai para "Arquivadas", uma linha fechada no fim da lista. Tudo continua legível, e escrever nela a traz de volta.
- **Excluir** pergunta antes, porque não tem volta. Apaga as mensagens, os arquivos e as cópias entregues ao agente, e pede ao Hermes que apague a sessão dele.
- **O que continua depois de excluir:** as tarefas criadas, com a entrega e os arquivos dela, e o que o agente aprendeu. A tarefa deixa de ter o link para a conversa. O texto do pedido é apagado.
- Só quem criou a conversa faz isso. Com o agente trabalhando, é preciso parar antes.
- O limite é de 100 conversas por pessoa na lista. Arquivadas e excluídas não contam.

**Arquivar é só do painel.** O Hermes também arquiva sessões, mas elas somem da busca do próprio agente. Aqui, arquivar arruma a lista da pessoa e não muda o que o agente lembra.

**Excluir com o Hermes parado.** O painel apaga a parte dele na hora, avisa que a cópia do agente sai depois e repete o pedido até o Hermes confirmar. Só vale como apagada a sessão que o Hermes diz não ter.

**O que excluir não alcança:** cópias de segurança já feitas do servidor, e o que o agente já escreveu fora da conversa, como memória, arquivos de trabalho dele e serviços conectados. No arquivo do banco, o texto apagado pode levar um tempo até ser sobrescrito.

**Se for preciso voltar à versão anterior do painel,** as arquivadas reaparecem na lista e uma excluída aparece vazia e sem título. Nada do que foi apagado volta.

## Tarefa na conversa

Decidido pelo titular em 30/12/2026, a partir de um protótipo. Publicado no painel de teste na [38ª publicação](../operacao/janelas/p0-publicacao-doers.md).

Uma tarefa criada ou entregue na conversa ocupa **uma linha**: nome, situação, responsável e só os botões que servem agora.

| Situação | Botões |
|---|---|
| Por começar | Executar agora, Agendar |
| Agendada | Executar agora, Mudar horário, Cancelar |
| Em andamento | Acompanhar, Cancelar |
| Precisa da sua decisão | Ver pedido, Cancelar |
| Entrega pronta para revisar | Ver entrega, Aprovar, Pedir ajuste |
| Aprovada | Ver entrega |
| Falhou | Tentar de novo, Ver o que houve |

- Uma tarefa com entrega nunca oferece "Executar agora": isso refaria tudo. Quem quer mudar algo usa **Pedir ajuste**, e o agente parte da entrega que já fez.
- **Aprovar** conclui a tarefa também no Work.
- A linha fica no ponto da conversa em que a entrega chegou. O que falhou ou espera uma decisão fica no fim, até ser resolvido.
- Briefing, prazo, etapas e entrega abrem ao lado. No Office e no assistente do painel, sem espaço ao lado, abrem embaixo da linha.
- Editar o texto da tarefa é no Work, a um toque no topo do painel ao lado.
- Tentar de novo um ajuste que falhou repete o mesmo pedido de ajuste, e não a tarefa inteira.
- Só dá para aprovar a versão que está na tela. Se outra chega com a entrega aberta, os botões esperam a leitura dela.
- Um pedido sem resposta do servidor é repetido como o mesmo pedido. Até lá, o texto dele não muda.

O código fica em `dist/chat-work-actions.js` (a linha), `dist/task-work.js` (situações, etapas e entrega) e `dist/work-beside.js` (o painel ao lado). O resumo da entrega vem em `backend/office_work_deliveries.py`.

## Aba lateral

Uma regra só para arquivo, tópico e rotinas do canal, pedida pelo titular para o tópico: arrastar a divisória muda a largura, que fica guardada naquele navegador; dois cliques voltam ao normal; as setas do teclado fazem o mesmo. Um botão amplia para a área toda e volta. A lista de conversas continua à vista. Esc primeiro desfaz a ampliação e depois fecha.

Com o tópico ampliado, o que chega ao canal continua como novidade até a pessoa voltar a ele. Sem espaço para duas colunas, como no celular, a aba ocupa a tela e não há o que ampliar.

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
- Um PDF, um Word e uma planilha reais feitos pelo Steve, e um arquivo recusado de verdade.
- Os arquivos em um celular físico e no Safari.
- Arquivar e excluir uma conversa real com o Steve, e segurar a linha em um celular físico.
