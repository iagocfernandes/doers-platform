# 26 · Conversas privadas e canais com tópicos

27/12/2026 · **Desenho aprovado pelo titular a partir de um protótipo navegável.** Substitui "convidar para a conversa" na entrega 4 da [decisão 25](25-experiencia-do-painel.md) e detalha [COL-01](../PRD.md#col-01) e [COL-02](../PRD.md#col-02). A primeira versão está no painel de teste da Doers desde a [décima sétima publicação](../operacao/janelas/p0-publicacao-doers.md#décima-sétima-publicação-27122026).

## Dois lugares

| | Conversas | Canais |
| --- | --- | --- |
| Para quê | Trabalhar sozinho com um agente | Trabalhar com a equipe e os agentes |
| Quem vê | Só quem criou, sempre | Todas as pessoas da empresa |
| Quem responde | O agente, em toda mensagem | Pessoas. O agente, só quando chamado com @ |
| Organização | Várias sessões por agente, em listas que recolhem | Cada publicação pode virar um tópico (thread) |

Uma conversa nunca ganha leitores: não há convite para dentro dela. O que é da equipe acontece no canal.

## Regras dos canais

| Assunto | Regra | Por quê |
| --- | --- | --- |
| De quem é o canal | Da empresa, na instalação do Hermes em que os agentes vivem | Quem tem acesso a esses agentes vê os mesmos canais |
| Quem vê | Toda pessoa ativa na empresa | Canal privado, só para convidados, vem depois |
| Quem escreve e cria canal | Dono e operador. Quem só lê na empresa só lê no canal | O papel na empresa continua valendo |
| Quem renomeia ou arquiva | Quem criou o canal ou o dono | Arquivar tira da lista sem apagar nada |
| Chamar um agente | Com @, a cada pedido. Dá para chamar mais de um | Sem @, os agentes ficam em silêncio |
| Dentro do tópico de um agente | Se a primeira mensagem do tópico chama um agente ou foi publicada por ele, o @ dele já vem visível no campo e pode ser retirado. O campo diz quem vai responder antes do envio | Responder ao relatório fica direto; falar só com colegas continua possível |
| Onde o agente responde | Sempre no tópico | O canal continua limpo |
| O que o painel entrega ao agente | Só o tópico em que ele foi chamado, até o limite de tamanho | Cada tópico é um assunto. Isso não isola a memória dele: veja o aviso abaixo |
| Permissão | A de quem chamou, conferida de novo ao iniciar o pedido | Ninguém ganha acesso por estar no tópico |
| Contas pessoais conectadas (Gmail, Agenda) | Não são usadas em canal nesta versão. Para isso, conversa privada | A resposta é pública, e o texto de um colega poderia levar o agente a ler a conta de quem o chamou |
| Autorizar uma ação do agente | Só quem chamou. Os outros veem que há uma autorização pendente, sem os detalhes | Ninguém autoriza em nome do outro |
| Interromper a resposta | Quem chamou ou o dono da empresa | Um pedido não fica preso quando quem chamou sai ou some. O dono interrompe, não autoriza no lugar |
| Remover uma publicação | Quem escreveu remove a sua; o dono remove qualquer uma, inclusive de agente | Fica a marca "Mensagem removida". Ela deixa de ir nos próximos pedidos, mas não apaga o que o agente já leu |
| Quem perde o acesso à empresa | Deixa de ler na próxima consulta, e o pedido que ainda não começou não começa. As mensagens da pessoa ficam | O histórico continua fazendo sentido |

## Avisos que continuam valendo

- **A memória do agente é da empresa.** O que ele aprende em um canal ou em uma conversa privada pode aparecer na resposta a um colega ([decisão 24](24-agente-da-empresa.md)). No Steve do app, a busca em conversas antigas pode trazer até um trecho literal. O canal repete o aviso.
- **Conexão feita direto no Hermes**, como o Notion do Steve do app, atende quem fala com o agente, também em canal. A resposta fica à vista da empresa.
- **O texto dos colegas chega ao agente como informação**, com o nome de quem escreveu. O pedido é o de quem chamou. Isso reduz o risco de um texto mudar o pedido, mas não o elimina; por isso as contas pessoais ficam fora.

## Arquivos e cartões

Em 28/12/2026 o titular pediu que o canal mostre o que a conversa privada já mostra, e mais: arquivos, tarefas, páginas e bases de dados do Espaço de trabalho do próprio painel. O desenho foi aprovado no mesmo dia, a partir de um [protótipo navegável](https://claude.ai/artifact/ChFMjzxdH176XBsKbUqTc7). O que tem página própria vira cartão e abre ao lado, sem sair do canal.

| | Entrega | Situação |
| --- | --- | --- |
| 1 | Arquivos de agentes, rotinas e pessoas no canal | [No painel de teste](../operacao/janelas/p0-publicacao-doers.md#vigésima-quarta-publicação-28122026); falta o teste do titular com o Steve real |
| 2a | Cartões de tarefa, página e base de dados do Espaço de trabalho, e links do Google como cartão, no canal e na conversa privada | [No painel de teste](../operacao/janelas/p0-publicacao-doers.md#vigésima-sexta-publicação-28122026). No teste do titular o cartão funcionou, mas o Steve recebeu só o endereço e parou no login |
| 2b | O agente lê o conteúdo dos cartões enviados na mensagem | [No painel de teste](../operacao/janelas/p0-publicacao-doers.md#vigésima-sétima-publicação-28122026). O titular testou e funcionou |
| 2b | O agente encontra e cria páginas e bases por conta própria, e responde com o cartão | [No painel de teste](../operacao/janelas/p0-publicacao-doers.md#vigésima-oitava-publicação-28122026), com o plugin 1.1.0. O titular testou e funcionou |
| 2c | "Enviar ao canal" a partir de uma conversa, com confirmação | [No painel de teste](../operacao/janelas/p0-publicacao-doers.md#trigésima-primeira-publicação-29122026), falta o teste do titular |
| 3 | Transformar uma mensagem em tarefa, com o caminho de volta, e avisar em Hoje o colega chamado com @ | Planejada |
| 4 | Perguntas com botões e gráficos | Planejada |

Canais privados ficam fora desta fila, mas precisam existir antes de alguém tratar salário, contrato ou cliente sensível em um canal.

**Regras dos cartões**

| Assunto | Regra | Por quê |
| --- | --- | --- |
| O que vira cartão | O link de uma tarefa, página ou base deste painel, ou de um arquivo do Google, sozinho na linha. No meio de uma frase, o link mostra o nome do item | Quem escreve não aprende nada novo, e o texto continua sendo texto |
| Como entra | Colando o link ou pelo botão "+", que busca pelo nome. Até 10 itens por mensagem | O "+" é o lugar que todos já conhecem |
| O que a mensagem guarda | Só o link. O cartão é lido na hora | O cartão mostra sempre o estado de agora, nunca uma cópia velha |
| Quem vê | O servidor confere o acesso de cada pessoa a cada leitura. Sem acesso, aparece "Página restrita", sem nome nem conteúdo | Um canal não pode abrir o que alguém fechou |
| O que o agente recebe | O conteúdo de cada item, junto da mensagem, como está na hora do envio. Na conversa direta, com o acesso de quem pediu; no canal, só o que toda a empresa pode ver. Arquivos de uma entrega vão só pelo nome | O agente trabalha sem abrir endereço nem pedir login, e a resposta no canal não conta o que é restrito |
| O que o agente faz sozinho | Procura, lê e cria páginas e bases, e acrescenta registros. Ainda não edita nem exclui | Criar não apaga o trabalho de ninguém. Editar por cima, sem histórico de versões, poderia apagar |
| Quem vê o que o agente cria | Na conversa direta, ele escolhe entre toda a empresa e só quem pediu, e conta à pessoa. No canal, sempre toda a empresa. Dentro de uma página restrita, continua restrito | O conteúdo pode vir de uma conta pessoal, e o acesso de um item não muda depois de criado |
| O que se faz ao lado | Concluir ou reabrir a tarefa e mudar a situação, escrever na página, mudar uma opção da base e abrir ou criar registros | Resolver sem sair da conversa |
| O que fica no Espaço de trabalho | Prazo, responsável, propriedades e visualizações | Ao lado fica só o conteúdo; a estrutura muda no lugar dela |
| Concluir uma tarefa sem resultado | Pede "O que foi realizado?" antes, como no Espaço de trabalho | A regra da tarefa é a mesma em todo lugar |
| Links do Google | Abrem no Google, em outra aba. O painel não lê o nome nem o conteúdo | O arquivo é de outro serviço, com as permissões dele |

**Regras de "Enviar ao canal"**

| Assunto | Regra | Por quê |
| --- | --- | --- |
| O que vai | Uma resposta do agente, inteira, com os arquivos e cartões dela. O pedido e o resto da conversa não vão | A conversa continua privada |
| Quem envia | Quem escreve em canal, e só respostas das próprias conversas. O painel diz ao servidor qual é a resposta, e o servidor a copia | O texto não pode ser trocado e atribuído ao agente |
| Antes de enviar | Abre ao lado com o que será enviado, a escolha do canal, quem vai ver e o aviso de item restrito. Nada sai sem confirmar. Se o canal escolhido for arquivado nesse meio-tempo, o painel fecha e avisa; ele não troca de canal sozinho | É a passagem do privado para a empresa. Vale também para uma resposta que usou Gmail ou Agenda: quem decide é a pessoa |
| Como aparece | Mensagem de quem enviou, com "Resposta de" e o nome do agente. Nenhum agente é acionado | Quem publica responde pela publicação |
| Arquivos | O canal recebe uma cópia, que conta no espaço de quem enviou | Remover de um lado não apaga do outro |
| Item restrito | O cartão segue a regra de sempre: "Página restrita" para quem não tem acesso. O que a resposta diz sobre ele vai no texto, e o painel avisa antes | O aviso não promete o que não acontece |
| Falha | O painel só diz que não foi enviada quando o servidor recusou. Sem essa certeza, pede para conferir o canal | Uma conexão perdida pode esconder um envio que deu certo |
| Remover | Como qualquer mensagem do canal. A conversa privada não muda | |

**Regras dos arquivos**

| Assunto | Regra | Por quê |
| --- | --- | --- |
| Quem abre | Todas as pessoas da empresa, inclusive quem só lê | O canal é de todos, e o painel do arquivo diz isso |
| Quem envia | Quem pode escrever no canal: botão, colar, arrastar ou gravar áudio. O texto é opcional | Igual à conversa privada |
| O que o agente recebe | Os arquivos do tópico que ele ainda não recebeu, começando pelos do pedido: até 10 arquivos e 40 MB por vez | Quem chama o agente depois não precisa enviar de novo |
| O que o agente entrega | Só o arquivo que a resposta cita como entrega, até 5 e 20 MB por vez. Aparece no tópico | A empresa inteira lê o canal: um rascunho deixado na pasta não pode aparecer |
| Rotina | Cada rotina tem uma pasta própria. Só o arquivo citado na resposta é publicado | A pasta é a mesma em todas as execuções; um rascunho ou um arquivo antigo não sai por engano |
| Teste de rotina | Diz os nomes dos arquivos que sairiam. Nada é guardado | O teste não publica |
| Remover a mensagem | O arquivo sai junto, e o painel apaga o conteúdo e as cópias que entregou aos agentes. O que um agente já leu, ou copiou para outro lugar, continua com ele | Remover precisa valer também para o anexo |
| Espaço | Conta no limite de quem enviou ou chamou. Na rotina, de quem a criou | Os limites atuais continuam valendo |
| Onde abre | Por cima do tópico, com abas só dos arquivos daquela mensagem. Voltar devolve o tópico como estava | A pessoa não perde o lugar |
| "Pedir mudança" | Volta ao tópico com o nome do arquivo escrito e o agente que o fez já chamado. Nada é enviado sozinho | O pedido chega a quem fez |

Um arquivo de canal só abre pelo endereço do canal, e um arquivo privado nunca abre por ele. Quem perde o acesso ao canal com um arquivo aberto deixa de vê-lo na leitura seguinte. Os arquivos que agentes entregaram em canais antes desta entrega continuam fechados, porque não há como saber quais eram rascunho; é só pedir de novo. Uma rotina criada antes desta entrega aprende a pasta quando o texto dela é editado.

## Rotinas

A rotina publica o resultado em um canal escolhido, e as pessoas respondem dentro dessa publicação. É a segunda entrega dos canais. O titular aprovou o desenho em 27/12/2026, a partir de um [protótipo navegável](https://claude.ai/artifact/8Kjp3PC4RwoEdAeABBR35T).

| Assunto | Regra | Por quê |
| --- | --- | --- |
| Onde ficam | Dentro do canal, em um botão no alto que abre a lista ao lado | O relatório e a rotina que o faz ficam no mesmo lugar |
| Quem cria e muda | Dono e operador. Os outros leem a rotina e respondem à publicação | Publicar para a empresa inteira é uma autorização |
| O que publica | Só a rotina criada em um canal. As que já existem no agente continuam como estão | Nenhum resultado antigo aparece para todos por engano |
| Testar antes | O agente faz o trabalho de verdade e só quem pediu lê o resultado. Nada é publicado, e a rotina de teste é apagada | A pessoa vê o texto antes de a equipe ver. Uma ação que o pedido mande fazer acontece também no teste |
| Sem novidade | Nada é publicado. A rotina mostra que trabalhou e não havia o que dizer | O silêncio é um recurso do Hermes, e o canal não enche |
| Falha | O canal não recebe nada. Só dono e operador veem o aviso, com "Tentar de novo" e sem detalhes técnicos | A equipe não lê erro como se fosse relatório |
| Publicar uma agora | Pede uma execução a mais e mantém o horário | A rotina precisa estar ligada |
| Desligar | Impede as próximas. A que já começou termina e publica | Interromper no meio é outra ação |
| Excluir a rotina | As publicações ficam | O histórico do canal continua |
| Canal arquivado | Não recebe publicação, e as rotinas dele são desligadas. Devolver o canal não as liga | Ninguém paga por relatório que ninguém lê |
| Quem criou saiu da empresa | A rotina continua | Ela é da empresa, como o agente |
| Contas pessoais conectadas (Gmail, Agenda) | Não entram em rotina | A publicação é de todos |

## Reunião

O tópico com dois ou mais agentes chamados substitui a reunião. Em 27/12/2026 o titular decidiu tirar Reuniões da tela:

- a lista de conversas deixa de ter abas, e o escritório 3D perde o botão, a mesa de reunião clicável e o aviso de abrir sala;
- não dá para iniciar nem continuar uma reunião pelo painel;
- as antigas não aparecem mais em nenhuma tela (o titular pediu no mesmo dia, depois de ver a seção "Reuniões antigas"). Quem lê as conversas descarta as reuniões na chegada (`dist/conversations-source.js`), e o endereço antigo de uma reunião responde que ela não está disponível. Os dados continuam no servidor até o titular confirmar a exclusão definitiva;
- nada foi apagado. O servidor ainda aceita a operação antiga; retirá-la é outra entrega.

O que a reunião fazia e o canal não faz: juntar as contribuições em um documento único. No canal, a pessoa pede a um dos agentes para resumir o tópico.

## Por que não usar as salas do Hermes

O Hermes tem salas de grupo próprias. Em 27/12/2026 elas foram testadas em uma cópia isolada do código que atende o painel de teste, sem agente nem dado real:

| O canal precisa | A sala do Hermes |
| --- | --- |
| Funcionar com um agente só | Recusa: exige de dois a seis |
| Silêncio quando ninguém chama um agente | Uma mensagem sem @ já aciona um agente |
| Saber quem está falando | Entrega toda mensagem humana ao agente como `User (user)`, sem o nome |
| Usar a permissão e a conta de quem chamou | Tem um único responsável humano |

As duas primeiras linhas foram executadas; as duas últimas foram lidas no código. As salas foram feitas para uma pessoa coordenar vários agentes. O painel guarda o canal, que é a parte multiplayer, e cada agente continua respondendo por uma sessão normal do Hermes, sem alteração no Hermes. Se as salas passarem a aceitar várias pessoas, vale reavaliar.

## Como funciona por dentro

- O serviço do Escritório ganha tabelas próprias para canais e publicações. Cada publicação guarda o autor e, se for resposta, o tópico.
- Chamar um agente abre, por dentro, uma sessão **daquela pessoa com aquele agente naquele tópico**. Assim, a conferência de acesso e a autorização usam o caminho que já existe, no nome de quem chamou. A interrupção pelo dono é um caminho novo.
- Essa sessão tem um tipo próprio, `channel`. Ela não entra na lista, nos contadores nem no limite de conversas privadas, e não aceita mensagem direta: só o canal escreve nela. As ferramentas de Gmail e Agenda já recusam qualquer tipo que não seja conversa privada.
- A cada chamada, o painel envia as mensagens do tópico que aquela sessão ainda não recebeu, com o nome de quem escreveu.
- O canal é conferido pela empresa e pela instalação. O papel da pessoa é consultado a cada pedido, como nas demais rotas.
- A rotina é a do próprio Hermes, criada e disparada por ele. O painel lê o resultado que o Hermes já guarda em cada execução e publica uma vez. Não há mudança no Hermes, plugin de entrega nem destino externo. Se o painel ficar fora, publica quando voltar, até cinco execuções por rotina a cada leitura.
- Se o agente criar a rotina e a resposta dele se perder no caminho, repetir o mesmo pedido a recupera. Quem desistir nesse instante deixa a rotina na tela do agente, sem publicar em canal.
- As conversas atuais e o Supabase não mudam.

## Primeira versão

Canais abertos, tópicos, chamar um ou mais agentes, parar, autorizar e remover mensagem, só com texto. A segunda entrega acrescentou as rotinas; a terceira, os arquivos. A ordem do que vem depois está em [Arquivos e cartões](#arquivos-e-cartões). Editar mensagem e usar conta conectada, com prévia só para quem pediu, continuam sem data. Conversa privada entre duas pessoas não está planejada.

## O que precisa ser provado

- Pessoa de outra empresa, ou que perdeu o acesso, não lê o canal nem com o endereço.
- Mensagem sem @ não aciona nenhum agente.
- Um pedido usa a permissão de quem chamou, e as contas pessoais conectadas (Gmail, Agenda) não respondem em canal.
- O pedido de quem saiu da empresa pode ser interrompido pelo dono e não ocupa a fila para sempre.
- Só quem chamou vê os detalhes da autorização e decide.
- Reenviar por falha de rede não duplica a mensagem nem o pedido.
- A lista e o conteúdo das conversas privadas continuam só de quem criou.
- Um relatório chega ao canal certo uma vez, inteiro e pelo agente certo; silêncio, falha e teste não chegam. O arquivo citado abre para outra pessoa da empresa. `scripts/native-channel-routines-smoke.py` confere isso no agendador real do Hermes, com modelo falso.
- Um arquivo real do Steve, da conversa e de uma rotina, aberto no canal por uma segunda conta.
- Uso real com duas contas da Doers no painel de teste.
