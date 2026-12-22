# Reconferência de acesso antes de executar

Atende [AUT-01](../PRD.md#aut-01) e [AUT-02](../PRD.md#aut-02): revogar o acesso de alguém impede o que essa pessoa pediu e ainda não começou.

**Situação:** implementada e testada localmente. Não está ligada em nenhuma instalação: faltam a migration no Supabase, a credencial e a publicação, cada uma com autorização do titular.

## O que é reconferido

| Momento | Perdeu o acesso ou virou visualizador | Consulta indisponível |
|---|---|---|
| Tarefa agendada ou aprovada, ao iniciar | Não inicia; volta para nova aprovação | Continua pendente e tenta de novo |
| Mensagem na fila, antes de ir ao agente | Falha com o motivo na conversa | Continua na fila e tenta de novo |
| Resposta que cria ou agenda tarefa | A resposta fica; a tarefa não é criada | A conclusão espera a confirmação |
| Uso de ferramenta conectada | Recusado antes de usar a conta | Recusado. Se a falha ocorrer ao listar as ferramentas, elas ficam fora daquela resposta inteira |

Se um envio anterior ficou sem resposta, o sistema encerra o pedido como interrompido e avisa para conferir se ele chegou a começar. Não reenvia, nem se o acesso voltar, e o agente fica livre para os colegas.

**Limites.** A revogação não interrompe uma resposta que já começou no agente; ela bloqueia as ferramentas conectadas e a criação de tarefas dessa resposta. Ferramentas próprias do Hermes, rotinas agendadas dentro do Hermes e as identidades do WhatsApp não passam por esta verificação.

## Como funciona

O Office não tem acesso à internet e continua assim. Ele pergunta por socket privado ao serviço de provedores, que já consulta o Supabase. Esse serviço chama `member_access_check` com uma credencial restrita, que responde só `owner`, `operator`, `viewer` ou `none` para uma pessoa **da organização daquela credencial**. O banco guarda apenas o SHA-256. Não é a chave `service_role`, e ela não lê nomes, conversas ou agentes nem altera nada.

Respostas não ficam em cache. Só uma falha é lembrada, por 10 segundos e por agente. Cada serviço de provedores aceita uma credencial, portanto atende uma organização.

Se a consulta ficar fora por mais de 12 horas, o pedido passa a exigir conferência manual, como já ocorre com qualquer execução sem confirmação.

Nos contêineres de clientes, só o serviço de provedores recebe a credencial do supervisor. Como todos os processos do contêiner usam o mesmo usuário, isso reduz a exposição, mas não isola a credencial de um agente com acesso ao shell. O alcance dela é consultar papéis da própria organização. Avalie essa exposição antes de ligar em um cliente.

## Ligar em uma instalação

Exige autorização do titular. A ordem importa: ligar o Office antes da credencial deixa todo trabalho esperando.

1. Aplicar `supabase/migrations/20261222190000_member_access_check.sql` e conferir os advisors.
2. No servidor, gerar a credencial com `secrets.token_urlsafe(32)` (43 caracteres) e gravá-la direto em `DOERS_MEMBER_ACCESS_CREDENTIAL`, no arquivo de ambiente privado do serviço de provedores (nos clientes, o do contêiner). Não exibir o valor em terminal, chat ou Git.
3. Calcular o SHA-256 no servidor e registrar somente o resumo em `doers_private.member_access_credentials`, com a organização e um rótulo.
4. Conferir que todo agente do Office consta nos bindings do serviço de provedores; o que faltar fica esperando.
5. Publicar a versão e reiniciar o serviço de provedores.
6. Acrescentar `"member_access_socket"` (caminho do socket do serviço de provedores) à configuração privada do Office e reiniciá-lo sem execuções em andamento.
7. Provar com contas de teste: remover o acesso com uma tarefa agendada e conferir que ela não inicia.

**Desligar:** retirar `member_access_socket` e reiniciar o Office. **Revogar a credencial:** `status='revoked'` na linha dela; o trabalho passa a esperar até haver outra.
