# 26 · Conversas privadas e canais com tópicos

27/12/2026 · **Desenho aprovado pelo titular a partir de um protótipo navegável.** Substitui "convidar para a conversa" na entrega 4 da [decisão 25](25-experiencia-do-painel.md) e detalha [COL-01](../PRD.md#col-01) e [COL-02](../PRD.md#col-02). Nada foi publicado.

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
| Quem vê | Toda pessoa ativa na empresa | Canal privado, só para convidados, vem depois |
| Quem escreve e cria canal | Dono e operador. Quem só lê na empresa só lê no canal | O papel na empresa continua valendo |
| Quem renomeia ou arquiva | Quem criou o canal ou o dono | Arquivar tira da lista sem apagar nada |
| Chamar um agente | Com @, a cada pedido. Dá para chamar mais de um | Sem @, os agentes ficam em silêncio |
| Dentro do tópico de um agente | O @ dele já vem preenchido e pode ser retirado antes de enviar | Responder ao relatório fica direto; falar só com colegas continua possível |
| Onde o agente responde | Sempre no tópico | O canal continua limpo |
| O que o agente lê | O tópico em que foi chamado, até o limite de tamanho. Nada de outros tópicos nem de conversas privadas | Cada tópico é um assunto |
| Permissão e conta conectada (Gmail, Agenda) | As de quem chamou. A resposta aparece para todos | É a regra da [decisão 24](24-agente-da-empresa.md) |
| Autorizar uma ação do agente | Só quem chamou. Os outros veem que há uma autorização pendente, sem os detalhes | Ninguém autoriza em nome do outro |
| Interromper a resposta | Só quem chamou, nesta versão | Usa o controle que já existe |
| Quem perde o acesso à empresa | Deixa de ler na hora. As mensagens da pessoa ficam | O histórico continua fazendo sentido |

## Rotinas

A rotina publica o resultado em um canal escolhido, e as pessoas respondem dentro dessa publicação. Só rotina autorizada publica. É a segunda entrega dos canais.

## Reunião

O tópico com dois ou mais agentes chamados substitui a reunião. O botão de nova reunião só sai quando os canais estiverem em uso; as reuniões antigas continuam legíveis.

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
- Chamar um agente abre, por dentro, uma sessão **daquela pessoa com aquele agente naquele tópico**. Ela não aparece na lista de conversas. Por isso, a conferência de acesso, a conta conectada e a autorização usam o caminho que já existe, sempre no nome de quem chamou.
- O que uma ferramenta trouxe da conta de uma pessoa fica na sessão dela. Os outros, e o agente quando chamado por outra pessoa, só recebem o que apareceu no tópico.
- As conversas atuais e o Supabase não mudam.

## Primeira versão

Canais abertos, tópicos, chamar um ou mais agentes, parar e autorizar. Ficam para depois, nesta ordem: rotinas publicando no canal, arquivos, canais privados, aviso de menção a uma pessoa, criar tarefas a partir do tópico, editar ou apagar mensagem. Conversa privada entre duas pessoas não está planejada.

## O que precisa ser provado

- Pessoa de outra empresa, ou que perdeu o acesso, não lê o canal nem com o endereço.
- Mensagem sem @ não aciona nenhum agente.
- Um pedido nunca usa a permissão nem a conta conectada de outra pessoa do tópico.
- Só quem chamou vê os detalhes da autorização e decide.
- Reenviar por falha de rede não duplica a mensagem nem o pedido.
- A lista e o conteúdo das conversas privadas continuam só de quem criou.
- Uso real com duas contas da Doers no painel de teste.
