# 25 · Experiência do painel

26/12/2026 · Decidido pelo titular depois de comparar três direções em um protótipo navegável.

## O que ficou decidido

1. **A base é Conversas.** O painel gira em torno de falar com os agentes, com a lista sempre à mão. "Hoje" fica no topo do menu e é a primeira tela. O Escritório continua inteiro, como um item do menu.
2. **Uma conversa é só de quem a criou.** Em 27/12/2026 o titular trocou o convite para dentro da conversa por canais da equipe com tópicos ([decisão 26](26-conversas-e-canais.md)). A conversa privada segue a [decisão 24](24-agente-da-empresa.md).
3. **O padrão é o de um bom aplicativo da Apple.** O [guia de interface](../specs/guia-de-interface.md) transforma isso em critérios que dá para conferir.

## Nomes do menu

Em 29/12/2026 o titular decidiu usar nomes em inglês nas áreas do painel. Só os nomes mudam: botões, avisos e textos das telas continuam em português, e os endereços são os mesmos.

| Antes | Agora |
| --- | --- |
| Hoje | Home |
| Conversas | Chat |
| Espaço de trabalho | Work |
| Agentes | Agents |
| Escritório | Office |
| Visão geral | Overview |
| Rotinas | Routines |
| Processos | Skills |
| Conhecimento | Knowledge |
| Integrações | Integrations |
| Canais do agente, como o WhatsApp | Messaging |
| Canais da equipe, dentro do Chat | Channels |

- Work, Agents, Office e Skills foram escolhidos pelo titular. Os demais são recomendação, apresentada a ele sem objeção.
- "Processo" vira "skill" também nas frases, porque é o nome que o Hermes usa.
- Home fica com o ícone da casa. Office ganha o de um prédio.
- Os registros anteriores a esta data mantêm os nomes antigos. A ferramenta do agente continua se chamando `doers_espaco_de_trabalho`, e as instruções ao agente citam os dois nomes. As mensagens do plugin ainda dizem "Integrações" até a próxima atualização dele.

## Ordem das entregas

| Entrega | O que a pessoa ganha | Estado |
| --- | --- | --- |
| 1 · Menu e Conversas | Uma tela própria para conversar, no computador e no celular, com o mesmo menu em toda parte | [No painel de teste](../operacao/janelas/p0-publicacao-doers.md#décima-quarta-publicação-27122026); em uso pelo titular |
| 2 · Hoje | Abrir o painel e ver o que precisa dela | [No painel de teste](../operacao/janelas/p0-publicacao-doers.md#décima-quinta-publicação-27122026); falta o teste do titular |
| 3 · Primeiro acesso | Quem aceita um convite entende onde está e fala com um agente em poucos minutos | [No painel de teste](../operacao/janelas/p0-publicacao-doers.md#décima-sexta-publicação-27122026); falta a prova com um convite real |
| 4 · Conversas e canais | Várias conversas privadas por agente e canais da equipe com tópicos | [No painel de teste](../operacao/janelas/p0-publicacao-doers.md#décima-sétima-publicação-27122026), com as [regras aprovadas](26-conversas-e-canais.md); falta a prova com duas pessoas |

As demais telas (Espaço de trabalho, Agentes, Integrações, erros) entram depois, uma por vez, seguindo o guia.

## O que muda na entrega 1

- `#conversations` deixa de abrir o Escritório com uma gaveta e passa a ser uma tela. Cada conversa tem endereço (`#conversations/<id>`), que só abre para quem já tem acesso: quem confere é o servidor.
- O componente de conversa é o mesmo do Escritório, com outra apresentação. Envio, interrupção, aprovação, anexos, reuniões e documentos não foram reescritos.
- A escolha do modelo saiu do topo e, desde 27/12/2026, fica no campo de mensagem, a pedido do titular. O modelo da última resposta aparece em "Sobre a conversa", uma vez, e não embaixo de cada mensagem.
- No computador, a lista de conversas pode ser recolhida, com o menu aberto ou recolhido, para sobrar só a conversa. O botão fica ao lado de Nova conversa; o que a traz de volta, no topo da conversa. A escolha fica guardada no navegador. ⌘K também a reabre, para buscar. Pedido do titular em 26/12/2026.
- No celular, uma barra embaixo leva a Conversas, Trabalho e Agentes. O botão Menu abre o restante.
- Nada muda no Hermes, no servidor, no banco nem nos agentes.

## Limites conhecidos

- O ponto laranja marca decisão pendente e resultado de reunião por revisar. O painel não registra se uma resposta comum foi lida, então não marca isso.
- A lista fica agrupada por agente. Cada um pode ser recolhido, e a escolha fica guardada no navegador; a conversa aberta continua à vista, e uma conversa escondida que precisa de decisão marca o nome do agente. Aparecem as cinco mais recentes de cada um, com "Ver mais". Pedido do titular em 27/12/2026; substitui o filtro por agente.
- A busca olha as conversas já carregadas, inclusive nos agentes recolhidos. "Ver conversas mais antigas" traz as demais.
- Recarregar a página reabre a conversa na empresa certa. O mesmo endereço aberto em outra aba começa pela primeira empresa da pessoa e, se a conversa for de outra, avisa que não foi possível abrir.

## O que muda na entrega 2

- O painel abre em `#today`. A Visão geral do agente continua no menu do agente. A marca Doers também leva a Hoje.
- **Precisa de você** reúne, nesta ordem: decisões que travam um agente; resultados de reunião e tarefas para revisar; prazos vencidos; e, para o titular, sugestões de mudança em regras oficiais. Tarefa entregue a um colega não aparece como pendência sua. A que ele pediu a um agente só aparece se tiver prazo e ninguém como responsável. Quem só lê não recebe pedido de decisão nem de revisão.
- Depois vêm os prazos de hoje, o que os agentes estão fazendo e as últimas conversas. Cada linha abre a própria conversa, tarefa ou regra, com o agente certo escolhido.
- A tela soma todos os agentes da empresa. Só mostra o que a pessoa já podia abrir: usa as mesmas consultas, com as mesmas permissões.
- Se uma parte não carregar, a tela diz isso e guarda o que já sabia. Só diz que não há nada esperando depois de todas as partes responderem; se houver conversas ou tarefas além das lidas, diz "nada recente".
- Nada muda no Hermes, no servidor, no banco nem nos agentes.

## Limites de Hoje

- O nome no cumprimento só aparece se a conta tiver um nome. Na primeira publicação, não aparecia para ninguém: a tela esperava o nome do servidor, que devolve só id e e-mail. A entrega 3 corrige isso e permite escrever o nome.
- Conta as 20 conversas mais recentes de cada equipe, as 100 tarefas mudadas por último, as 100 últimas à espera de revisão e todas as reuniões abertas.
- As sugestões de regra são conferidas ao abrir a tela e a cada cinco minutos, e abrem a página de regras do agente, não a regra. O resto, a cada 15 segundos, com a tela à vista.
- Rotinas não entram nesta versão, e o menu não mostra contagem.

## O que muda na entrega 3

- O convite diz o que a pessoa vai poder fazer, em vez do nome do papel.
- Ao aceitar, ela cai em `#welcome`: o nome da empresa, a equipe de agentes e "Com quem você quer começar?". Escolher um agente abre uma conversa nova com ele, que já traz três sugestões. "Ver o painel primeiro" leva a Hoje. Quem sai por esses botões não volta às boas-vindas pelo navegador; quem sai pelo menu ainda as encontra ao voltar.
- Quem só lê vê a equipe e vai para Hoje, sem oferta de conversa.
- Conta sem nome é perguntada uma vez, e pode deixar para depois. O nome também se escreve pelo menu da conta ou por Hoje. Fica na conta da pessoa no Supabase, é o mesmo que os colegas já viam na equipe e não dá nem tira acesso.
- Nada muda no Hermes, no servidor, no banco nem nos agentes.

## Limites do primeiro acesso

- Se as conversas da empresa ainda não estiverem ligadas, as boas-vindas oferecem um agente mesmo assim, e quem explica é a tela de Conversas.
- O convite não diz quem convidou: o banco não entrega esse nome a quem ainda não entrou.
- Criar conta nova pelo convite no painel publicado depende do envio de e-mail, descrito em [reconferência de acesso](../operacao/reconferencia-de-acesso.md). Quem já tem conta não depende disso.
