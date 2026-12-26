# Reconferência de acesso antes de executar

Atende [AUT-01](../PRD.md#aut-01) e [AUT-02](../PRD.md#aut-02): revogar o acesso de alguém impede o que essa pessoa pediu e ainda não começou.

**Situação:** ligada no painel de teste da Doers desde 22/12/2026. Desligada nas demais instalações; cada uma exige migration, credencial e publicação autorizadas pelo titular.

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

Na VPS da Doers, o gateway do Steve usa o mesmo usuário do serviço de provedores, portanto um agente com acesso ao shell pode ler a credencial. Foi aceito para o painel de teste.

Nos contêineres de clientes, só o serviço de provedores recebe a credencial do supervisor. Como todos os processos do contêiner usam o mesmo usuário, isso reduz a exposição, mas não isola a credencial de um agente com acesso ao shell. O alcance dela é consultar papéis da própria organização. Avalie essa exposição antes de ligar em um cliente.

## Tirar o acesso de alguém

Em **Configurações da organização → Pessoas**, o responsável vê quem tem e quem perdeu o acesso, tira, devolve ou muda o papel entre Operador e Somente leitura. Ninguém tira nem rebaixa um responsável por ali, portanto a organização nunca fica sem um. Para incluir alguém, veja [Convidar alguém](#convidar-alguém).

- **Vale na hora no painel**, inclusive em sessão já aberta: cada pedido confere o acesso no Supabase. O que a pessoa pediu e ainda não começou só é recusado onde esta reconferência está ligada.
- **Nada é apagado.** Agentes, regras, aprendizados, conversas e tarefas continuam. Devolver o acesso não recomeça pedidos que pararam.
- **Confira à parte**, porque não passa por aqui: o número da pessoa no WhatsApp dos agentes, as rotinas que ela criou, as contas que ela conectou em Integrações e as senhas que ela conhecia.

A mudança é feita por `organization_person_change`, autorizada no banco pela sessão do próprio responsável, sem chave administrativa. Cada mudança fica registrada em `doers_private.membership_changes`, com quem fez e quando.

**Para ativar:** aplicar, com autorização do titular, `supabase/migrations/20261226170000_organization_people.sql` no SQL Editor. Na Doers, está ativa desde 26/12/2026. Sem ela, a aba mostra "A área Pessoas ainda não foi ativada neste servidor" e o resto do painel funciona como antes. **Volta:** apagar as duas funções públicas (`organization_people` e `organization_person_change`) deixa a aba como não ativada, sem mudar o acesso de ninguém nem apagar o registro.

## Convidar alguém

Na mesma aba **Pessoas**, o responsável informa o e-mail e o papel, e recebe um link para mandar por onde preferir. A Doers não envia mensagem. Quem abre o link cria a conta, ou entra com a que já tem, e cai na empresa.

- **O link vale uma vez, por 7 dias, e só para o e-mail convidado.** Criar outro para o mesmo e-mail, cancelar ou o autor deixar de ser responsável invalida o anterior. O banco guarda só o resumo SHA-256, por isso o link não aparece de novo.
- **Convite não devolve acesso.** Quem já saiu volta pelo botão Devolver acesso. Convite também não cria responsável nem muda papel.
- **Quem entra vê os agentes da empresa e o que eles sabem**, como diz a [decisão 24](../decisoes/24-agente-da-empresa.md).

**Situação em 26/12/2026:** passos 1 e 2 feitos no painel de teste da Doers ([evidência](janelas/p0-publicacao-doers.md#décima-terceira-publicação-26122026)). Dá para convidar quem já tem conta. **Quem ainda não tem conta não consegue concluir o cadastro:** faltam os passos 3 a 5. O hook está desligado e não há serviço de e-mail próprio.

### Para ativar

O projeto Supabase é o mesmo para todas as organizações, inclusive as que já têm clientes usando. A migration só acrescenta: não altera contas, acessos nem funções existentes. Os passos 3 e 4 valem para o projeto inteiro; quem já tem conta entra como antes. Cada passo pede autorização do titular, nesta ordem:

1. Aplicar `supabase/migrations/20261226200000_organization_invites.sql` no SQL Editor e conferir os advisors.
2. Publicar a versão do painel. A partir daqui já dá para convidar quem **já tem conta**.
3. Em **Authentication → Hooks → Before User Created**, escolher a função `public.hook_invited_signup`. A partir daí, só cria conta quem tem convite em aberto. Hoje o cadastro está aberto a qualquer pessoa, embora uma conta sem convite não veja empresa nenhuma.
4. Conferir em **Authentication → Emails → SMTP Settings** se há um serviço de e-mail próprio e, se não houver, configurar um. O e-mail padrão do Supabase [só chega a quem é da equipe do projeto](https://supabase.com/docs/guides/auth/auth-smtp), então nem a confirmação da conta nova nem "Esqueci minha senha" chegam a outras pessoas. A credencial desse serviço é criada pelo titular.
5. Provar com uma conta de teste: convidar, criar a conta, confirmar o e-mail, abrir o convite de novo, entrar, repetir o link e tentar criar conta sem convite.

**Não desligar "Confirm email" como atalho.** Estava ligado na leitura de 26/12/2026. A opção vale para todas as organizações. Sem a confirmação, quem pegar uma sessão aberta pode trocar o e-mail da conta e ficar com ela, e o cadastro passa a revelar se um e-mail já tem conta.

**A conferir na ativação:** se o hook também recusa contas criadas ou convidadas pela tela do Supabase. **Volta:** desativar o hook. Apagar as funções públicas `organization_invite*` deixa o convite como não ativado, e quem já entrou continua com acesso.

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

## Ativação na Doers, 22/12/2026

| Etapa | Resultado |
|---|---|
| Migration e credencial no projeto `doers-agents` | Aplicadas pelo titular no SQL Editor. `anon` executa a consulta e não lê a tabela. |
| Consulta real a partir do servidor | Titular `owner`; pessoa inexistente `none`; credencial errada e outra organização recusadas. |
| Ensaio P0 no commit exato | Passou: [51146130274](https://github.com/iagocfernandes/doers-platform/actions/runs/51146130274). |
| Publicação de `1e996bb844d199916d20e650c2b81a6859fa9260` | 19:19:54 a 19:21:15 UTC. Vizinhos, conversas e modelos iguais; três serviços sem reinício. |

**Prova no servidor, com um identificador que não pertence à Doers:** uma mensagem na fila e uma tarefa aprovada pararam em `member_access_revoked`. A mensagem teve zero tentativas de envio ao Hermes, e a tarefa nem gerou execução. A tarefa `a5793451-b58a-4de7-b8fe-c605d2effc76` foi encerrada como cancelada; a conversa `e25b35b0-4f1f-44c8-b379-3f543f6fb1b1` permanece no histórico daquele identificador.

**Uso normal do titular, com a proteção ligada:** uma mensagem (`c5cb51df-2db2-4e23-9cde-e4409545a286`) e uma tarefa executada agora (`06acdb26-a7f5-4a62-a9b5-7b08bd72a825`) terminaram com resposta, um envio cada e sem erro.

**Uso normal de um segundo membro, operador, com a proteção ligada:** tarefa executada na hora (`0c861b18`, 19:45 de Brasília), tarefa agendada (`2fc8d938`, 20:00, iniciada em até 3 segundos) e uma conversa (`8f672466`). Um envio cada, sem erro.

**Observado na mesma conversa, fora desta proteção:**

- O operador recebeu tarefas vindas do Notion que o Steve usa por MCP do Hermes. Essa ferramenta não passa pela reconferência nem é separada por pessoa: quem conversa com o agente alcança o que a conta dele alcança. O titular aceitou esse alcance para o segundo membro da Doers em 22/12/2026; não vale para clientes.
- O Steve alterou uma Skill própria (`doers-platform-work-reporting`) durante a resposta, sem pedido para isso. O mesmo ocorreu numa conversa do titular (`doers-brand-system`). Contraria o objetivo de [CON-06](../PRD.md#con-06) se a Skill for crítica.

**Comprovado depois, em 26/12/2026:** remoção de uma pessoa com trabalho agendado e recusa de ferramenta conectada, com uma conta de teste ([registro](janelas/p0-publicacao-doers.md#décima-segunda-publicação-26122026)). O acesso do segundo membro não foi mexido.

**Ainda não comprovado no servidor:** espera durante queda do Supabase. Tem teste automático.

### Roteiro da prova de saída

**Passou no painel de teste da Doers em 26/12/2026** ([registro](janelas/p0-publicacao-doers.md#décima-segunda-publicação-26122026)). Repita em cada instalação de cliente, antes de a equipe dele entrar. Cobre, de uma vez, a remoção de uma pessoa e a recusa de ferramenta conectada.

1. Com autorização do titular, criar uma conta de teste no Supabase, já confirmada, e incluí-la em `memberships` como `operator`. Nunca usar a conta de um membro real.
2. Com essa conta, agendar uma tarefa inofensiva para 10 minutos depois.
3. Pedir ao agente que espere 150 segundos no terminal e só então use `doers_consultas`. O limite do terminal é de 180 segundos.
4. Durante a espera, o responsável tira o acesso dessa pessoa em Pessoas.
5. Passa se, ao mesmo tempo:
   - a tarefa falhar em `member_access_revoked`, sem nada enviado ao agente (nenhuma linha nova em `office_runs`, no banco do Office);
   - a ferramenta responder "Quem fez este pedido não tem mais acesso para usar esta ferramenta.";
   - o painel deixar de abrir os agentes para essa conta.
6. Terminar com a conta de teste sem acesso.

A conta removida não abre mais a conversa, e o Office não guarda a resposta da ferramenta. Confira essa frase no registro da sessão no Hermes, no servidor.

Mensagens em conversas diferentes não esperam umas às outras; por isso este roteiro não repete a prova da fila, já feita em 22/12/2026.

**Volta:** retirar `member_access_socket` e reiniciar o Office desliga só a proteção. O `reverter` do `p0_doers.py` volta o conjunto; o código antigo ignora essa chave.
