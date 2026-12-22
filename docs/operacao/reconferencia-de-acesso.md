# Reconferência de acesso antes de executar

Atende [AUT-01](../PRD.md#aut-01) e [AUT-02](../PRD.md#aut-02): revogar o acesso de alguém impede o que essa pessoa pediu e ainda não começou.

**Situação:** implementada e testada localmente. Não está ligada em nenhuma instalação: faltam a migration no Supabase, a credencial e a publicação, cada uma com autorização do titular.

## O que é reconferido

| Momento | Perdeu o acesso ou virou visualizador | Consulta indisponível |
|---|---|---|
| Tarefa agendada ou aprovada, ao iniciar | Não inicia; volta para nova aprovação | Continua pendente e tenta de novo |
| Mensagem na fila, antes de ir ao agente | Falha com o motivo na conversa | Continua na fila e tenta de novo |
| Resposta que cria ou agenda tarefa | A resposta fica; a tarefa não é criada | A conclusão espera a confirmação |
| Uso de ferramenta conectada | Recusado antes de usar a conta | Recusado; o agente pode tentar de novo |

Se um envio anterior ficou sem resposta, o sistema não reenvia nem afirma que nada aconteceu: marca estado desconhecido para conferência.

**Limites.** A revogação não interrompe uma resposta que já começou no agente; ela bloqueia as ferramentas conectadas e a criação de tarefas dessa resposta. Ferramentas próprias do Hermes e as identidades do WhatsApp não passam por esta verificação.

## Como funciona

O Office não tem acesso à internet e continua assim. Ele pergunta por socket privado ao serviço de provedores, que já consulta o Supabase. Esse serviço chama `member_access_check` com uma credencial restrita, que responde só `owner`, `operator`, `viewer` ou `none` para uma pessoa **da organização daquela credencial**. O banco guarda apenas o SHA-256. Não é a chave `service_role`, e ela não lê nomes, conversas ou agentes nem altera nada.

Respostas não ficam em cache. Só uma falha é lembrada, por 10 segundos.

## Ligar em uma instalação

Exige autorização do titular. A ordem importa: ligar o Office antes da credencial deixa todo trabalho esperando.

1. Aplicar `supabase/migrations/20261222190000_member_access_check.sql` e conferir os advisors.
2. No servidor, gerar a credencial com `secrets.token_urlsafe(32)` (43 caracteres) e gravá-la direto em `DOERS_MEMBER_ACCESS_CREDENTIAL`, no arquivo de ambiente privado do serviço de provedores. Não exibir o valor em terminal, chat ou Git.
3. Calcular o SHA-256 no servidor e registrar somente o resumo em `doers_private.member_access_credentials`, com a organização e um rótulo.
4. Publicar a versão e reiniciar o serviço de provedores.
5. Acrescentar `"member_access_socket"` (caminho do socket do serviço de provedores) à configuração privada do Office e reiniciá-lo sem execuções em andamento.
6. Provar com contas de teste: remover o acesso com uma tarefa agendada e conferir que ela não inicia.

**Desligar:** retirar `member_access_socket` e reiniciar o Office. **Revogar a credencial:** `status='revoked'` na linha dela; o trabalho passa a esperar até haver outra.
