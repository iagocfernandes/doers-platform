# 25 · Experiência do painel

26/12/2026 · Decidido pelo titular depois de comparar três direções em um protótipo navegável.

## O que ficou decidido

1. **A base é Conversas.** O painel gira em torno de falar com os agentes, com a lista sempre à mão. "Hoje" entra no topo do menu quando existir. O Escritório continua inteiro, como um item do menu.
2. **Uma conversa é de quem a criou, até essa pessoa convidar colegas.** Convidar muda quem tem acesso, por isso vem em entrega própria, depois do visual. Até lá, cada pessoa vê só as suas, como na [decisão 24](24-agente-da-empresa.md).
3. **O padrão é o de um bom aplicativo da Apple.** O [guia de interface](../specs/guia-de-interface.md) transforma isso em critérios que dá para conferir.

## Ordem das entregas

| Entrega | O que a pessoa ganha | Estado |
| --- | --- | --- |
| 1 · Menu e Conversas | Uma tela própria para conversar, no computador e no celular, com o mesmo menu em toda parte | [No painel de teste](../operacao/janelas/p0-publicacao-doers.md#décima-quarta-publicação-27122026); falta o teste do titular |
| 2 · Hoje | Abrir o painel e ver o que precisa dela | A fazer |
| 3 · Primeiro acesso | Quem aceita um convite entende onde está e fala com um agente em poucos minutos | A fazer |
| 4 · Convidar para a conversa | Trabalhar com colegas e o agente no mesmo lugar | A fazer; muda controle de acesso |

As demais telas (Espaço de trabalho, Agentes, Integrações, erros) entram depois, uma por vez, seguindo o guia.

## O que muda na entrega 1

- `#conversations` deixa de abrir o Escritório com uma gaveta e passa a ser uma tela. Cada conversa tem endereço (`#conversations/<id>`), que só abre para quem já tem acesso: quem confere é o servidor.
- O componente de conversa é o mesmo do Escritório, com outra apresentação. Envio, interrupção, aprovação, anexos, reuniões e documentos não foram reescritos.
- A escolha do modelo sai do topo e vai para "Sobre a conversa". O modelo da última resposta aparece ali, uma vez, e não embaixo de cada mensagem.
- No computador, a lista de conversas pode ser recolhida, com o menu aberto ou recolhido, para sobrar só a conversa. O botão fica ao lado de Nova conversa; o que a traz de volta, no topo da conversa. A escolha fica guardada no navegador. ⌘K também a reabre, para buscar. Pedido do titular em 26/12/2026.
- No celular, uma barra embaixo leva a Conversas, Trabalho e Agentes. O botão Menu abre o restante.
- Nada muda no Hermes, no servidor, no banco nem nos agentes.

## Limites conhecidos

- O ponto laranja marca decisão pendente e resultado de reunião por revisar. O painel não registra se uma resposta comum foi lida, então não marca isso.
- O filtro por agente e a busca olham as conversas já carregadas. "Mostrar mais" traz as antigas.
- Recarregar a página reabre a conversa na empresa certa. O mesmo endereço aberto em outra aba começa pela primeira empresa da pessoa e, se a conversa for de outra, avisa que não foi possível abrir.
- A página inicial continua sendo a Visão geral do agente até a entrega 2.
