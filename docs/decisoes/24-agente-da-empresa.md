# 24 · Agente da empresa primeiro

24/12/2026 · Fecha a pendência de privacidade da [decisão 23](23-aproveitar-o-hermes.md) e desenha a etapa 2B do [plano](../PLANO.md).

## Decidido pelo titular

Todo agente da plataforma é, por enquanto, **agente da empresa**. O **agente pessoal** fica como funcionalidade futura, sem data.

> "a gente pode focar nos agentes de empresa por enquanto. Os agentes pessoais podem ser algo, uma nova feature para a gente adicionar."

O restante desta página foi aprovado pelo titular em 24/12/2026. Cada publicação no servidor ainda pede o ok dele.

## O que isso promete a quem usa

| Assunto | Regra |
| --- | --- |
| Lista de conversas no painel | Cada pessoa vê só as suas. A [decisão 25](25-experiencia-do-painel.md) prevê convidar colegas; até essa entrega, nada muda. |
| O que o agente aprende em uma conversa | É da empresa. Pode aparecer na resposta a um colega. |
| Contas conectadas no painel | Só quem conectou consulta. O que o agente leu na resposta passa a valer como conversa: pode ser lembrado. |
| Assunto particular | Não é para esse agente. A tela avisa antes da primeira conversa. |

**Exceções na regra das contas.** Uma conexão feita direto no Hermes, como o Notion do Steve do app, atende todos que falam com o agente. No WhatsApp de um agente em modo compartilhado, a conta conectada atende os contatos autorizados daquele agente.

**Aviso.** Já aparece em conversas e reuniões novas do Escritório. Falta ao conectar uma conta. Canais como o WhatsApp não têm aviso; incluir na apresentação do agente antes do primeiro cliente.

**Busca em conversas antigas.** Desligada nos agentes novos, por um motivo: ela devolve o texto literal da conversa de um colega, não só o que foi aprendido, e alcança outros perfis do mesmo Hermes. No Steve do app continua ligada, porque já é usada: ali, um colega pode receber um trecho literal da conversa de outro.

## Por que o agente pessoal não é só mais um perfil

Conferido no código do Hermes instalado, por leitura: a busca em conversas aceita o nome de outro perfil do mesmo Hermes, e os perfis rodam com o mesmo usuário do sistema. Um agente com busca ou terminal alcança as conversas dos vizinhos. Isso corrige a decisão 23, que previa um perfil próprio.

Quando a funcionalidade entrar, cada agente pessoal precisa de um Hermes separado e de um dono registrado. Um Hermes ativo ocupa hoje perto de 1 GB de memória: é custo por pessoa, a decidir na época.

## O que a equipe ganha nesta etapa

Uma área **Conhecimento** no agente, com três partes:

1. **Regras oficiais.** O jeito aprovado de fazer algo. O agente segue e não altera.
2. **Aprendizados.** O que o agente mudou no próprio jeito de trabalhar: quando, em qual Skill, o antes e o depois, com o botão **Desfazer**.
3. **Memória.** Os fatos que ele guarda. Já existe no painel.

De um aprendizado bom, o dono da empresa escolhe **Tornar regra oficial**.

| Papel | Ver | Desfazer aprendizado | Criar, alterar ou restaurar regra oficial |
| --- | --- | --- | --- |
| Dono | Sim | Sim | Sim |
| Operador | Sim | Sim | Sugere |
| Visualizador | Sim | Não | Não |

No Steve do app, em 24/12/2026, o registro tem 350 mudanças. **195 podem ser vistas:** todas são aprendizados, 123 durante a conversa e 72 na revisão que o Hermes faz logo depois dela, em 25 Skills. As outras 155 são de antes da mudança para o servidor, em 11/11. O conteúdo delas não veio junto, então o Hermes não as desfaz e a tela só informa quantas são. Entre elas estão as 72 Skills arquivadas pela manutenção automática, que também não têm cópia no servidor.

A tela separa pela ação e pela conversa de origem, não pelo autor: o Hermes marca como `curator` tanto a revisão quanto a manutenção.

## O que o botão faz em cada caso

| Última mudança da Skill | Botão | Comando do Hermes |
| --- | --- | --- |
| Agente editou | **Desfazer:** volta ao texto anterior | `hermes curator rollback <id>` |
| Agente criou | **Arquivar:** sai de uso, sem apagar | `hermes curator archive` |
| Agente apagou, e ela não está no arquivo | **Recuperar** | `hermes curator rollback <id>` |
| Está arquivada, por quem for, mesmo que a última mudança registrada seja outra | **Trazer de volta** | `hermes curator restore` |
| Voltou do arquivo ou foi recuperada | **Arquivar** | `hermes curator archive` |
| Alguém desfez | **Refazer** | `hermes curator rollback <id>` do desfazer |
| A Skill é regra oficial | Nenhum. O dono publica nova versão ou restaura uma aprovada | |

Desfazer uma mudança antiga também tiraria do ar as seguintes nos mesmos arquivos. Por isso a ação aparece só na mais recente; nas anteriores, a tela mostra o antes e o depois. Se os arquivos mudaram fora do registro, a ação também não aparece: desfazer apagaria esse trabalho. Arquivar e trazer de volta também não aparecem quando há mais de uma versão da mesma Skill, porque o Hermes poderia pegar a errada.

## Como a regra oficial funciona

A regra continua sendo uma Skill do Hermes, na mesma pasta. Tornar oficial faz duas coisas:

1. **Trava a Skill** com o recurso do Hermes. O agente lê e segue, mas não muda, apaga nem arquiva, e a manutenção automática também não.
2. **Guarda a versão aprovada:** os arquivos da Skill, quem aprovou e quando. Não entram ambientes e arquivos gerados (`.venv`, `node_modules`, `.git`, `.pyc`) nem outra Skill guardada dentro da pasta. Fica no banco de auditoria do serviço de controle, no servidor.

A cada consulta, a tela compara o que está no agente com o que foi aprovado:

| Estado | O que aconteceu | O que o dono pode fazer |
| --- | --- | --- |
| Em dia | É o texto aprovado, com trava | Editar, restaurar outra versão ou deixar de ser oficial |
| Diferente do aprovado | Alguém mudou fora do painel | Restaurar o aprovado, ou aprovar como está |
| Versão anterior | O agente segue uma versão aprovada antes, porque não recebeu a última | Atualizar |
| Sem trava | Alguém tirou a trava | Travar de novo |
| Fora do agente | A Skill foi apagada | Restaurar |
| Nome repetido | Outra Skill usa o mesmo nome, e o Hermes não sabe qual abrir | Apagar ou renomear a outra |

- O painel edita o texto. O nome, a descrição e os arquivos de apoio ficam como aprovados. Para mudar esses, o dono deixa de ser oficial, pede a mudança ao agente e aprova de novo.
- Restaurar uma versão antiga cria uma versão nova com aquele texto. O histórico não volta atrás.
- Texto com linha que parece senha ou chave pode virar regra, mas não é editado pela tela: salvar gravaria o texto já ocultado por cima do original.
- Uma regra oficial não é desativada em Processos sem antes deixar de ser oficial.
- O operador envia sugestões, e nada muda até o dono decidir.
- Quando pedem no painel para mudar uma regra, o agente é orientado a apontar a aba **Regras oficiais**. No WhatsApp, a recusa ainda é a do Hermes, que cita comandos e o aplicativo dele.

### A mesma regra em mais de um agente

O dono abre a regra e escolhe **Usar também neste agente**. A versão é uma só; cada agente tem a própria cópia, com a própria trava.

- Publicar ou restaurar uma versão atualiza todos os agentes que seguem a regra, a partir de qualquer um deles.
- A tela mostra o estado de cada agente. Se um não recebeu a versão nova, os outros não esperam por ele: a regra aparece lá como **Versão anterior**, com o botão **Atualizar**.
- Se o texto de um agente foi mudado por fora, a versão nova não passa por cima. O dono abre esse agente e decide.
- Um agente que já tem outro processo com o mesmo nome recusa a regra, e nada muda nele. Se os arquivos são iguais, ele só passa a seguir.
- Vão o texto e os arquivos de apoio. Contas, ferramentas e permissões continuam as de cada agente. Regra com linha que parece senha ou chave não é levada.
- **Tirar de um agente** arquiva a cópia que o painel levou, ou devolve o texto que já era dele. A regra não sai do agente onde nasceu sem deixar de ser oficial em todos.
- Só valem agentes do mesmo Hermes.
- Conversa iniciada antes da mudança mostra um aviso para começar uma nova.

## O que é do Hermes e o que é da Doers

| Necessidade | Hermes, sem alterar o código | Doers |
| --- | --- | --- |
| Lista do que mudou | `hermes curator ledger` | Linguagem simples e quem desfez |
| Antes e depois | Guardado em arquivo, sem comando que mostre | Adaptador de leitura com teste de compatibilidade, como pede a decisão 23 |
| Impedir o agente de mudar uma regra | `hermes curator lock` | Versão, autor, aprovação e em quais agentes vale |
| Mesma regra em vários agentes | Não há | Instalar a mesma versão em cada um e acusar diferença |

Limites que a tela precisa respeitar:

- O registro não identifica a pessoa que provocou a mudança, não inclui o que o agente grava pelo terminal e descarta as entradas mais antigas quando cresce. A tela diz "autoria desconhecida", sem inventar.
- **O desfazer do Hermes não confere a trava.** A Doers recusa a ação em regra oficial. O próprio agente também poderia usar esse comando pelo terminal. Por isso a Doers compara a regra com a versão aprovada e avisa se mudou, sem bloquear o agente nem desligar o aprendizado das demais Skills.
- O antes e o depois passam pelo filtro que já oculta informações de acesso nas Skills. Ele não cobre dados pessoais.

## Entregas, nesta ordem

| Entrega | Pronta quando |
| --- | --- |
| **A · Ver e desfazer o que o agente aprendeu** (antecipa parte de 2C) | No Steve do app, a equipe abre os aprendizados, desfaz um, e uma conversa nova usa a versão anterior. Uma Skill arquivada volta a funcionar. Outro agente não muda. Visualizador não desfaz. |
| **B · Regra oficial em um agente** | O dono aprova uma Skill. O agente a segue em conversa nova e não a altera quando pedido. Operador não a altera pelo Desfazer. Uma alteração feita por fora, inclusive pelo comando nativo, aparece como diferença. As demais Skills continuam aprendendo. |
| **C · A mesma regra em mais de um agente** | A regra vale no Steve e no Snoop. Mudar a versão atualiza os dois; em conversa já aberta, a tela avisa que vale a partir da próxima. |
| **D · Saída de pessoa** | Um colega convidado usa o mesmo agente e as mesmas regras. Remover o acesso dele mantém agente, regras e aprendizados e recusa o que estava em aberto, inclusive em sessão antiga. Inclui a [prova de saída](../operacao/reconferencia-de-acesso.md#roteiro-da-prova-de-saída), que se repete em cada cliente. |

Cada entrega sai em PR próprio, ensaiada em cópia antes do servidor.

## O que o ok do titular dispensa

Para começar já, só na Doers, não esperamos:

- a saída integral da Fundação, inclusive publicação e monitor automáticos ([#107](https://github.com/iagocfernandes/doers-platform/issues/107));
- o que falta de 1D, como publicar a versão estável 1.0.8 do Hermes;
- o restante da análise 2A. A parte de Skills está feita acima.

Um limite fica aberto nesta etapa: uma conversa já iniciada segue com a regra e a memória que carregou. A tela avisa, mas não as retira. [CON-09](../PRD.md#con-09) continua exigindo essa retirada quando o acesso a um conhecimento for revogado.

Tudo isso, inclusive resolver esse limite, continua obrigatório antes do primeiro cliente.

## Fora do recorte

Agente pessoal, equipes dentro da empresa, autorização por item de conhecimento, regra com validade, mapa em teia e segunda memória. No agente da empresa, quem pode usar o agente pode ver o conhecimento dele. Equipes e autorização por item voltam quando um cliente precisar separar setores.

## Ainda não comprovado

- O resto da entrega D em uso real: um colega usando o agente no mesmo momento da saída. Em 26/12, com uma conta de teste, tirar o acesso valeu na hora numa sessão já aberta; a ferramenta pedida antes foi recusada, a tarefa agendada não iniciou, e agente, regras e tarefa ficaram na empresa ([registro](../operacao/janelas/p0-publicacao-doers.md#décima-segunda-publicação-26122026)). No painel de teste, o responsável já [convida quem tem conta](../operacao/reconferencia-de-acesso.md#convidar-alguém). Conta nova depende de um serviço de e-mail próprio; até lá, ela é criada no Supabase com autorização do titular.
- O resto da entrega C em uso real: agente que fica para trás e é atualizado. Em 26/12, com o `teste-cafe`, o Snoop seguiu a regra do Steve, a versão nova chegou aos dois, as conversas anteriores avisaram, e o Steve apontou a aba Regras oficiais quando pediram para mudar ([registro](../operacao/janelas/p0-publicacao-doers.md#décima-publicação-26122026)). No mesmo dia, a regra foi retirada do Snoop e levada de novo, sem mexer no Steve ([registro](../operacao/janelas/p0-publicacao-doers.md#décima-primeira-publicação-26122026)). Antes, em cópias das Skills dos dois no servidor, 42 das 64 que podem virar regra foram levadas ao Snoop, atualizadas, voltaram e saíram; o Hermes recusou a mudança pelo Snoop nas 42. As outras 22 têm linha que parece senha ou chave e foram recusadas.
- O resto da entrega B em uso real: mudança por fora aparecendo como diferença e recusa do servidor ao operador que tente publicar sem passar pela tela. A sugestão de um operador chegou à conta do titular sem mudar a regra e foi recusada por ali ([registro](../operacao/janelas/p0-publicacao-doers.md#décima-segunda-publicação-26122026)). Em 26/12, com o `teste-cafe`, o Steve seguiu a regra em duas conversas novas e se recusou a mudá-la quando pedido ([registro](../operacao/janelas/p0-publicacao-doers.md#nona-publicação-26122026)). Antes, numa cópia das Skills dele no servidor, o Hermes recusou a mudança nas 64 que podiam virar regra; 50 receberam uma nova versão e voltaram à primeira; todas terminaram idênticas. As outras 14 têm texto que a tela não edita.
- O resto da entrega A em uso real: Skill arquivada que volta e recusa ao visualizador. Em 26/12, o titular desfez uma mudança do Steve pelo painel, e a resposta voltou à anterior numa conversa já aberta ([registro](../operacao/janelas/p0-publicacao-doers.md#oitava-publicação-26122026)) e, depois, numa nova ([registro](../operacao/janelas/p0-publicacao-doers.md#nona-publicação-26122026)). Antes, em 24/12, numa cópia das Skills do Steve no servidor, as 24 que podiam ser desfeitas foram desfeitas e refeitas, voltaram idênticas, e um Hermes recém-iniciado leu a versão anterior. Arquivar, trazer de volta, recuperar e a recusa de Skill travada passaram com o mesmo Hermes numa casa descartável.
- Histórico para a memória. O registro nativo cobre Skills; memória segue com consulta, correção e remoção pelo painel.
