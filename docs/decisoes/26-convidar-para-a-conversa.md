# 26 · Convidar colegas para uma conversa

27/12/2026 · **Proposta. Aguarda a aprovação do titular; nada foi construído.** Detalha a entrega 4 da [decisão 25](25-experiencia-do-painel.md).

## O que a pessoa ganha

Quem começou uma conversa com um agente chama colegas para dentro dela. Todos leem e escrevem no mesmo lugar, e o agente sabe quem está falando.

## Regras propostas

| Assunto | Regra | Por quê |
| --- | --- | --- |
| Quem convida | Só quem criou a conversa | Uma pessoa responde por quem entrou |
| Quem pode ser convidado | Pessoas ativas da mesma empresa | Convite para a empresa é outro fluxo e já existe |
| O que o convidado vê | A conversa inteira, com os arquivos. A tela avisa antes de convidar | O agente se lembra do começo e pode citá-lo; esconder só na tela daria falsa segurança |
| Quem escreve | Dono e operador da empresa. Quem só lê na empresa só lê na conversa | O papel na empresa continua valendo; o convite não aumenta acesso |
| Conta conectada (Gmail, Agenda) | O agente usa a de quem escreveu a mensagem. A resposta aparece para todos | É a regra da [decisão 24](24-agente-da-empresa.md), aplicada a cada mensagem |
| Autorizar uma ação do agente | Só quem pediu. Se essa pessoa sair, quem criou a conversa | Ninguém autoriza em nome do outro |
| Interromper a resposta | Qualquer participante que escreve | Parar é seguro |
| Sair | O convidado sai quando quiser; quem criou pode retirar alguém. O acesso termina na hora, e as mensagens da pessoa ficam | O histórico continua fazendo sentido para os outros |
| Quem criou perde o acesso à empresa | A conversa continua para quem está nela, sem novos convites | O trabalho em andamento não some |
| Como o convidado fica sabendo | A conversa aparece na lista dele e em Hoje, com o nome de quem chamou | Sem depender de e-mail |

Conversa sem convidados continua como é: só quem criou vê. O dono da empresa não vê as conversas dos outros por ser dono.

## Primeira versão

- Só conversas com um agente. Reuniões e a criação de agentes ficam de fora.
- Toda mensagem vai para o agente. Falar só com um colega, sem o agente responder, fica para depois do uso real.
- Uma resposta por vez, como hoje: enquanto o agente responde a uma pessoa, a tela mostra a quem e as outras esperam.
- Canais abertos à empresa toda não entram.

## O que muda por dentro

Hoje o servidor guarda uma pessoa por conversa. Ela decide quem lê, quem pediu, qual conta conectada é usada e de quem é conferido o acesso antes de começar. Com convidados, isso se divide:

1. **Participantes da conversa:** decidem quem lê e quem escreve.
2. **Autor de cada mensagem:** decide o papel conferido antes de executar, a conta conectada, quem autoriza, as tarefas criadas e os arquivos enviados.

As duas informações entram em tabelas novas do serviço do Escritório. Nada é migrado no Supabase. Mensagem antiga sem autor registrado é de quem criou a conversa. Voltar para a versão anterior deixa a conversa de novo só com quem criou.

A lista de colegas vem do cadastro da empresa, com a sessão de quem convida. A cada pedido, o servidor confere de novo a pessoa na empresa e na conversa.

**No Hermes, nada muda.** Em conversas de grupo, ele já põe `[Nome]` antes de cada mensagem. O painel usa o mesmo formato quando há mais de uma pessoa, na mesma sessão da conversa.

## O que precisa ser provado

- Quem não foi convidado, foi retirado ou é de outra empresa não abre a conversa, os arquivos nem as respostas, mesmo com o endereço.
- Uma mensagem do convidado nunca usa a conta conectada nem a permissão de quem criou, e o contrário também não.
- A sessão do agente é a mesma antes e depois do convite.
- Retirar alguém durante uma resposta vale para o pedido seguinte.
- Uso real com duas contas da Doers no painel de teste.

## Limites

- Retirar alguém não apaga o que a pessoa já leu, nem o que o agente aprendeu.
- Uma conexão feita direto no Hermes atende todos os participantes, como já atende todos que falam com o agente.
